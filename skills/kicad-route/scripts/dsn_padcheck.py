import re,math,sys,collections
dsn=open(sys.argv[1]).read(); pcb=open(sys.argv[2]).read()
# images
imgs={}
for m in re.finditer(r'\n    \(image (\S+)(.*?)\n    \)',dsn,re.S):
    pins={}
    for p in re.finditer(r'\(pin (\S+)(?: \(rotate ([\d.-]+)\))? (\S+) ([\d.eE+-]+) ([\d.eE+-]+)\)',m.group(2)):
        pins[p.group(3)]=(float(p.group(4)),float(p.group(5)),float(p.group(2) or 0),p.group(1))
    imgs[m.group(1)]=pins
res=1000.0
dpads={}
for c in re.finditer(r'\(component (\S+)((?:\s*\(place [^\n]*\))+)',dsn):
    for pl in re.finditer(r'\(place (\S+) ([\d.eE+-]+) ([\d.eE+-]+) (front|back) ([\d.-]+)',c.group(2)):
        ref,x,y,side,rot=pl.group(1),float(pl.group(2)),float(pl.group(3)),pl.group(4),float(pl.group(5))
        for pid,(px,py,pr,ps) in imgs[c.group(1)].items():
            if side=='back': px=-px
            a=math.radians(rot); 
            ax=x+px*math.cos(a)-py*math.sin(a); ay=y+px*math.sin(a)+py*math.cos(a)
            dpads[(ref,pid)]=(ax/res,-ay/res,side)
# board pads
bp={}
for m in re.finditer(r'\n\t\(footprint "([^"]+)"',pcb):
    i=m.start(); j=pcb.find('\n\t(footprint ',i+5); b=pcb[i:j if j>0 else len(pcb)]
    ref=re.search(r'\(property "Reference" "([^"]+)"',b).group(1)
    at=re.search(r'\n\t\t\(at ([\d.eE+-]+) ([\d.eE+-]+)(?: ([\d.-]+))?\)',b); fx,fy,fa=float(at.group(1)),float(at.group(2)),float(at.group(3) or 0)
    lay=re.search(r'\n\t\t\(layer "([^"]+)"',b).group(1)
    for p in re.finditer(r'\(pad "([^"]*)" (\w+) \w+\s*\(at ([\d.eE+-]+) ([\d.eE+-]+)',b):
        px,py=float(p.group(3)),float(p.group(4)); a=math.radians(fa)
        bp[(ref,p.group(1))]=(fx+px*math.cos(a)+py*math.sin(a),fy-px*math.sin(a)+py*math.cos(a),lay)
bad=[];n=0
for k,(x,y,s) in dpads.items():
    if k in bp:
        n+=1
        d=math.hypot(x-bp[k][0],y-bp[k][1])
        if d>0.02: bad.append((k,round(d,3),s,(round(x,3),round(y,3)),(round(bp[k][0],3),round(bp[k][1],3))))
print(n,len(bad)); 
for b in bad[:12]: print(b)
print(collections.Counter(b[2] for b in bad))
