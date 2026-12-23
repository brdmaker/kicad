"""Client for KiCad 11's headless API server (`kicad-cli api-server`). Needs only the `protobuf` package.

    import kiapi
    with kiapi.Session("board.kicad_pcb") as k:           # starts the server, opens the file, stops it at the end
        nets = k.call("board.commands.GetNets", board=k.board).nets
        k.call("board.commands.RefillZones", board=k.board)
        k.save(k.board)

Every message of KiCad's api/proto is available by name without the leading `kiapi.` (kiapi.desc holds the compiled
definitions of 11.0.0-rc1); `python3 kiapi.py list [WORD]` and `python3 kiapi.py show NAME` print them.
"""
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
HOME11 = os.environ.get("KICAD11_HOME") or os.path.join(
    os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "kicad11-skill")
sys.path.insert(0, os.path.join(HOME11, "python"))
try:
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
except ImportError:
    sys.exit("error: the Python package protobuf is missing; run kicad11-cli/scripts/setup.sh")

_pool = descriptor_pool.DescriptorPool()
_files = descriptor_pb2.FileDescriptorSet()
with open(os.path.join(HERE, "kiapi.desc"), "rb") as _fh:
    _files.ParseFromString(_fh.read())
for _f in _files.file:
    _pool.Add(_f) if hasattr(_pool, "Add") else _pool.AddSerializedFile(_f.SerializeToString())


class ApiError(Exception):
    """KiCad refused a request; .code is the status name (AS_BAD_REQUEST, AS_UNIMPLEMENTED, ...)."""
    def __init__(self, code, text, request):
        super().__init__("%s: %s (%s)" % (request, text or "no message", code))
        self.code = code


def msg(name, /, **fields):
    """A new message, e.g. msg('common.types.Vector2', x_nm=1, y_nm=2). NAME is without the leading 'kiapi.'."""
    full = name if name.startswith("google.") else "kiapi." + name
    return message_factory.GetMessageClass(_pool.FindMessageTypeByName(full))(**fields)


def enum(name):
    """The number of an enum value by its name, e.g. enum('KOT_PCB_FOOTPRINT')."""
    for f in _files.file:
        for e in list(f.enum_type) + [e for m in f.message_type for e in m.enum_type]:
            for v in e.value:
                if v.name == name:
                    return v.number
    raise KeyError(name)


def unpack(any_msg):
    """The typed message inside a google.protobuf.Any (GetItems and others return items this way)."""
    m = message_factory.GetMessageClass(_pool.FindMessageTypeByName(any_msg.type_url.split("/")[-1]))()
    m.ParseFromString(any_msg.value)
    return m


def pack(m):
    a = msg("google.protobuf.Any")
    a.type_url, a.value = "type.googleapis.com/" + m.DESCRIPTOR.full_name, m.SerializeToString()
    return a


def find_cli():
    """KiCad 11's kicad-cli: $KICAD11_CLI, else the one kicad11-cli/scripts/setup.sh installed."""
    c = os.environ.get("KICAD11_CLI") or os.path.join(HOME11, "kicad", "kicad-cli")
    if not os.access(c, os.X_OK):
        sys.exit("error: KiCad 11 not found at %s; run kicad11-cli/scripts/setup.sh or set KICAD11_CLI" % c)
    return c


class _Req:
    """A nanomsg/NNG REQ socket over a Unix socket: 8-byte greeting, then 0x01, a 64-bit length, a 32-bit id, the body."""
    def __init__(self, path, timeout):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.settimeout(timeout)
        self.s.connect(path)
        self.s.sendall(b"\0SP\0\0\x30\0\0")
        if self._read(8) != b"\0SP\0\0\x31\0\0":
            raise ConnectionError("not an NNG REP socket")
        self.n = 0

    def _read(self, n):
        b = bytearray()
        while len(b) < n:
            c = self.s.recv(min(n - len(b), 1 << 20))
            if not c:
                raise ConnectionError("the KiCad API server closed the connection")
            b += c
        return bytes(b)

    def __call__(self, body):
        self.n += 1
        rid = struct.pack(">I", 0x80000000 | self.n)
        self.s.sendall(b"\x01" + struct.pack(">Q", len(body) + 4) + rid + body)
        while True:
            h = self._read(9)
            data = self._read(struct.unpack(">Q", h[1:])[0])
            if data[:4] == rid:
                return data[4:]


