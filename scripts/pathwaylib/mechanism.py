"""Deterministic, evidence-linked biological mechanism SVG renderer and auditor."""
import csv
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .grammar import KINDS, KIND_LABELS, STATUS_DASH, STATUS_LABELS, dash_for, terminal_markers
from .grammar import chinese, kind_label, status_label, qualifier_label
from .graphics import _font, _wrap, element, local, safe_svg, tag
from .core import check, dump


def base_size(instance, entity):
    if entity.get("kind") == "small_molecule":
        default = (58.0, 58.0)
    elif instance.get("localization") == "membrane_spanning":
        default = (56.0, 70.0)
    else:
        default = (100.0, 50.0)
    return (float(instance.get("width", default[0])), float(instance.get("height", default[1])))


def rgb(value):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)):
        raise ValueError("Data colors must be six-digit RGB hex: " + str(value))
    return tuple(int(str(value)[i:i+2], 16) for i in (1, 3, 5))


def hexcolor(parts):
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in parts)


def numeric_value(record):
    if record is None or record.get("value") is None:
        return None
    value = record["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Continuous data values must be finite numbers")
    return float(value)


def encode_record(encoding, record):
    """Return one canonical visual value; no imputation or statistical transform."""
    if record is None or record.get("value") is None:
        return {"status": "missing", "visual": encoding.get("missing_style")}
    value = record["value"]
    if encoding.get("scale") == "categorical":
        mapping = encoding.get("mapping", {})
        if str(value) not in mapping:
            raise ValueError(f"Unmapped categorical value {value!r} in {encoding['id']}")
        if record.get("raw_value") is not None and str(record["raw_value"]) != str(value):
            raise ValueError("Categorical value differs from its source raw_value")
        return {"status": "observed", "value": value, "visual": mapping[str(value)]}
    number = numeric_value(record)
    if record.get("raw_value") is not None:
        try:
            raw_number = float(record["raw_value"])
        except (TypeError, ValueError):
            raise ValueError("Numeric value raw_value must be numeric")
        if not math.isfinite(raw_number) or abs(raw_number-number) > 1e-12:
            raise ValueError("Numeric value differs from its source raw_value")
    d0, d1 = [float(v) for v in encoding["domain"]]
    if d1 <= d0:
        raise ValueError("Encoding domain must be increasing")
    clipped = min(d1, max(d0, number))
    t = (clipped-d0)/(d1-d0)
    channel = encoding["channel"]
    if channel == "fill":
        colors = encoding["range"]
        if len(colors) == 2:
            a, b, local_t = colors[0], colors[1], t
        elif len(colors) == 3:
            a, b, local_t = (colors[0], colors[1], t*2) if t <= .5 else (colors[1], colors[2], (t-.5)*2)
        else:
            raise ValueError("Continuous fill needs two or three RGB colors")
        ca, cb = rgb(a), rgb(b)
        visual = hexcolor(tuple(ca[i]+(cb[i]-ca[i])*local_t for i in range(3)))
    elif channel in {"node_size", "edge_width"}:
        lo, hi = [float(v) for v in encoding["range"]]
        if lo <= 0 or hi <= 0:
            raise ValueError("Size and width ranges must be positive")
        visual = lo+(hi-lo)*t
        if channel == "node_size":
            visual = round(visual, 6)
    else:
        raise ValueError("Unsupported data channel: " + channel)
    return {"status": "observed", "value": number, "clipped": number < d0 or number > d1, "t": t, "visual": visual}


def encoding_index(ir):
    return {e["id"]: e for e in ir.get("data_encodings", [])}


def visual_values(ir, obj, applies_to):
    result = {}
    for enc in ir.get("data_encodings", []):
        if enc.get("applies_to") != applies_to:
            continue
        record = obj.get("values", {}).get(enc["id"])
        encoded = encode_record(enc, record)
        result[enc["id"]] = {**(record or {}), **encoded}
    return result


def assign_compartments(ir, width, height, top, bottom):
    compartments = ir.get("compartments", [])
    explicit = [all(k in c for k in ("x", "y", "width", "height")) for c in compartments]
    if any(explicit) and not all(explicit):
        raise ValueError("Compartment geometry must be explicit for every compartment or none")
    boxes = {}
    if compartments and all(explicit):
        for c in compartments:
            boxes[c["id"]] = tuple(float(c[k]) for k in ("x", "y", "width", "height"))
        return boxes
    roots = [c for c in compartments if not c.get("parent_id")]
    if not roots and compartments:
        raise ValueError("No root compartment")
    unassigned = any(i.get("compartment_id") is None for i in ir.get("instances", []))
    content_width = width-48-(150 if unassigned else 0)

    def place(node, box):
        x, y, w, h = box
        boxes[node["id"]] = box
        children = [c for c in compartments if c.get("parent_id") == node["id"]]
        if not children:
            return
        inner = (x+10, y+30, w-20, h-42)
        weights = [0.55 if c.get("kind") == "membrane" else 1.0 for c in children]
        total = sum(weights)
        cursor = inner[1]
        for child, weight in zip(children, weights):
            child_h = inner[3]*weight/total
            place(child, (inner[0], cursor, inner[2], child_h))
            cursor += child_h
    if roots:
        root_w = content_width/len(roots)
        for index, root in enumerate(roots):
            place(root, (24+index*root_w, top, root_w-8, bottom-top))
    return boxes


