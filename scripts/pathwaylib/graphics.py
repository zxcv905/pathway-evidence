"""Editable scientific SVG and strict, offline SVG-derived vector export.

Independently implemented. The Matplotlib adapter deliberately supports a small
SVG grammar; unsupported visual content fails instead of disappearing silently.
"""
import copy
import importlib
import json
import math
import re
import shutil
import subprocess
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path

SVG = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG)


def tag(name):
    return '{' + SVG + '}' + name


def local(name):
    return name.rsplit('}', 1)[-1]


def element(parent, name, **attrs):
    text = attrs.pop('_text', None)
    node = ET.SubElement(parent, tag(name), {k.replace('_', '-'): str(v) for k, v in attrs.items() if v is not None})
    if text is not None:
        node.text = str(text)
    return node


def safe_svg(path):
    # A single shared parser is used before editing, indexing AND rendering.
    try:
        from .core import safe_svg as parse
    except ImportError:
        from core import safe_svg as parse
    return parse(path)


def _font(text, requested='DejaVu Sans', allow_fallback=True):
    from matplotlib import font_manager
    from fontTools.ttLib import TTFont
    requested = requested.split(',')[0].strip(' \"\'')
    candidates = [requested]
    if allow_fallback:
        candidates += ['DejaVu Sans', 'Arial', 'Noto Sans CJK SC', 'Noto Sans CJK JP', 'Droid Sans Fallback', 'Microsoft YaHei', 'SimHei', 'SimSun']
    needs = {ord(c) for c in text if not c.isspace()}
    tried = []
    for family in dict.fromkeys(candidates):
        try:
            path = font_manager.findfont(font_manager.FontProperties(family=family), fallback_to_default=False)
            with TTFont(path, fontNumber=0, lazy=True) as font:
                cmap = font.getBestCmap() or {}
            missing = sorted(needs - set(cmap))
            tried.append({'family': family, 'path': path, 'missing_codepoints': missing})
            if not missing:
                return family, path, {'requested': requested, 'actual': family, 'substituted': family != requested, 'fallback_allowed': allow_fallback, 'glyphs_checked': len(needs), 'missing_codepoints': []}
        except Exception as exc:
            tried.append({'family': family, 'error': str(exc)})
    raise ValueError('No permitted installed font covers all labels; font attempts: ' + json.dumps(tried, ensure_ascii=False))


def _wrap(text, width, size, font_path):
    from PIL import ImageFont
    font = ImageFont.truetype(font_path, size=100)
    # Measurement at 100 SVG units avoids rounding small font sizes.
    lines = []
    for paragraph in str(text).split('\n'):
        line = ''
        tokens = paragraph.split(' ') if ' ' in paragraph else list(paragraph)
        spacer = ' ' if ' ' in paragraph else ''
        for token in tokens:
            if font.getlength(token) / 100 * size > width:
                if line:
                    lines.append(line + spacer)
                    line = ''
                piece = ''
                for char in token:
                    if piece and font.getlength(piece+char) / 100 * size > width:
                        lines.append(piece)
                        piece = char
                    else:
                        piece += char
                line = piece
                continue
            trial = line + (spacer if line else '') + token
            if line and font.getlength(trial) / 100 * size > width:
                lines.append(line + spacer)
                line = token
            else:
                line = trial
        lines.append(line)
    return lines


def _length(value, default=0):
    if value is None:return default
    text=str(value).strip()
    match=re.fullmatch(r'([-+0-9.eE]+)\s*(px|pt|mm|cm|in)?',text)
    if not match:raise ValueError('Unsupported SVG length: '+text)
    return float(match[1])*{'px':1,'pt':96/72,'mm':96/25.4,'cm':96/2.54,'in':96,None:1}[match[2]]


def dimensions(root):
    width=_length(root.get('width'))
    height=_length(root.get('height'))
    if not width or not height:raise ValueError('SVG requires explicit positive width and height')
    view=[float(x) for x in re.split(r'[ ,]+',root.get('viewBox',f'0 0 {width} {height}').strip())]
    if len(view)!=4 or view[2]<=0 or view[3]<=0:raise ValueError('Invalid SVG viewBox')
    return width/96*25.4,height/96*25.4,view