class Session:
    """A private KiCad API server with PATHS opened. Boards and schematics given together must share a project."""
    def __init__(self, *paths, timeout=600, cli=None):
        self.paths, self.timeout, self.cli = [os.path.abspath(p) for p in paths], timeout, cli or find_cli()
        self.board = self.schematic = None

    def __enter__(self):
        for p in self.paths:
            if not os.path.isfile(p):
                sys.exit("error: no such file: %s" % p)
            d, n = os.path.split(p)
            if os.path.exists(os.path.join(d, "~%s.lck" % n)):
                sys.exit("error: %s is open in KiCad (~%s.lck exists); close it, or delete a stale lock" % (n, n))
        self.dir = tempfile.mkdtemp(prefix="kiapi-", dir="/tmp")          # short: a socket path has 107 characters at most
        sock = os.path.join(self.dir, "s")
        self.log = open(os.path.join(self.dir, "log"), "w+")
        self.proc = subprocess.Popen([self.cli, "api-server", "--socket", sock], stdout=self.log, stderr=self.log)
        try:
            end = time.time() + 60
            while True:
                try:
                    self.req = _Req(sock, self.timeout)
                    break
                except OSError:
                    if self.proc.poll() is not None or time.time() > end:
                        raise ConnectionError("the API server did not start:\n" + self.server_log())
                    time.sleep(0.05)
            while True:                                                    # it answers AS_NOT_READY for a moment
                try:
                    self.call("common.commands.GetVersion")
                    break
                except ApiError as e:
                    if e.code != "AS_NOT_READY" or time.time() > end:
                        raise
                    time.sleep(0.05)
            for p in self.paths:
                self.open(p)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def server_log(self):
        self.log.flush()
        with open(self.log.name) as fh:
            return fh.read()

    def call(self, name, /, **fields):
        """Send the message NAME (without 'kiapi.') with these fields; return KiCad's typed answer or raise ApiError."""
        env = msg("common.ApiRequest")
        env.header.client_name = "kicad11-api-%d" % os.getpid()
        env.message.CopyFrom(pack(msg(name, **fields)))
        try:
            raw = self.req(env.SerializeToString())
        except (ConnectionError, socket.timeout) as e:
            raise ConnectionError("%s during %s\n%s" % (e, name, self.server_log())) from None
        r = msg("common.ApiResponse")
        r.ParseFromString(raw)
        if r.status.status != enum("AS_OK"):
            f = r.status.DESCRIPTOR.fields_by_name["status"].enum_type
            raise ApiError(f.values_by_number[r.status.status].name, r.status.error_message, name)
        empty = not r.message.type_url or r.message.type_url.endswith('/google.protobuf.Empty')
        return None if empty else unpack(r.message)

    def open(self, path):
        kind = {".kicad_pcb": "DOCTYPE_PCB", ".kicad_sch": "DOCTYPE_SCHEMATIC", ".kicad_pro": "DOCTYPE_PROJECT"}.get(
            os.path.splitext(path)[1])
        if kind is None:
            sys.exit("error: not a board, schematic or project: %s" % path)
        doc = self.call("common.commands.OpenDocument", type=enum(kind), path=path).document
        if kind == "DOCTYPE_PCB":
            self.board = doc
        elif kind == "DOCTYPE_SCHEMATIC":
            self.schematic = doc
        return doc

    def save(self, doc, path=None):
        """Save in place, or to a new PATH."""
        if path is None:
            self.call("common.commands.SaveDocument", document=doc)
        else:
            o = msg("common.commands.SaveOptions", overwrite=True, include_project=False)
            self.call("common.commands.SaveCopyOfDocument", document=doc, path=os.path.abspath(path), options=o)

    def items(self, doc, *types):
        """Every item of these types, unpacked, e.g. items(k.board, 'KOT_PCB_VIA', 'KOT_PCB_TRACE')."""
        h = msg("common.types.ItemHeader", document=doc)
        r = self.call("common.commands.GetItems", header=h, types=[enum(t) for t in types])
        return [unpack(a) for a in r.items]

    def update(self, doc, items):
        """Write changed items back; raises when KiCad rejects one.
        Not for moving footprints: their pads and texts have absolute positions and stay behind (board.move_parts)."""
        h = msg("common.types.ItemHeader", document=doc)
        r = self.call("common.commands.UpdateItems", header=h, items=[pack(i) for i in items])
        bad = [u for u in r.updated_items if u.status.code != enum("ISC_OK")]
        if bad:
            raise ApiError("ITEM", "%d of %d items refused: %s" % (len(bad), len(items), bad[0].status), "UpdateItems")
        return r


def _main(a):
    names = {f.package + "." + m.name: m for f in _files.file for m in f.message_type}
    if a[:1] == ["list"]:
        w = (a[1] if len(a) > 1 else "").lower()
        print("\n".join(sorted(n.replace("kiapi.", "", 1) for n in names if w in n.lower())))
    elif a[:1] == ["show"] and len(a) == 2:
        d = _pool.FindMessageTypeByName("kiapi." + a[1].replace("kiapi.", "", 1))
        for f in d.fields:
            t = f.message_type or f.enum_type
            print("  %-28s %s%s" % (f.name, (t.full_name.replace("kiapi.", "", 1) if t else
                  {1: "double", 3: "int64", 4: "uint64", 5: "int32", 8: "bool", 9: "string", 12: "bytes", 13: "uint32"}.get(f.type, f.type)),
                  "  (repeated)" if getattr(f, "is_repeated", False) else ""))
            if f.enum_type:
                print("%31s%s" % ("", " ".join(v.name for v in f.enum_type.values)))
    else:
        sys.exit("usage: kiapi.py list [WORD] | show MESSAGE\n\n" + __doc__)


if __name__ == "__main__":
    _main(sys.argv[1:])
