"""Source-table driven SVG charts; no statistics or imputation."""
import csv
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from .core import inside, dump, check, safe_svg, sha

NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)


def elem(parent, tag, attrs=None, text=None, **kwargs):
    node = ET.SubElement(parent, '{'+NS+'}'+tag, {k.replace('_','-'):str(v) for k,v in {**(attrs or {}),**kwargs}.items()})
    node.text = text
    return node


def render_chart(ir, root, out):
    cfg = ir['chart']
    if cfg.get('kind', cfg.get('type')) != 'grouped_bar':
        raise ValueError('Only source-driven grouped_bar is implemented; use Agent-authored SVG for other chart forms')
    source = next(s for s in ir['sources'] if s['id'] == cfg['source_id'])
    path = inside(root, source['path'])
    with path.open(encoding='utf-8-sig', newline='') as f:
        table = list(csv.DictReader(f))
    catcol, series = cfg['category_column'], cfg['series']
    if not table or not series or len(series) > 6:
        raise ValueError('Need nonempty data and 1–6 explicit series')
    categories = [r[catcol] for r in table]
    if len(categories) != len(set(categories)):
        raise ValueError('Repeated category keys need an explicit aggregation/workorder; statistics not inferred')
    missing = set(cfg.get('missing_tokens', ['NA', '']))
    records = []
    for i, row in enumerate(table):
        for j, col in enumerate(series):
            raw = row[col]
            value = None if raw in missing else float(raw)
            if value is not None and not math.isfinite(value):
                raise ValueError('Nonfinite numeric data: ' + raw)
            records.append({'source_id':source['id'],'source_sha256':sha(path),'row':i+2,'row_key':row[catcol],
                            'column':col,'raw_value':raw,'parsed_value':value,'status':'missing' if value is None else 'observed',
                            'units':cfg.get('unit',''),'mark_id':None if value is None else f'mark-{i}-{j}',
                            'series_index':j,'category_index':i})
    values = [r['parsed_value'] for r in records if r['parsed_value'] is not None]
    if not values:
        raise ValueError('No observed values: do not construct a fabricated numerical axis')
    width, height = ir['canvas']['width_mm']*4, ir['canvas']['height_mm']*4
    left, right, top, bottom = 65., width-24., 65., height-98.
    if right-left < 120 or bottom-top < 80:
        raise ValueError('Canvas too small for supported chart layout')
    lo, hi = min([0]+values), max([0]+values)
    step = max(10**math.floor(math.log10(max(hi-lo,1)))/2, 0.1)
    step *= max(1, math.ceil((hi-lo)/step/6))
    ymin, ymax = math.floor(lo/step)*step, max(math.ceil(hi/step)*step, step)
    def y(v):
        return bottom - (v-ymin)/(ymax-ymin)*(bottom-top)
    baseline = y(0)
    svg = ET.Element('{'+NS+'}svg', {'width':f"{ir['canvas']['width_mm']}mm",'height':f"{ir['canvas']['height_mm']}mm",
                                  'viewBox':f'0 0 {width} {height}', 'font-family':ir['canvas'].get('font_family','DejaVu Sans'),'font-size':'13','fill':'#172033'})
    elem(svg,'title',text=ir.get('title','Source-driven chart'))
    bg = elem(svg,'g',id='layer-background')
    elem(bg,'rect',id='canvas',x=0,y=0,width=width,height=height,fill='white')
    axes = elem(svg,'g',id='layer-axes')
    elem(axes,'text',id='chart-title',x=left,y=25,font_size=17,text=ir.get('title','Reported values'))
    elem(axes,'text',id='y-label',x=left,y=48,text=cfg.get('y_label','Response ('+cfg.get('unit','')+')'))
    for i in range(round((ymax-ymin)/step)+1):
        v = ymin+i*step
        yy = y(v)
        elem(axes,'line',id=f'grid-{i}',x1=left,y1=yy,x2=right,y2=yy,stroke='#dce3e9',stroke_width=0.8)
        elem(axes,'text',id=f'tick-{i}',x=left-10,y=yy+4,text_anchor='end',text=f'{v:g}')
    elem(axes,'line',id='axis-y',x1=left,y1=top,x2=left,y2=bottom,stroke='#172033',stroke_width=1)
    elem(axes,'line',id='axis-zero',x1=left,y1=baseline,x2=right,y2=baseline,stroke='#172033',stroke_width=1.3)
    colors = ['#0072B2','#D55E00','#009E73','#CC79A7','#E69F00','#666666']
    encoding = [{'series':s,'color':colors[j],'pattern':'horizontal stripes' if j%2 else 'solid','series_index':j} for j,s in enumerate(series)]
    marks = elem(svg,'g',id='layer-marks')
    labels = elem(svg,'g',id='layer-labels')
    gap = (right-left)/len(categories)
    bw = gap*0.72/len(series)
    for i, cat in enumerate(categories):
        elem(labels,'text',id=f'category-{i}',x=left+(i+0.5)*gap,y=bottom+23,text_anchor='middle',text=cat)
    for record in records:
        i, j, v = record['category_index'], record['series_index'], record['parsed_value']
        x = left+(i+0.5)*gap-(len(series)*bw)/2+j*bw
        color = encoding[j]['color']
        if v is None:
            mid = f'missing-{i}-{j}'
            elem(labels,'text',id=mid,x=x+bw/2,y=baseline-10,text_anchor='middle',font_size=11,text='NA')
            record['missing_indicator_id'] = mid
            continue
        record['geometry'] = {'x':x,'y':y(max(v,0)),'width':bw-3,'height':abs(y(v)-baseline),'baseline':baseline}
        attrs = {'id':record['mark_id'],'data-value':str(v),'data-row':str(i+2),'data-column':series[j],'data-unit':record['units']}
        if v == 0:
            elem(marks,'line',attrs,x1=x,y1=baseline,x2=x+bw-3,y2=baseline,stroke=color,stroke_width=3)
        else:
            yy, hh = min(y(v),baseline), abs(y(v)-baseline)
            elem(marks,'rect',attrs,x=x,y=yy,width=bw-3,height=hh,fill=color,stroke='#172033',stroke_width=0.8)
            if j%2:
                for k, line_y in enumerate(range(math.ceil(yy+5),math.floor(yy+hh-1),7)):
                    elem(marks,'line',id=f'stripe-{i}-{j}-{k}',x1=x+1,y1=line_y,x2=x+bw-4,y2=line_y,stroke='white',stroke_width=1)
        elem(labels,'text',id=f'value-{i}-{j}',x=x+(bw-3)/2,y=y(v)-7 if v>=0 else y(v)+16,text_anchor='middle',font_size=12,text=record['raw_value'])
    legend = elem(svg,'g',id='layer-legend')
    for j, enc in enumerate(encoding):
        lx, ly = left+j*(right-left)/len(series), height-50
        elem(legend,'rect',id=f'legend-swatch-{j}',x=lx,y=ly-11,width=20,height=13,fill=enc['color'],stroke='#172033',stroke_width=0.8)
        if j%2:
            for k in [3,7,11]:
                elem(legend,'line',id=f'legend-stripe-{j}-{k}',x1=lx+1,y1=ly-12+k,x2=lx+19,y2=ly-12+k,stroke='white',stroke_width=1)
        elem(legend,'text',id=f'legend-text-{j}',x=lx+28,y=ly,text=enc['series'])
    elem(legend,'text',id='missing-definition',x=left,y=height-22,font_size=11,text='NA = not reported; zero = colored baseline mark. No inferred statistics.')
    out = Path(out)
    ET.ElementTree(svg).write(out/'figure.svg',encoding='utf-8',xml_declaration=True)
    dump(out/'data_map.json',{'marks':records,'encoding':encoding,'axis':{'scale':'linear','domain':[ymin,ymax],'range':[bottom,top],'baseline':0,'unit':cfg.get('unit','')}})
    return {'checks':[], 'changes':[{'change':'Generated chart from actual table','source_sha256':sha(path),'statistics':'none'}]}


