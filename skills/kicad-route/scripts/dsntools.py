#!/usr/bin/env python3
"""Specctra DSN edits for freerouting; standalone.

    dsntools.py via-keepout IN OUT          a (via_keepout) over every SMD pin of every image: no vias under pads (belt and braces to the router's via_in_pad=false flags)
    dsntools.py protect IN OUT              existing tracks and vias of the (wiring) block become (type protect): fixed copper, the router leaves them alone
    dsntools.py margin IN OUT UM            every clearance >= 100 um gets UM more (the router's gaps come out 10-30 um short of KiCad's)
    dsntools.py gndsplit IN OUT [NET]       pads of NET (default GND) that no NET track / via touches become one-pin nets (the pour serves them later)

(`dsnpadcheck`: find_path-independent pad position check: see dsn_padcheck.py.)
"""
import math
import re
import sys


def via_keepout(src, dst):
    import re
    import sys

    s = open(src).read()
    stack = {}
    for m in re.finditer(r"\n    \(padstack (\S+)\n(.*?)\n    \)", s, re.S):
        body = m.group(2)
        shapes = re.findall(r"\(shape\s*\((polygon|rect|circle|path) (\S+) ([^)]*)\)", body, re.S)
        attach = "(attach" in body
        if not shapes:
            continue
        kind, layer, nums = shapes[0]
        v = [float(x) for x in nums.replace("\n", " ").split()]
        if kind == "polygon":
            pts = v[1:]
            xs, ys = pts[0::2], pts[1::2]
            bb = (min(xs), min(ys), max(xs), max(ys))
        elif kind == "rect":
            bb = (min(v[0], v[2]), min(v[1], v[3]), max(v[0], v[2]), max(v[1], v[3]))
        elif kind == "circle":
            r = v[0] / 2
            cx, cy = (v[1], v[2]) if len(v) >= 3 else (0, 0)
            bb = (cx - r, cy - r, cx + r, cy + r)
        else:
            continue
        thru = len(re.findall(r"\(shape", body)) > 1 and "(shape" in body and len(set(re.findall(r"\(shape\s*\(\w+ (\S+)", body))) > 1
        stack[m.group(1)] = (layer, bb, thru)
    count = 0


    def image(m):
        nonlocal count
        block = m.group(0)
        ks = []
        for p in re.finditer(r"\(pin (\S+)(?: \(rotate ([\d.-]+)\))? (\S+) ([\d.eE+-]+) ([\d.eE+-]+)\)", block):
            ps = stack.get(p.group(1))
            if not ps or ps[2]:
                continue
            layer, (x0, y0, x1, y1), _ = ps
            rot = float(p.group(2) or 0) % 180
            if round(rot) == 90:
                x0, y0, x1, y1 = -y1, x0, -y0, x1
            px, py = float(p.group(4)), float(p.group(5))
            ks.append('      (via_keepout "" (rect %s %.1f %.1f %.1f %.1f))' % (layer, px + x0, py + y0, px + x1, py + y1))
            count += 1
        if not ks:
            return block
        i = block.index("      (pin ")
        return block[:i] + "\n".join(ks) + "\n" + block[i:]


    s = re.sub(r"\n    \(image (\S+)\n.*?\n    \)", image, s, flags=re.S)
    open(dst, "w").write(s)
    print("via keepouts:", count)


def protect(src, dst):
    s = open(src).read()
    i = s.index("(wiring")
    open(dst, "w").write(s[:i] + s[i:].replace("(type route)", "(type protect)"))
    print("wiring protected")


def margin(src, dst, um):
    s = open(src).read()
    s = re.sub(r"\(clearance (\d+)", lambda m: "(clearance %d" % (int(m.group(1)) + (int(um) if int(m.group(1)) >= 100 else 0)), s)
    open(dst, "w").write(s)


def gndsplit(src, dst, NET="GND"):

    import re,math,sys

    t=open(src).read()
    imgs={}
    for m in re.finditer(r'\n    \(image (\S+)(.*?)\n    \)',t,re.S):
        imgs[m.group(1)]={p.group(3):(float(p.group(4)),float(p.group(5))) for p in re.finditer(r'\(pin (\S+)(?: \(rotate ([\d.-]+)\))? (\S+) ([\d.eE+-]+) ([\d.eE+-]+)\)',m.group(2))}
    pos={}
    for c in re.finditer(r'\(component (\S+)((?:\s*\(place [^\n]*\))+)',t):
        for pl in re.finditer(r'\(place (\S+) ([\d.eE+-]+) ([\d.eE+-]+) (front|back) ([\d.-]+)',c.group(2)):
            ref,x,y,side,rot=pl.group(1),float(pl.group(2)),float(pl.group(3)),pl.group(4),float(pl.group(5))
            a=math.radians(rot)
            for pid,(px,py) in imgs[c.group(1)].items():
                if side=='back': px=-px
                pos[(ref,pid)]=(x+px*math.cos(a)-py*math.sin(a), y+px*math.sin(a)+py*math.cos(a))
    w=t[t.index('(wiring'):]
    pts=[]
    for m in re.finditer(r'\(wire \(path \S+ [\d.]+\s+([^)]*)\)\)?\(net %s\)'%re.escape(NET),w):
        v=[float(x) for x in m.group(1).split()]
        pts+= [(v[i],v[i+1]) for i in range(0,len(v)-1,2)]
    for m in re.finditer(r'\(via \S+ ([\d.eE+-]+) ([\d.eE+-]+)\)\s*\(net %s\)'%re.escape(NET),w): pts.append((float(m.group(1)),float(m.group(2))))
    print('wire points',len(pts))
    m=re.search(r'\n    \(net %s\s*\(pins ([^)]*)\)\s*\)'%re.escape(NET),t)
    pins=m.group(1).split()
    keep=[];loose=[]
    for p in pins:
        r,i=p.split('-',1); P=pos.get((r,i))
        (keep if P and any(math.hypot(P[0]-a,P[1]-b)<600 for a,b in pts) else loose).append(p)
    print(len(pins),'GND pins:',len(keep),'touched,',len(loose),'loose')
    new='\n    (net %s (pins %s))'%(NET,' '.join(keep))+''.join('\n    (net "%s_%d" (pins %s))'%(NET,k,p) for k,p in enumerate(loose))
    t=t[:m.start()]+new+t[m.end():]
    # loose nets join the default class
    cm=re.search(r'\(class kicad_default ',t); t=t[:cm.end()]+' '.join('"%s_%d"'%(NET,k) for k in range(len(loose)))+' '+t[cm.end():]
    open(dst,'w').write(t)


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 3 or a[0] not in ("via-keepout", "protect", "margin", "gndsplit"):
        sys.exit(__doc__)
    {"via-keepout": via_keepout, "protect": protect, "margin": margin, "gndsplit": gndsplit}[a[0]](*a[1:])