def assign_instances(ir, compartment_boxes, width, height, top, bottom):
    instances = ir.get("instances", [])
    entities = {e["id"]: e for e in ir.get("entities", [])}
    encodings = encoding_index(ir)
    boxes, visuals = {}, {}
    unassigned = [i for i in instances if i.get("compartment_id") is None]
    unassigned_box = None
    if unassigned:
        supplied = ir.get("unassigned_display")
        if supplied:
            unassigned_box = tuple(float(supplied[k]) for k in ("x", "y", "width", "height"))
        elif not compartment_boxes or not any(all(k in c for k in ("x", "y", "width", "height")) for c in ir.get("compartments", [])):
            unassigned_box = (width-164, top, 140, bottom-top)
        else:
            raise ValueError("Explicit compartment layout with unknown localizations needs unassigned_display geometry")
    buckets = {}
    for instance in instances:
        buckets.setdefault(instance.get("compartment_id"), []).append(instance)
    for compartment_id, nodes in buckets.items():
        box = unassigned_box if compartment_id is None else compartment_boxes.get(compartment_id)
        if box is None:
            raise ValueError("Unknown compartment: " + str(compartment_id))
        x, y, w, h = box
        inner = (x+14, y+30, w-28, h-42)
        cols = max(1, min(len(nodes), int(inner[2]/115)))
        rows = max(1, math.ceil(len(nodes)/cols))
        for index, instance in enumerate(nodes):
            entity = entities[instance["entity_id"]]
            bw, bh = base_size(instance, entity)
            cx = inner[0]+(index % cols+.5)*inner[2]/cols
            cy = inner[1]+(index//cols+.5)*inner[3]/rows
            if instance.get("localization") == "membrane_spanning":
                cy = y+h/2
            bx = float(instance.get("x", cx-bw/2))
            by = float(instance.get("y", cy-bh/2))
            encoded = visual_values(ir, instance, "instances")
            visuals[instance["id"]] = encoded
            factor = 1.0
            for enc_id, item in encoded.items():
                if encodings[enc_id]["channel"] == "node_size" and item["visual"] is not None:
                    factor = float(item["visual"])
            center_x, center_y = bx+bw/2, by+bh/2
            boxes[instance["id"]] = (center_x-bw*factor/2, center_y-bh*factor/2, bw*factor, bh*factor)
    return boxes, visuals, unassigned_box


def anchor(box, toward, shape):
    x, y, w, h = box
    cx, cy = x+w/2, y+h/2
    dx, dy = toward[0]-cx, toward[1]-cy
    if abs(dx)+abs(dy) < 1e-9:
        raise ValueError("Cannot anchor an edge to coincident node centers")
    if shape == "ellipse":
        rx, ry = w/2, h/2
        scale = 1/math.sqrt((dx*dx)/(rx*rx)+(dy*dy)/(ry*ry))
    else:
        scale = min((w/2)/abs(dx) if dx else math.inf, (h/2)/abs(dy) if dy else math.inf)
    return cx+dx*scale, cy+dy*scale


def path_points(d):
    commands = re.findall(r"[MLCQZmlcqz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", d or "")
    # Generated paths use absolute M/L or M/C only. This geometry parser is not
    # used for biological language extraction.
    numbers = [float(v) for v in commands[1:] if not re.fullmatch(r"[A-Za-z]", v)]
    if not commands or commands[0] != "M" or len(numbers) < 4:
        raise ValueError("Unsupported relation path")
    return numbers[:2], numbers[-2:]


def render(ir, input_dir, out_dir):
    """Create an editable layered mechanism SVG and evidence/encoding ledgers."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    canvas = ir["canvas"]
    width, height = float(canvas["width_mm"])*4, float(canvas["height_mm"])*4
    entities = {e["id"]: e for e in ir.get("entities", [])}
    instances = ir.get("instances", [])
    relations = ir.get("relations", [])
    compartments = ir.get("compartments", [])
    relation_kinds = list(dict.fromkeys(r["kind"] for r in relations))
    statuses = list(dict.fromkeys(r["evidence_status"] for r in relations))
    legend_rows = math.ceil(len(relation_kinds)/2)+math.ceil(len(statuses)/2)+len(ir.get("data_encodings", []))
    top = 44 if ir.get("title") else 24
    bottom = height-42-legend_rows*34
    if bottom-top < 150:
        raise ValueError("Canvas too short for scientific content and complete legends")
    all_text = [ir.get("title", ""), "Relationship symbols Evidence status Unassigned localization direction unresolved"]
    all_text += [e.get("label", "") for e in entities.values()]
    all_text += [i.get("label") or entities[i["entity_id"]]["label"] for i in instances]
    all_text += [c.get("label", "") for c in compartments]
    all_text += [r.get("qualifier") or "" for r in relations]
    all_text += [r.get("condition") or "" for r in relations]
    all_text += [kind_label(ir,r["kind"])+status_label(ir,r["evidence_status"]) for r in relations]
    if chinese(ir):all_text+=["关系符号证据等级定位未指定方向关系未明缺失"]
    all_text += [str(key) for enc in ir.get("data_encodings",[]) for key in enc.get("mapping",{})]
    all_text += [e.get("legend_title", e["id"])+str(e.get("unit", "")) for e in ir.get("data_encodings", [])]
    family, font_path, font_report = _font("\n".join(all_text), canvas.get("font_family", "DejaVu Sans"), canvas.get("allow_font_fallback", True))
    root = ET.Element(tag("svg"), {"width": f"{width/4:g}mm", "height": f"{height/4:g}mm", "viewBox": f"0 0 {width:g} {height:g}"})
    element(root, "title", _text=ir.get("title", "Source-linked biological mechanism"))
    defs = element(root, "defs", id="definitions")
    marker_shapes = {
        "activation": ("M0 0 L9 5 L0 10 Z", "#334155", "#334155", 9, 5),
        "inhibition": ("M4 0 L4 12", "none", "#334155", 11, 6),
        "transport": ("M0 0 L9 5 L0 10 Z", "#ffffff", "#334155", 9, 5),
    }
    for name, (d, fill, stroke, refx, refy) in marker_shapes.items():
        marker = element(defs, "marker", id="symbol-"+name, markerWidth=12, markerHeight=12, refX=refx, refY=refy, orient="auto-start-reverse", markerUnits="userSpaceOnUse")
        if name=="inhibition":
            element(marker, "path", d="M4 6 L11 6", fill="none", stroke="#ffffff", stroke_width=3)
        element(marker, "path", d=d, fill=fill, stroke=stroke, stroke_width=2.3 if name=="inhibition" else 1.8)
    marker = element(defs, "marker", id="symbol-binding", markerWidth=10, markerHeight=10, refX=5, refY=5, orient="auto", markerUnits="userSpaceOnUse")
    element(marker, "circle", cx=5, cy=5, r=3, fill="#ffffff", stroke="#334155", stroke_width=1.5)
    layers = {name: element(root, "g", id="layer-"+name) for name in ["background", "compartments", "edges", "edge-glyphs", "instances", "labels", "legends"]}
    element(layers["background"], "rect", id="canvas-background", x=0, y=0, width=width, height=height, fill="#ffffff")
    labels = layers["labels"]
    labels.set("font-family", family)
    labels.set("fill", "#172033")
    labels.set("font-size", "13")
    if ir.get("title"):
        element(labels, "text", id="figure-title", x=24, y=23, text_anchor="start", font_size=16, font_weight="bold", _text=ir["title"])
    compartment_boxes = assign_compartments(ir, width, height, top, bottom)
    boxes, instance_visuals, unassigned_box = assign_instances(ir, compartment_boxes, width, height, top, bottom)
    depth = lambda c: 0 if not c.get("parent_id") else 1+depth(next(p for p in compartments if p["id"] == c["parent_id"]))
    for compartment in sorted(compartments, key=depth):
        x, y, w, h = compartment_boxes[compartment["id"]]
        fill = "#f8fafc" if compartment.get("kind") != "membrane" else "#e2e8f0"
        element(layers["compartments"], "rect", id=compartment["id"], x=x, y=y, width=w, height=h, rx=8, fill=fill, stroke="#64748b", stroke_width=1.2, data_parent=compartment.get("parent_id") or "", data_kind=compartment.get("kind", "compartment"), data_evidence=",".join(compartment.get("evidence_ids", [])))
        element(labels, "text", id=compartment["id"]+"-label", x=x+9, y=y+18, text_anchor="start", font_size=11, font_weight="bold", fill="#475569", _text=compartment["label"])
    if unassigned_box:
        x, y, w, h = unassigned_box
        element(layers["compartments"], "rect", id="unassigned-display", x=x, y=y, width=w, height=h, rx=8, fill="#fafafa", stroke="#64748b", stroke_width=1, stroke_dasharray="4 3")
        element(labels, "text", id="unassigned-display-label", x=x+8, y=y+18, text_anchor="start", font_size=10, _text="定位未指定" if chinese(ir) else "Localization unassigned")
    from .lanes import separate,position
    bends=separate(relations,boxes)
    obstacles=list(boxes.values())
    statuses_visible={'observed','reported'}.issubset(statuses)
    edge_paths, relation_visuals = {}, {}
    for rel in relations:
        source_box, target_box = boxes[rel["source"]], boxes[rel["target"]]
        source_entity = entities[instances_by_id(instances, rel["source"])["entity_id"]]
        target_entity = entities[instances_by_id(instances, rel["target"])["entity_id"]]
        source_shape = "ellipse" if source_entity.get("kind") in {"protein", "small_molecule"} else "rect"
        target_shape = "ellipse" if target_entity.get("kind") in {"protein", "small_molecule"} else "rect"
        via = [(float(p["x"]), float(p["y"])) for p in rel.get("via", [])] or bends.get(rel["id"],[])
        if rel["source"] == rel["target"] and not via:
            x, y, w, h = source_box
            dy=h/2*(1-math.sqrt(1-.44**2)) if source_shape=="ellipse" else 0
            start, end = (x+w*.72, y+dy), (x+w*.28, y+dy)
            d = f"M{start[0]:g} {start[1]:g} C{x+w+34:g} {y-55:g} {x-34:g} {y-55:g} {end[0]:g} {end[1]:g}"
            label_x, label_y = x+w/2, y-49
        else:
            start = anchor(source_box, via[0] if via else (target_box[0]+target_box[2]/2, target_box[1]+target_box[3]/2), source_shape)
            end = anchor(target_box, via[-1] if via else (source_box[0]+source_box[2]/2, source_box[1]+source_box[3]/2), target_shape)
            points = [start]+via+[end]
            d = "M"+" L".join(f"{px:g} {py:g}" for px, py in points)
            if via:
                label_x, label_y = via[len(via)//2]
            else:
                label_x, label_y = (start[0]+end[0])/2, (start[1]+end[1])/2-10
        encoded = visual_values(ir, rel, "relations")
        relation_visuals[rel["id"]] = encoded
        stroke_width = 1.8
        for enc_id, item in encoded.items():
            enc = encoding_index(ir)[enc_id]
            if enc["channel"] == "edge_width" and item["visual"] is not None:
                stroke_width = float(item["visual"])
        start_marker, end_marker = terminal_markers(rel["kind"], rel["direction"])
        attrs = {"id": rel["id"], "d": d, "fill": "none", "stroke": "#334155", "stroke_width": stroke_width,
                 "data_source": rel["source"], "data_target": rel["target"], "data_kind": rel["kind"],
                 "data_condition": rel.get("condition") or "", "data_direction": rel["direction"], "data_evidence_status": rel["evidence_status"],
                 "data_evidence": ",".join(rel.get("evidence_ids", []))}
        if start_marker:
            attrs["marker_start"] = "url(#symbol-"+start_marker+")"
        if end_marker:
            attrs["marker_end"] = "url(#symbol-"+end_marker+")"
        dash = dash_for(rel["kind"], rel["evidence_status"])
        if dash:
            attrs["stroke_dasharray"] = dash
        element(layers["edges"], "path", **attrs)
        edge_paths[rel["id"]] = d
        if KINDS[rel["kind"]].get("mid_glyph") == "square":
            glyph_y=label_y if via else ((start[1]+end[1])/2 if rel["source"]!=rel["target"] else y-41.25+dy/4)
            element(layers["edge-glyphs"], "rect", id=rel["id"]+"-modification", x=label_x-4, y=glyph_y-4, width=8, height=8, fill="#ffffff", stroke="#334155", stroke_width=1.4, data_for=rel["id"])
        qualifier_parts = [rel["qualifier"]] if rel.get("qualifier") else []
        if rel.get("condition") and rel["condition"] not in qualifier_parts:
            qualifier_parts.append(rel["condition"])
        if via:label_y+=20 if label_y>max(start[1],end[1]) else -9
        if statuses_visible or rel["evidence_status"] in {"inferred", "hypothesized", "unknown"}:
            qualifier_parts.append(qualifier_label(ir,rel["evidence_status"]))
        if rel["direction"] == "unknown":
            qualifier_parts.append("方向未明" if chinese(ir) else "direction unresolved")
        if rel["kind"] == "unknown" and not qualifier_parts:
            qualifier_parts.append("关系未明" if chinese(ir) else "relationship unresolved")
        if qualifier_parts:
            text = " / ".join(qualifier_parts)
            from PIL import ImageFont
            label_width = ImageFont.truetype(font_path, size=100).getlength(text)/100*10
            label_x,label_y=position(label_x,label_y,label_width,obstacles,width,top-4,bottom,
                    1 if label_y>max(start[1],end[1]) else -1)
            element(layers["labels"], "rect", id=rel["id"]+"-qualifier-background", x=label_x-label_width/2-4, y=label_y-11, width=label_width+8, height=15, rx=2, fill="#ffffff", stroke="none")
            element(layers["labels"], "text", id=rel["id"]+"-qualifier", x=label_x, y=label_y, text_anchor="middle", font_size=10, _text=text)
    for instance in instances:
        entity = entities[instance["entity_id"]]
        x, y, w, h = boxes[instance["id"]]
        fill = instance.get("fill", "#ffffff")
        for enc_id, item in instance_visuals[instance["id"]].items():
            enc = encoding_index(ir)[enc_id]
            if enc["channel"] == "fill" and item["visual"]:
                fill = item["visual"]
            elif enc["channel"] == "fill" and item["status"] == "missing":
                fill = enc.get("missing_style", "#e5e7eb")
        shape = "ellipse" if entity.get("kind") in {"protein", "small_molecule"} else "rect"
        attrs = {"id": instance["id"], "fill": fill, "stroke": "#1e5678", "stroke_width": 1.7,
                 "data_entity": instance["entity_id"], "data_compartment": instance.get("compartment_id") or "",
                 "data_localization": instance.get("localization", "inside"), "data_evidence": ",".join(instance.get("evidence_ids", []))}
        if shape == "ellipse":
            element(layers["instances"], "ellipse", cx=x+w/2, cy=y+h/2, rx=w/2, ry=h/2, **attrs)
        else:
            element(layers["instances"], "rect", x=x, y=y, width=w, height=h, rx=5, **attrs)
        label = instance.get("label") or entity["label"]
        size = float(instance.get("font_size", 13))
        lines = _wrap(label, max(12, w-12), size, font_path)
        text = element(labels, "text", id=instance["id"]+"-label", x=x+w/2, y=y+h/2-(len(lines)-1)*size*.6+size*.35, text_anchor="middle", font_size=size, font_style="italic" if entity.get("kind") == "gene" else "normal")
        for index, line in enumerate(lines):
            element(text, "tspan", id=instance["id"]+"-label-line-"+str(index), x=x+w/2, dy=0 if index == 0 else size*1.2, _text=line)
        # Add a second, non-color cue if a short category fits safely inside the node.
        coded=[("NA" if item["status"]=="missing" else str(item.get("value",""))) for eid,item in instance_visuals[instance["id"]].items() if encoding_index(ir)[eid].get("scale")=="categorical" and encoding_index(ir)[eid]["channel"]=="fill"]
        if len(coded)==1 and 0<len(coded[0])<=5 and len(lines)==1 and h>=size+35 and w>=95:
            color="#19314a"
            if isinstance(fill,str) and len(fill)==7 and fill.startswith('#'):
                try:
                    if sum(int(fill[j:j+2],16)*k for j,k in [(1,.21),(3,.72),(5,.07)])<128:color="#ffffff"
                except ValueError:pass
            text.set("y",str(y+h/2-2))
            text.set("fill",color)
            element(labels,"text",id=instance["id"]+"-class-label",x=x+w/2,y=y+h/2+14,text_anchor="middle",font_size=11,font_weight="bold",fill=color,_text=coded[0])
    legend = make_legend(ir, layers["legends"], family, width, height, bottom, font_path)
    ET.ElementTree(root).write(out/"figure.svg", encoding="utf-8", xml_declaration=True)
    write_ledgers(ir, out, entities, instances, compartment_boxes)
    dump(out/"legend.json", legend)
    dump(out/"data_encoding_map.json", {"instances": instance_visuals, "relations": relation_visuals})
    dump(out/"layout.json", {"instance_boxes": boxes, "compartment_boxes": compartment_boxes, "edge_paths": edge_paths, "units_per_mm": 4, "font": font_report})
    checks = layout_checks(ir, root, boxes, compartment_boxes)
    checks.append(check("font glyph coverage", True, font_report))
    checks += verify_mechanism_svg(ir, root)
    return {"checks": checks, "changes": [{"change": "Generated layered biological mechanism SVG from native-Agent IR", "human_confirmation": "not_obtained"}]}


def instances_by_id(instances, key):
    return next(i for i in instances if i["id"] == key)


def write_ledgers(ir, out, entities, instances, compartment_boxes):
    with (Path(out)/"entity_instances.csv").open("w", encoding="utf-8", newline="") as handle:
        fields = ["entity_id", "instance_id", "display_label", "entity_kind", "aliases", "species", "compartment_id", "localization", "evidence_ids"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for instance in instances:
            entity = entities[instance["entity_id"]]
            writer.writerow({"entity_id": entity["id"], "instance_id": instance["id"], "display_label": instance.get("label") or entity["label"], "entity_kind": entity.get("kind", ""), "aliases": "|".join(entity.get("aliases", [])), "species": entity.get("species") or "", "compartment_id": instance.get("compartment_id") or "", "localization": instance.get("localization", "inside"), "evidence_ids": "|".join(instance.get("evidence_ids", []))})
    evidence = {e["id"]: e for e in ir.get("evidence", [])}
    with (Path(out)/"relation_evidence.csv").open("w", encoding="utf-8", newline="") as handle:
        fields = ["relation_id", "kind", "direction", "source_instance", "target_instance", "condition", "evidence_status", "qualifier", "evidence_ids", "source_locators"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for rel in ir.get("relations", []):
            locators = []
            for eid in rel.get("evidence_ids", []):
                item = evidence[eid]
                locators.append(item["source_id"]+":"+json_compact(item["locator"]))
            writer.writerow({"relation_id": rel["id"], "kind": rel["kind"], "direction": rel["direction"], "source_instance": rel["source"], "target_instance": rel["target"], "condition": rel.get("condition") or "", "evidence_status": rel["evidence_status"], "qualifier": rel.get("qualifier") or "", "evidence_ids": "|".join(rel.get("evidence_ids", [])), "source_locators": "|".join(locators)})


def json_compact(value):
    import json
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def make_legend(ir, layer, family, width, height, bottom, font_path):
    relation_kinds = list(dict.fromkeys(r["kind"] for r in ir.get("relations", [])))
    statuses = list(dict.fromkeys(r["evidence_status"] for r in ir.get("relations", [])))
    element(layer,"line",id="legend-separator",x1=24,x2=width-24,y1=bottom-4,y2=bottom-4,stroke="#cbd5e1",stroke_width=1)
    element(layer, "text", id="legend-relations-title", x=24, y=bottom+18, font_family=family, font_size=11, font_weight="bold", fill="#172033", _text="关系符号" if chinese(ir) else "Relationship symbols")
    records = []
    for index, kind in enumerate(relation_kinds):
        col, row = index % 2, index//2
        x, y = 24+col*(width-48)/2, bottom+40+row*30
        attrs = {"id": "legend-relation-"+kind, "d": f"M{x:g} {y:g} H{x+42:g}", "fill": "none", "stroke": "#334155", "stroke_width": 1.8, "data_kind": kind}
        start, end = terminal_markers(kind, "source_to_target") if kind not in {"regulation", "unknown"} else ((KINDS[kind]["marker"], KINDS[kind]["marker"]) if kind == "bind" else (None, None))
        if start:
            attrs["marker_start"] = "url(#symbol-"+start+")"
        if end:
            attrs["marker_end"] = "url(#symbol-"+end+")"
        dash = KINDS[kind].get("dash")
        if dash:
            attrs["stroke_dasharray"] = dash
        element(layer, "path", **attrs)
        if KINDS[kind].get("mid_glyph"):
            element(layer, "rect", id="legend-relation-"+kind+"-glyph", x=x+18, y=y-4, width=8, height=8, fill="#ffffff", stroke="#334155")
        element(layer, "text", id="legend-relation-"+kind+"-text", x=x+52, y=y+4, font_family=family, font_size=10, fill="#172033", _text=kind_label(ir,kind))
        records.append({"kind": kind, "marker_start": start, "marker_end": end, "stroke_dasharray": dash, "mid_glyph": KINDS[kind].get("mid_glyph")})
    status_start = bottom+40+math.ceil(len(relation_kinds)/2)*30
    element(layer, "text", id="legend-status-title", x=24, y=status_start, font_family=family, font_size=11, font_weight="bold", fill="#172033", _text="证据等级" if chinese(ir) else "Evidence status")
    status_records = []
    for index, status in enumerate(statuses):
        col, row = index % 2, index//2
        x, y = 24+col*(width-48)/2, status_start+22+row*30
        attrs = {"id": "legend-status-"+status, "d": f"M{x:g} {y:g} H{x+42:g}", "fill": "none", "stroke": "#334155", "stroke_width": 1.8, "data_status": status}
        if STATUS_DASH[status]:
            attrs["stroke_dasharray"] = STATUS_DASH[status]
        element(layer, "path", **attrs)
        element(layer, "text", id="legend-status-"+status+"-text", x=x+52, y=y+4, font_family=family, font_size=10, fill="#172033", _text=status_label(ir,status))
        status_records.append({"status": status, "stroke_dasharray": STATUS_DASH[status]})
    data_start = status_start+22+math.ceil(len(statuses)/2)*30
    data_records = []
    for index, enc in enumerate(ir.get("data_encodings", [])):
        y = data_start+index*34
        title = enc.get("legend_title", enc["id"])+(" ("+enc["unit"]+")" if enc.get("unit") else "")
        element(layer, "text", id="legend-data-"+enc["id"]+"-text", x=24, y=y+4, font_family=family, font_size=10, fill="#172033", _text=title)
        if enc["channel"] == "fill":
            from .scales import fill_key
            fill_key(ir,enc,layer,y,title,font_path,family,width)
            data_records.append(enc)
            continue
        elif enc["channel"] == "edge_width":
            lo, hi = enc["range"]
            element(layer, "line", id="legend-data-"+enc["id"]+"-min", x1=210, y1=y, x2=250, y2=y, stroke="#334155", stroke_width=lo, data_encoding=enc["id"])
            element(layer, "line", id="legend-data-"+enc["id"]+"-max", x1=270, y1=y, x2=310, y2=y, stroke="#334155", stroke_width=hi, data_encoding=enc["id"])
        elif enc["channel"] == "node_size":
            lo, hi = enc["range"]
            element(layer, "ellipse", id="legend-data-"+enc["id"]+"-min", cx=225, cy=y, rx=12*lo, ry=7*lo, fill="#ffffff", stroke="#1e5678", data_encoding=enc["id"])
            element(layer, "ellipse", id="legend-data-"+enc["id"]+"-max", cx=280, cy=y, rx=12*hi, ry=7*hi, fill="#ffffff", stroke="#1e5678", data_encoding=enc["id"])
        domain_text = "   /   ".join(str(k) for k in enc.get("domain",list(enc.get("mapping", {}))))
        element(layer, "text", id="legend-data-"+enc["id"]+"-scale", x=330, y=y+4, font_family=family, font_size=9, fill="#475569", _text=domain_text)
        data_records.append(enc)
    return {"relations": records, "evidence_status": status_records, "data_encodings": data_records, "note": "Color is redundant with symbol endpoints and evidence dash patterns; no biological fact is encoded by layout alone."}


def node_box(node):
    name = local(node.tag)
    if name == "ellipse":
        cx, cy, rx, ry = (float(node.get(k)) for k in ("cx", "cy", "rx", "ry"))
        return cx-rx, cy-ry, 2*rx, 2*ry
    if name == "rect":
        return tuple(float(node.get(k, 0)) for k in ("x", "y", "width", "height"))
    raise ValueError("Instance must be an ellipse or rect")


def on_boundary(box, point, shape, tolerance=1.0):
    x, y, w, h = box
    px, py = point
    if shape == "ellipse":
        value = ((px-(x+w/2))/(w/2))**2+((py-(y+h/2))/(h/2))**2
        return abs(value-1) <= .08
    distances = [abs(px-x) if y-tolerance <= py <= y+h+tolerance else math.inf,
                 abs(px-(x+w)) if y-tolerance <= py <= y+h+tolerance else math.inf,
                 abs(py-y) if x-tolerance <= px <= x+w+tolerance else math.inf,
                 abs(py-(y+h)) if x-tolerance <= px <= x+w+tolerance else math.inf]
    return min(distances) <= tolerance


def layout_checks(ir, root, boxes, compartment_boxes):
    checks = []
    overlaps = []
    values = list(boxes.items())
    for index, (aid, a) in enumerate(values):
        for bid, b in values[index+1:]:
            if min(a[0]+a[2], b[0]+b[2]) > max(a[0], b[0]) and min(a[1]+a[3], b[1]+b[3]) > max(a[1], b[1]):
                overlaps.append([aid, bid])
    width, height = float(ir["canvas"]["width_mm"])*4, float(ir["canvas"]["height_mm"])*4
    clipped = [key for key, b in boxes.items() if b[0] < 0 or b[1] < 0 or b[0]+b[2] > width or b[1]+b[3] > height]
    checks += [check("instance overlap", not overlaps, overlaps), check("instance canvas clipping", not clipped, clipped)]
    misplaced = []
    for instance in ir.get("instances", []):
        cid = instance.get("compartment_id")
        if not cid:
            continue
        a, b = boxes[instance["id"]], compartment_boxes[cid]
        if instance.get("localization") == "membrane_spanning":
            if not (a[0] >= b[0] and a[0]+a[2] <= b[0]+b[2] and a[1] < b[1] and a[1]+a[3] > b[1]+b[3]):
                misplaced.append(instance["id"])
        elif a[0] < b[0] or a[1] < b[1] or a[0]+a[2] > b[0]+b[2] or a[1]+a[3] > b[1]+b[3]:
            misplaced.append(instance["id"])
    checks.append(check("compartment localization geometry", not misplaced, misplaced))
    containment = []
    compartments = {c["id"]: c for c in ir.get("compartments", [])}
    for cid, comp in compartments.items():
        parent = comp.get("parent_id")
        if parent:
            a, b = compartment_boxes[cid], compartment_boxes[parent]
            if a[0] < b[0] or a[1] < b[1] or a[0]+a[2] > b[0]+b[2] or a[1]+a[3] > b[1]+b[3]:
                containment.append(cid)
    checks.append(check("nested compartment geometry", not containment, containment))
    return checks


def verify_mechanism_svg(ir, svg_or_path):
    """Re-read actual SVG IDs, path direction, endpoints, markers and legends."""
    root = safe_svg(svg_or_path) if not isinstance(svg_or_path, ET.Element) else svg_or_path
    nodes = {n.get("id"): n for n in root.iter() if n.get("id")}
    entities = {e["id"]: e for e in ir.get("entities", [])}
    instances = {i["id"]: i for i in ir.get("instances", [])}
    checks = []
    for iid, instance in instances.items():
        node = nodes.get(iid)
        ok = node is not None and local(node.tag) in {"rect", "ellipse"}
        if ok:
            ok = node.get("data-entity") == instance["entity_id"] and node.get("data-compartment", "") == (instance.get("compartment_id") or "")
            label = nodes.get(iid+"-label")
            expected = instance.get("label") or entities[instance["entity_id"]]["label"]
            actual_label = " ".join(" ".join(label.itertext()).split()) if label is not None else ""
            ok = ok and label is not None and actual_label == " ".join(expected.split())
        checks.append(check("SVG instance identity/label: "+iid, ok))
    for comp in ir.get("compartments", []):
        node = nodes.get(comp["id"])
        checks.append(check("SVG compartment: "+comp["id"], node is not None and local(node.tag) == "rect" and node.get("data-parent", "") == (comp.get("parent_id") or "")))
    for rel in ir.get("relations", []):
        rid = rel["id"]
        node = nodes.get(rid)
        ok = node is not None and local(node.tag) == "path"
        detail = {}
        if ok:
            expected_start, expected_end = terminal_markers(rel["kind"], rel["direction"])
            actual_start = node.get("marker-start", "").removeprefix("url(#symbol-").removesuffix(")") or None
            actual_end = node.get("marker-end", "").removeprefix("url(#symbol-").removesuffix(")") or None
            expected_dash = dash_for(rel["kind"], rel["evidence_status"])
            ok = (node.get("data-source") == rel["source"] and node.get("data-target") == rel["target"] and
                  node.get("data-kind") == rel["kind"] and node.get("data-direction") == rel["direction"] and
                  node.get("data-evidence-status") == rel["evidence_status"] and actual_start == expected_start and
                  actual_end == expected_end and node.get("stroke-dasharray") == expected_dash)
            try:
                start, end = path_points(node.get("d"))
                for point, iid, at_start in [(start, rel["source"], True), (end, rel["target"], False)]:
                    inode = nodes.get(iid)
                    if inode is None:
                        ok = False
                        continue
                    entity = entities[instances[iid]["entity_id"]]
                    shape = "ellipse" if local(inode.tag) == "ellipse" else "rect"
                    endpoint_ok = on_boundary(node_box(inode), point, shape)
                    ok = ok and endpoint_ok
                    detail["source" if at_start else "target"] = {"instance": iid, "point": point, "on_boundary": endpoint_ok}
            except Exception as exc:
                ok = False
                detail["path_error"] = str(exc)
            detail.update(expected_marker_start=expected_start, expected_marker_end=expected_end, actual_marker_start=actual_start, actual_marker_end=actual_end, expected_dash=expected_dash, actual_dash=node.get("stroke-dasharray"))
            glyph = nodes.get(rid+"-modification")
            ok = ok and ((glyph is not None) if KINDS[rel["kind"]].get("mid_glyph") else True)
        checks.append(check("SVG relation direction/glyph/endpoints: "+rid, ok, detail))
    for enc in ir.get("data_encodings", []):
        objects = ir.get("instances", []) if enc.get("applies_to") == "instances" else ir.get("relations", [])
        for obj in objects:
            encoded = encode_record(enc, obj.get("values", {}).get(enc["id"]))
            node = nodes.get(obj["id"])
            ok = node is not None
            if ok and enc["channel"] == "fill":
                expected = encoded["visual"] or enc.get("missing_style", "#e5e7eb")
                ok = (node.get("fill") or "").lower() == expected.lower()
            elif ok and enc["channel"] == "edge_width":
                expected = encoded["visual"] or 1.8
                ok = abs(float(node.get("stroke-width"))-float(expected)) < 1e-6
            elif ok and enc["channel"] == "node_size":
                entity = entities[obj["entity_id"]]
                bw, bh = base_size(obj, entity)
                factor = float(encoded["visual"] or 1.0)
                box = node_box(node)
                ok = abs(box[2]-bw*factor) < 1e-5 and abs(box[3]-bh*factor) < 1e-5
            checks.append(check("data encoding actual mark: "+obj["id"]+"/"+enc["id"], ok, encoded))
        if enc['channel']=='fill':
            from .scales import samples
            for j,(label,color) in enumerate(samples(ir,enc)):
                k='legend-data-'+enc['id']+'-swatch-'+str(j)
                tile=nodes.get(k)
                caption=nodes.get(k+'-value')
                checks.append(check('visible value and color '+k,tile is not None and tile.get('fill')==color
                    and caption is not None and ''.join(caption.itertext())==label))
        title = nodes.get("legend-data-"+enc["id"]+"-text")
        checks.append(check("data encoding legend present: "+enc["id"], title is not None and bool("".join(title.itertext()).strip())))
    for kind in dict.fromkeys(r["kind"] for r in ir.get("relations", [])):
        sample = nodes.get("legend-relation-"+kind)
        text = nodes.get("legend-relation-"+kind+"-text")
        ok = sample is not None and text is not None and "".join(text.itertext()) == kind_label(ir,kind)
        if ok:
            expected_start, expected_end = terminal_markers(kind, "source_to_target") if kind not in {"regulation", "unknown"} else (None, None)
            ok = sample.get("marker-end", "") == ("url(#symbol-"+expected_end+")" if expected_end else "") and sample.get("stroke-dasharray") == KINDS[kind].get("dash")
        checks.append(check("relationship legend matches grammar: "+kind, ok))
    for status in dict.fromkeys(r["evidence_status"] for r in ir.get("relations", [])):
        sample = nodes.get("legend-status-"+status)
        checks.append(check("evidence legend matches grammar: "+status, sample is not None and sample.get("stroke-dasharray") == STATUS_DASH[status]))
    checks += layout_checks(ir, root, {iid: node_box(nodes[iid]) for iid in instances if iid in nodes}, {c["id"]: node_box(nodes[c["id"]]) for c in ir.get("compartments", []) if c["id"] in nodes})
    return checks