def verify_chart(ir, root, out):
    """Independently re-read source cells and actual SVG geometry (tolerance 1e-7 units)."""
    import json
    cfg = ir['chart']
    source = next(s for s in ir['sources'] if s['id'] == cfg['source_id'])
    with inside(root,source['path']).open(encoding='utf-8-sig',newline='') as f:
        rows = list(csv.DictReader(f))
    mapping = json.loads((Path(out)/'data_map.json').read_text(encoding='utf-8'))
    svg = safe_svg(Path(out)/'figure.svg')
    nodes = {n.get('id'):n for n in svg.iter() if n.get('id')}
    domain, yrange = mapping['axis']['domain'], mapping['axis']['range']
    width,height=ir['canvas']['width_mm']*4,ir['canvas']['height_mm']*4
    left,right,top,bottom=65.,width-24.,65.,height-98.
    gap=(right-left)/len(rows)
    bw=gap*0.72/len(cfg['series'])
    baseline=yrange[0]-(0-domain[0])/(domain[1]-domain[0])*(yrange[0]-yrange[1])
    def inv(yy):
        return domain[0]+(yrange[0]-yy)/(yrange[0]-yrange[1])*(domain[1]-domain[0])
    checks = []
    for r in mapping['marks']:
        actual = rows[r['row']-2][r['column']]
        ok = actual == r['raw_value'] and rows[r['row']-2][cfg['category_column']] == r['row_key']
        if actual in cfg.get('missing_tokens',['NA','']):
            ok = ok and r['parsed_value'] is None and r['mark_id'] is None and r.get('missing_indicator_id') in nodes
        else:
            mark = nodes.get(r['mark_id'])
            value = float(actual)
            if mark is None:
                ok = False
            elif value == 0:
                ok = ok and mark.tag.endswith('line') and abs(inv(float(mark.get('y1')))) < 1e-7 and abs(float(mark.get('y2'))-baseline)<1e-7
            else:
                yy, hh = float(mark.get('y')), float(mark.get('height'))
                inferred = inv(yy) if value >= 0 else inv(yy+hh)
                zero_end=yy+hh if value>=0 else yy
                ok = ok and abs(inferred-value) < 1e-7 and abs(zero_end-baseline)<1e-7
            if mark is not None:
                i,j=r['row']-2,cfg['series'].index(r['column'])
                x=left+(i+0.5)*gap-(len(cfg['series'])*bw)/2+j*bw
                observed_x=float(mark.get('x1') if value==0 else mark.get('x'))
                observed_w=float(mark.get('x2'))-observed_x if value==0 else float(mark.get('width'))
                ok = ok and abs(observed_x-x)<1e-7 and abs(observed_w-(bw-3))<1e-7
            ok = ok and r['parsed_value'] == value
        checks.append(check('actual data geometry: '+r['row_key']+'/'+r['column'],ok,{'raw_value':actual,'tolerance_svg_units':1e-7}))
    expected = {(i+2,s) for i in range(len(rows)) for s in cfg['series']}
    checks.append(check('one map per cell',len(mapping['marks'])==len(expected) and {(r['row'],r['column']) for r in mapping['marks']}==expected))
    actual_marks={n.get('id') for n in svg.iter() if n.get('data-value') is not None}
    checks.append(check('no extra plotted observations',actual_marks=={r['mark_id'] for r in mapping['marks'] if r['mark_id']}))
    checks.append(check('series order matches source workorder',[e['series'] for e in mapping['encoding']]==cfg['series']))
    for enc in mapping['encoding']:
        j = enc['series_index']
        legend = nodes.get(f'legend-swatch-{j}')
        text = nodes.get(f'legend-text-{j}')
        correct = legend is not None and legend.get('fill')==enc['color'] and text is not None and text.text==enc['series']
        for r in mapping['marks']:
            if r['series_index']==j and r['mark_id']:
                node=nodes[r['mark_id']]
                correct = correct and node.get('stroke' if r['parsed_value']==0 else 'fill')==enc['color']
        checks.append(check('legend mapping: '+enc['series'],correct))
    return checks
