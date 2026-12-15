"""Lay out supplied parallel edges in drawing coordinates, leaving explicit bends intact."""
from collections import defaultdict
from math import hypot

def separate(relations, boxes):
    groups = defaultdict(list)
    for rel in relations:
        u, v = sorted((rel['source'], rel['target']))
        if u != v:
            groups[u, v].append(rel)
    def center(k):
        x,y,w,h = boxes[k]
        return x+w/2,y+h/2
    result = {}
    for (u,v), edges in groups.items():
        if len(edges) < 2:
            continue
        ax,ay = center(u)
        bx,by = center(v)
        length = hypot(bx-ax,by-ay)
        if length < .01:
            raise ValueError('Overlapping endpoints '+u+' and '+v)
        nx,ny = -(by-ay)/length,(bx-ax)/length
        if ny < 0 or (ny == 0 and nx < 0):
            nx,ny = -nx,-ny
        x,y = (ax+bx)/2,(ay+by)/2
        reserved = [(float(p['x'])-x)*nx+(float(p['y'])-y)*ny
                    for e in edges for p in e.get('via',[])]
        free = [e for e in edges if not e.get('via')]
        offsets = [0.] if len(free)%2 else []
        for i in range(1, len(edges)+2):
            d = (58 if len(free)%2 else 52) + (i-1)*44
            offsets += [-d,d]
        for e in free:
            off = next(h for h in offsets if all(abs(h-r)>=36 for r in reserved))
            reserved.append(off)
            if off:
                result[e['id']] = [(x+nx*off,y+ny*off)]
    return result

def intersects(a,b):
    x,y,w,h = a
    u,v,s,t = b
    return x<u+s and x+w>u and y<v+t and y+h>v

def position(x,y,w,obstacles,width,top,bottom,side=-1):
    """Look nearby for an empty box. Never crop or silently drop the label."""
    for shift in (0,side*18,side*36,-side*38,-side*56,side*54):
        for dx in (0,-18,18,-36,36):
            a,b=x+dx,y+shift
            rect=(a-w/2-4,b-11,w+8,15)
            if rect[0]<4 or rect[0]+rect[2]>width-4 or b-11<top or b+4>bottom:
                continue
            if not any(intersects(rect,r) for r in obstacles):
                obstacles.append(rect)
                return a,b
    raise ValueError('No room for a qualifier. Supply via bends or move the linked nodes.')

def overlap_check(nodes,relations):
    seen={}
    for r in relations:
        path=nodes[r['id']].get('d','')
        if 'C' in path:
            key=(path,)
        else:
            points=tuple(path.lstrip('M').split(' L'))
            key=min(points,tuple(reversed(points)))
        if key in seen:
            yield [seen[key],r['id']]
        seen[key]=r['id']