def _transform(text):
    from matplotlib.transforms import Affine2D
    transform=Affine2D()
    if not text:return transform
    matches=list(re.finditer(r'([A-Za-z]+)\s*\(([^)]*)\)',text))
    if re.sub(r'([A-Za-z]+)\s*\(([^)]*)\)','',text).strip(' ,\t\n'):raise ValueError('Invalid SVG transform')
    for match in matches:
        op=match[1];v=[float(x) for x in re.split(r'[ ,]+',match[2].strip())]
        current=Affine2D()
        if op=='translate':current.translate(v[0],v[1] if len(v)>1 else 0)
        elif op=='scale':current.scale(v[0],v[1] if len(v)>1 else v[0])
        elif op=='rotate':current.rotate_deg_around(v[1],v[2],v[0]) if len(v)==3 else current.rotate_deg(v[0])
        elif op=='matrix' and len(v)==6:current=Affine2D.from_values(*v)
        elif op=='skewX':current.skew_deg(v[0],0)
        elif op=='skewY':current.skew_deg(0,v[0])
        else:raise ValueError('Unsupported SVG transform: '+op)
        # SVG transform functions act on coordinates from right to left.
        transform=current+transform
    return transform


def _path(data):
    from fontTools.pens.basePen import BasePen
    from fontTools.svgLib.path import parse_path
    from matplotlib.path import Path as MPath
    class Pen(BasePen):
        def __init__(self):super().__init__(None);self.vertices=[];self.codes=[]
        def _moveTo(self,p):self.vertices.append(p);self.codes.append(MPath.MOVETO)
        def _lineTo(self,p):self.vertices.append(p);self.codes.append(MPath.LINETO)
        def _curveToOne(self,p1,p2,p3):self.vertices.extend([p1,p2,p3]);self.codes.extend([MPath.CURVE4]*3)
        def _qCurveToOne(self,p1,p2):self.vertices.extend([p1,p2]);self.codes.extend([MPath.CURVE3]*2)
        def _closePath(self):self.vertices.append(self.vertices[0]);self.codes.append(MPath.CLOSEPOLY)
        def _endPath(self):pass
    pen=Pen();parse_path(data,pen)
    return MPath(pen.vertices,pen.codes)


