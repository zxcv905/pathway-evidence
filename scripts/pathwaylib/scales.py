"""Render readable, paired legend samples from the same input records as the marks."""
from .graphics import element
from .grammar import chinese
from PIL import ImageFont

def samples(ir,e):
    if e.get('scale')=='categorical':
        pairs=[(str(k),v) for k,v in e['mapping'].items()]
    else:
        lo,hi=map(float,e['domain'])
        colors=e['range']
        pairs=[(format(lo+(hi-lo)*j/(len(colors)-1),'.5g'),color) for j,color in enumerate(colors)]
    if any(i.get('values',{}).get(e['id'],{}).get('value') is None for i in ir.get('instances',[])):
        pairs.append(('缺失' if chinese(ir) else 'Missing', e.get('missing_style') or '#e5e7eb'))
    return pairs

def fill_key(ir,e,layer,y,title,font_path,family,width):
    font=ImageFont.truetype(font_path,size=100)
    x=24+font.getlength(title)*.10+22
    for j,(label,color) in enumerate(samples(ir,e)):
        key='legend-data-'+e['id']+'-swatch-'+str(j)
        element(layer,'rect',id=key,x=x,y=y-9,width=19,height=12,fill=color,stroke='#64748b',stroke_width=.5,data_encoding=e['id'])
        element(layer,'text',id=key+'-value',x=x+25,y=y+3,font_family=family,font_size=10,fill='#172033',_text=label)
        x+=25+font.getlength(label)*.10+17
    if x>width:raise ValueError('Fill key exceeds canvas. Widen drawing or shorten legend labels for '+e['id'])