def _matplotlib_svg(root,pdf_path,png_path,dpi):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.patches import Rectangle,FancyBboxPatch,Ellipse,PathPatch
    from matplotlib.path import Path as MPath
    from matplotlib.transforms import Affine2D
    from matplotlib import font_manager
    matplotlib.rcParams['pdf.fonttype']=42
    matplotlib.rcParams['svg.fonttype']='none'
    width_mm,height_mm,view=dimensions(root)
    vx,vy,vw,vh=view
    if abs(width_mm/height_mm-vw/vh)>1e-5:raise ValueError('Fallback requires physical aspect ratio matching viewBox')
    fig=Figure(figsize=(width_mm/25.4,height_mm/25.4),dpi=dpi)
    FigureCanvasAgg(fig)
    ax=fig.add_axes([0,0,1,1]);ax.set_xlim(vx,vx+vw);ax.set_ylim(vy+vh,vy);ax.set_axis_off()
    scale=(width_mm/25.4*72)/vw
    ids={n.get('id'):n for n in root.iter() if n.get('id')}
    diagnostics=[]
    defaults={'fill':'black','stroke':'none','stroke-width':'1','font-family':'DejaVu Sans','font-size':'16','text-anchor':'start','font-weight':'normal','font-style':'normal','opacity':'1'}
    supported={'svg','g','defs','title','desc','metadata','rect','circle','ellipse','line','path','polyline','polygon','text','tspan','marker'}
    visual_attributes={'clip-path','mask','filter','fill-rule','clip-rule','vector-effect','textLength','lengthAdjust','writing-mode'}
    supported_css=set(defaults)|{'stroke-dasharray','stroke-linecap','stroke-linejoin','fill-opacity','stroke-opacity',
                                 'marker-end','marker-start','display','visibility','dominant-baseline'}
    def style_of(node,parent):
        style=dict(parent)
        style.update({local(k):v for k,v in node.attrib.items() if local(k) in defaults or local(k) in {'stroke-dasharray','stroke-linecap','stroke-linejoin','fill-opacity','stroke-opacity','marker-end','marker-start','display','visibility','dominant-baseline'}})
        for chunk in node.get('style','').split(';'):
            if ':' in chunk:
                k,v=chunk.split(':',1)
                k=k.strip()
                if k not in supported_css:
                    raise ValueError('Unsupported SVG CSS appearance property: '+k)
                style[k]=v.strip()
        bad=visual_attributes.intersection(set(node.attrib)|set(style))
        if bad:raise ValueError('Unsupported SVG appearance attributes: '+','.join(sorted(bad)))
        for key in ('fill','stroke'):
            if 'url(' in style.get(key,''):raise ValueError('SVG paint server requires another renderer')
        return style
    def draw(node,parent,transform,marker=False):
        name=local(node.tag)
        if name not in supported:raise ValueError('Unsupported SVG visual element: '+name)
        if name in {'defs','title','desc','metadata'}:return
        style=style_of(node,parent)
        if style.get('display')=='none' or style.get('visibility')=='hidden':return
        transform=_transform(node.get('transform'))+transform
        if name in {'svg','g','marker'}:
            if float(style.get('opacity','1')) != 1:
                raise ValueError('Group compositing opacity requires a full SVG renderer')
            for child in node:draw(child,style,transform,marker)
            return
        alpha=float(style.get('opacity',1))
        if style.get('fill-opacity') not in {None,'1'} or style.get('stroke-opacity') not in {None,'1'}:raise ValueError('Separate fill/stroke opacity unsupported in fallback')
        face=style.get('fill','black');face='none' if face=='none' else face
        stroke=style.get('stroke','none')
        width=_length(style.get('stroke-width','1'))*scale
        matrix=transform.get_matrix()
        sx=math.hypot(matrix[0,0],matrix[1,0]);sy=math.hypot(matrix[0,1],matrix[1,1])
        if stroke!='none':
            if abs(sx-sy)>1e-8 or abs(matrix[0,0]*matrix[0,1]+matrix[1,0]*matrix[1,1])>1e-8:
                raise ValueError('Nonuniform/sheared SVG stroke transforms require a full SVG renderer')
            width*=sx
        kw={'facecolor':face,'edgecolor':stroke,'linewidth':width,'alpha':alpha,'transform':transform+ax.transData}
        patch=None;path=None
        if name=='rect':
            x,y,w,h=(_length(node.get(k)) for k in ('x','y','width','height'))
            rx=_length(node.get('rx'));ry=_length(node.get('ry'),rx)
            if node.get('rx') and node.get('ry') and abs(rx-ry)>1e-7:raise ValueError('Unequal SVG corner radii require a full renderer')
            if rx or ry:
                patch=FancyBboxPatch((x,y),w,h,boxstyle=f'round,pad=0,rounding_size={rx or ry:g}',**kw)
            else:patch=Rectangle((x,y),w,h,**kw)
        elif name in {'circle','ellipse'}:
            cx,cy=_length(node.get('cx')),_length(node.get('cy'))
            rx=_length(node.get('r' if name=='circle' else 'rx'));ry=rx if name=='circle' else _length(node.get('ry'))
            patch=Ellipse((cx,cy),2*rx,2*ry,**kw)
        elif name=='line':
            path=MPath([(_length(node.get('x1')),_length(node.get('y1'))),(_length(node.get('x2')),_length(node.get('y2')))],[MPath.MOVETO,MPath.LINETO])
        elif name=='path':path=_path(node.get('d',''))
        elif name in {'polygon','polyline'}:
            values=[float(x) for x in re.split(r'[ ,\n\t]+',node.get('points','').strip())]
            if len(values)%2:raise ValueError('Invalid SVG points')
            points=list(zip(values[::2],values[1::2]));codes=[MPath.MOVETO]+[MPath.LINETO]*(len(points)-1)
            if name=='polygon':points.append(points[0]);codes.append(MPath.CLOSEPOLY)
            path=MPath(points,codes)
        elif name=='text':
            matrix=transform.get_matrix()
            if abs(matrix[0,0]-1)>1e-8 or abs(matrix[1,1]-1)>1e-8 or abs(matrix[0,1])>1e-8 or abs(matrix[1,0])>1e-8:
                raise ValueError('Scaled/rotated/sheared SVG text requires a full SVG renderer')
            if len(node) and node.text and node.text.strip():
                raise ValueError('Mixed SVG text and tspans require cursor-aware full SVG renderer')
            if len(node)>1 and any(child.get('x') is None for child in node):
                raise ValueError('Inline flowing tspans require a cursor-aware full SVG renderer')
            x,y=_length(node.get('x')),_length(node.get('y'))
            cursor=[x,y]
            def text_run(part,run_style):
                nonlocal cursor
                if part.get('x') is not None:cursor[0]=_length(part.get('x'))
                if part.get('y') is not None:cursor[1]=_length(part.get('y'))
                cursor[0]+=_length(part.get('dx'));cursor[1]+=_length(part.get('dy'))
                value=part.text or ''
                if value:
                    family,path,report=_font(value,run_style.get('font-family','DejaVu Sans'))
                    diagnostics.append(report)
                    size=_length(run_style.get('font-size',16))*scale
                    font=font_manager.FontProperties(fname=path,size=size,weight=run_style.get('font-weight','normal'),style=run_style.get('font-style','normal'))
                    baseline=run_style.get('dominant-baseline','alphabetic')
                    va={'middle':'center','central':'center','hanging':'top','text-before-edge':'top'}.get(baseline,'baseline')
                    ax.text(cursor[0],cursor[1],value,fontproperties=font,color=run_style.get('fill','black'),ha={'start':'left','middle':'center','end':'right'}.get(run_style.get('text-anchor'),'left'),va=va,alpha=alpha,transform=transform+ax.transData)
            text_run(node,style)
            for child in node:
                if local(child.tag)!='tspan':raise ValueError('Only tspan is supported inside SVG text')
                if child.get('transform'):raise ValueError('Transformed tspan unsupported')
                if child.tail and child.tail.strip():raise ValueError('Mixed SVG text tail requires full SVG renderer')
                text_run(child,style_of(child,style))
            return
        elif name=='tspan':raise ValueError('tspan outside text')
        if path is not None:
            patch=PathPatch(path,**kw)
        if patch is not None:
            dash=style.get('stroke-dasharray')
            if dash and dash!='none':patch.set_linestyle((0,tuple(float(x)*scale for x in re.split(r'[ ,]+',dash))))
            patch.set_capstyle({'square':'projecting'}.get(style.get('stroke-linecap','butt'),style.get('stroke-linecap','butt')))
            patch.set_joinstyle(style.get('stroke-linejoin','miter'))
            ax.add_patch(patch)
        if path is not None and not marker:
            for key,at_end in [('marker-end',True),('marker-start',False)]:
                ref=style.get(key)
                if not ref:continue
                match=re.fullmatch(r'url\(#([^\)]+)\)',ref)
                if not match or match[1] not in ids:raise ValueError('Unknown marker reference: '+ref)
                definition=ids[match[1]]
                if local(definition.tag)!='marker':raise ValueError('Marker reference is not marker')
                vertices=path.vertices
                if len(vertices)<2:continue
                point=vertices[-1] if at_end else vertices[0]
                neighbor=vertices[-2] if at_end else vertices[1]
                angle=math.atan2(point[1]-neighbor[1],point[0]-neighbor[0])
                orient=definition.get('orient','0')
                if orient not in {'auto','auto-start-reverse'}:angle=math.radians(float(orient))
                elif orient=='auto-start-reverse' and not at_end:angle+=math.pi
                unit_scale=_length(style.get('stroke-width',1)) if definition.get('markerUnits','strokeWidth')=='strokeWidth' else 1
                marker_transform=Affine2D().translate(-_length(definition.get('refX')),-_length(definition.get('refY'))).scale(unit_scale).rotate(angle).translate(*point)+transform
                if definition.get('viewBox'):raise ValueError('Marker viewBox unsupported in fallback')
                for child in definition:draw(child,defaults,marker_transform,True)
    draw(root,defaults,Affine2D())
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        fig.savefig(pdf_path,format='pdf',dpi=dpi,metadata={'Creator':'Pathway-Evidence SVG DOM vector adapter'})
        fig.savefig(png_path,format='png',dpi=dpi)
    relevant=[str(w.message) for w in caught if 'Glyph' in str(w.message)]
    if relevant:raise ValueError('Missing font glyphs: '+'; '.join(relevant))
    fig.clear()
    return {'font_runs':diagnostics,'supported_svg_subset':True}


def export_svg(svg_path,out_dir,stem='figure',dpi=300):
    """Export actual SVG; no network, shell, placeholder or raster-only PDF."""
    svg_path=Path(svg_path);out_dir=Path(out_dir);out_dir.mkdir(parents=True,exist_ok=True)
    result={'exports':[],'checks':[],'errors':[],'renderer':None}
    pdf_path,png_path=out_dir/(stem+'.pdf'),out_dir/(stem+'.png')
    try:
        root=safe_svg(svg_path)
        width_mm,height_mm,view=dimensions(root)
        px=(round(width_mm/25.4*dpi),round(height_mm/25.4*dpi))
        try:
            import cairosvg
            cairosvg.svg2pdf(url=str(svg_path),write_to=str(pdf_path))
            cairosvg.svg2png(url=str(svg_path),write_to=str(png_path),output_width=px[0],output_height=px[1])
            result['renderer']='CairoSVG '+str(getattr(cairosvg,'__version__','unknown'))
        except ImportError:
            report=_matplotlib_svg(root,pdf_path,png_path,dpi)
            result['renderer']='Matplotlib strict SVG DOM vector adapter'
            result['adapter']=report
        except Exception as exc:
            result.setdefault('warnings',[]).append({'stage':'CairoSVG','error':str(exc),'fallback':'Matplotlib strict SVG DOM adapter'})
            report=_matplotlib_svg(root,pdf_path,png_path,dpi)
            result['renderer']='Matplotlib strict SVG DOM vector adapter'
            result['adapter']=report
        from PIL import Image,ImageChops
        with Image.open(png_path) as image:
            image.load()
            if image.size!=px:
                # Agg floors figure pixels; render at exact requested integers,
                # preserving physical dimensions in PDF and DPI in PNG metadata.
                image=image.resize(px,Image.Resampling.LANCZOS)
            image.save(png_path,dpi=(dpi,dpi))
        with Image.open(png_path) as image:
            image.load();rgb=image.convert('RGB');diff=ImageChops.difference(rgb,Image.new('RGB',rgb.size,rgb.getpixel((0,0))))
            result['checks'].append({'check':stem+' PNG actual dimensions and DPI','result':'pass' if image.size==px and all(abs(x-dpi)<1 for x in image.info.get('dpi',(0,0))) else 'fail','detail':{'pixels':image.size,'dpi':image.info.get('dpi'),'expected_pixels':px}})
            result['checks'].append({'check':stem+' preview nonuniform pixels','result':'pass' if diff.getbbox() else 'fail','detail':'Actual decoded raster; not proof of scientific correctness or readability'})
        if pdf_path.read_bytes().startswith(b'%PDF-'):
            result['exports']=[pdf_path.name,png_path.name]
        if shutil.which('pdfinfo'):
            info=subprocess.run(['pdfinfo',str(pdf_path)],capture_output=True,text=True,errors='replace',timeout=20)
            dims=re.search(r'Page size:\s*([\d.]+)\s*x\s*([\d.]+)\s*pts',info.stdout)
            passed=info.returncode==0 and bool(dims) and abs(float(dims[1])-width_mm/25.4*72)<1 and abs(float(dims[2])-height_mm/25.4*72)<1
            result['checks'].append({'check':stem+' PDF opens and page size','result':'pass' if passed else 'fail','detail':info.stdout or info.stderr})
        else:result['checks'].append({'check':stem+' PDF opens and page size','result':'not_checked','detail':'pdfinfo unavailable'})
        if shutil.which('pdffonts'):
            fonts=subprocess.run(['pdffonts',str(pdf_path)],capture_output=True,text=True,errors='replace',timeout=20)
            lines=[line for line in fonts.stdout.splitlines()[2:] if line.strip()]
            embedded=bool(lines) and all(re.search(r'\byes\s+(?:yes|no)\s+(?:yes|no)\s+\d+\s+\d+\s*$',line) for line in lines)
            result['checks'].append({'check':stem+' PDF fonts embedded','result':'pass' if fonts.returncode==0 and embedded else 'fail','detail':fonts.stdout or fonts.stderr})
        else:result['checks'].append({'check':stem+' PDF fonts embedded','result':'not_checked','detail':'pdffonts unavailable'})
        result['checks'].append({'check':stem+' color space','result':'not_checked','detail':'Generated SVG uses RGB colors; PDF object color space not independently inspected'})
    except Exception as exc:
        result['errors'].append({'stage':'export','error':str(exc)})
        result['checks'].append({'check':stem+' real SVG rendering','result':'fail','detail':str(exc)})
        # Failed/partial backend output is not advertised as an export.
    return result
