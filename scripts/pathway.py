#!/usr/bin/env python3
"""Pathway-Evidence offline native-Agent/renderer handoff; no language extraction."""
import sys
sys.dont_write_bytecode = True
import argparse
import datetime
import json
import shutil
import time
from pathlib import Path

from pathwaylib.core import (dump, read, sha, check, probe, load_case, contract_schema,
                             contract_errors, index_inputs, audit_ir, edit_svg, safe_svg, inside, canonical)


from grounding import resolve
import publication_extra as publication

def skeleton(case):
    return {"case_id": case.get("case_id"), "parse": {"status": "ok", "notes": []},
            "case_status": "incomplete", "artifact": {}, "evidence": [], "verification": [],
            "change_log": [], "missing_information": [], "uncertainty": [], "errors": []}


def adapt(result, case, ir):
    schema = contract_schema(case.get("output_contract"))
    props = schema.get("properties", {})
    reserved = {"case_id", "parse", "case_status", "artifact", "evidence", "verification", "change_log",
                "missing_information", "uncertainty", "errors", "sources", "data_map", "edit_audit", "metrics"}
    for key, pointer in ir.get("result_bindings", {}).items():
        if key not in props or key in reserved:
            continue
        try:
            value = result
            for part in pointer.strip("/").split("/"):
                value = value[part.replace("~1", "/").replace("~0", "~")]
            result[key] = value
        except (KeyError, TypeError):
            result["missing_information"].append({"field": key, "reason": "result binding unresolved: "+pointer})
    for key, value in ir.get("result_fields", {}).items():
        if key in props and key not in result and key not in reserved:
            result[key] = value
    for key in schema.get("required", list(props)):
        if key not in result:
            result["missing_information"].append({"field": key, "reason": "No actual result/binding available for requested field"})
    emitted = {k: v for k, v in result.items() if k in props or k == "case_id"} if schema.get("additionalProperties") is False else result
    return emitted, contract_errors(schema, emitted)


def files_manifest(out):
    names = {"figure_ir.json", "data_map.json", "data_encoding_map.json", "legend.json", "layout.json", "edit_audit.json"}
    files = [p for p in out.rglob("*") if p.is_file() and not p.is_symlink() and
             (p.suffix.lower() in {".svg", ".pdf", ".png", ".csv"} or p.name in names)]
    return {p.relative_to(out).as_posix(): {"sha256": sha(p), "size_bytes": p.stat().st_size} for p in sorted(files)}


def write_result(out, result, case, ir):
    emitted, errors = adapt(result, case, ir)
    if result.get("missing_information") and result["case_status"] == "complete":
        result["case_status"] = "incomplete"
        emitted, errors = adapt(result, case, ir)
    # Do not append duplicate contract checks on repeated adaptation.
    result["verification"] = [c for c in result["verification"] if c.get("check") != "output contract"]
    if errors:
        result["case_status"] = "incomplete"
        result["verification"].append(check("output contract", False, errors))
        known = {json.dumps(x, sort_keys=True, ensure_ascii=False) for x in result["missing_information"]}
        for item in errors:
            entry = {"field": "output_contract", "reason": item}
            if json.dumps(entry, sort_keys=True, ensure_ascii=False) not in known:
                result["missing_information"].append(entry)
        emitted, _ = adapt(result, case, ir)
    else:
        result["verification"].append(check("output contract", True))
    dump(out/"diagnostics.json", result)
    dump(out/"result.json", emitted)


def pixel_dimensions(ir, image):
    canvas = ir["canvas"]
    return [round(canvas[k]/25.4*canvas["dpi"]) for k in ["width_mm", "height_mm"]]


def verification(ir, root, out):
    checks = audit_ir(ir, root)
    xml = safe_svg(out/"figure.svg")
    checks.append(check("SVG editable text", any(e.tag.rsplit("}", 1)[-1] == "text" and "".join(e.itertext()).strip() for e in xml.iter())))
    checks.append(check("SVG named layers", sum(e.tag.rsplit("}", 1)[-1] == "g" and bool(e.get("id")) for e in xml.iter()) >= 3))
    for name in ["figure.pdf", "figure.png"]:
        checks.append(check("required export: "+name, (out/name).is_file() and (out/name).stat().st_size > 0))
    try:
        from PIL import Image, ImageChops
        with Image.open(out/"figure.png") as img:
            img.load()
            target = pixel_dimensions(ir, img)
            checks.append(check("PNG pixel size", all(abs(a-b) <= 1 for a, b in zip(img.size, target)), {"actual": list(img.size), "target": target}))
            dpi = img.info.get("dpi", ())
            checks.append(check("PNG DPI", len(dpi) == 2 and all(abs(d-ir["canvas"]["dpi"]) < 1 for d in dpi), list(dpi)))
            rgb = img.convert("RGBA")
            base = Image.new("RGBA", img.size, "white")
            base.alpha_composite(rgb)
            rgb = base.convert("RGB")
            checks.append(check("PNG decoded non-uniform", ImageChops.difference(rgb, Image.new("RGB", img.size, rgb.getpixel((0, 0)))).getbbox() is not None))
    except Exception as exc:
        checks.append(check("PNG decode", False, str(exc)))
    if ir["mode"] in {"mechanism", "custom_svg"}:
        from pathwaylib.mechanism import verify_mechanism_svg
        checks += verify_mechanism_svg(ir, xml)
    if ir["mode"] == "chart":
        from pathwaylib.charts import verify_chart
        checks += verify_chart(ir, root, out)
    if ir["mode"] == "edit":
        audit = read(out/"edit_audit.json")
        original_record = next(s for s in ir["sources"] if s["id"] == ir["edit_source_id"])
        original = inside(root, original_record["path"])
        allowed = {}
        for change in audit["changes"]:
            allowed.setdefault(change["target_id"], []).append(change["field"])
        checks.append(check("independent original hash", sha(original) == audit["original_sha256"]))
        checks.append(check("independent non-target XML", canonical(safe_svg(original), allowed) == canonical(xml, allowed)))
        checks.append(check("original preview exists", (out/"before.png").is_file()))
        if ir.get("instances") and ir.get("relations"):
            from pathwaylib.mechanism import verify_mechanism_svg
            checks += verify_mechanism_svg(ir, xml)
        else:
            checks.append(check("machine-readable source-SVG semantics", None, "Arbitrary source SVG lacks task03 semantic attributes; native before/after source review is mandatory"))
    return checks


def review_checks(ir, out, review_path):
    if not review_path or not Path(review_path).is_file():
        return [check("native semantic and visual review", False, "Awaiting Agent inspection of actual PNG, PDF and sources; use verify --review FILE")]
    review = read(review_path)
    checks = [check("review binds current figure", review.get("figure_sha256") == sha(out/"figure.svg")),
              check("review binds current IR", review.get("ir_sha256") == sha(out/"figure_ir.json")),
              check("review binds current preview", review.get("preview_sha256") == sha(out/"figure.png"))]
    semantic = review.get("semantic_review", {})
    visual = review.get("visual_review", {})
    pdf = review.get("pdf_review", {})
    needed = {o["id"] for o in ir.get("entities", [])+ir.get("instances", [])+ir.get("relations", [])+ir.get("compartments", [])+ir.get("data_encodings", [])}
    if ir["mode"] == "chart":
        needed.add("chart")
    needed.update(p["target_id"] for p in ir.get("edits", []))
    reviewed = {item.get("element_id") for item in semantic.get("items", []) if item.get("status") == "supported"}
    checks.append(check("semantic review element coverage", needed <= reviewed, {"required": sorted(needed), "reviewed": sorted(reviewed)}))
    checks.append(check("no contradicted native review claims", all(item.get("status") == "supported" for item in semantic.get("items", []))))
    checks += [check("native semantic review", semantic.get("status") == "supported" and bool(semantic.get("items")), semantic),
               check("native PNG preview review", visual.get("status") == "pass" and bool(visual.get("observations")), visual),
               check("native PDF preview review", pdf.get("status") == "pass" and bool(pdf.get("observations")), pdf),
               check("workorder coverage review", review.get("coverage", {}).get("status") == "pass", review.get("coverage", {}))]
    checks.append(check("no unresolved blocking uncertainty", not any(u.get("blocking", True) for u in review.get("uncertainty", []))))
    if ir["mode"] == "edit":
        before = review.get("before_review", {})
        checks.append(check("native original/before review", before.get("status") == "pass" and bool(before.get("observations")), before))
    dump(out/"review.json", review)
    return checks


def requested_checks(ir, result):
    checks = []
    canvas = ir.get("canvas", {})
    checks.append(check("requested color space supported", canvas.get("color_space", "RGB") in {"RGB", "sRGB"}, canvas.get("color_space", "RGB")))
    formats = ir.get("export_formats", ir.get("constraints", {}).get("required_formats", ["svg", "pdf", "png"]))
    checks.append(check("requested export formats supported", isinstance(formats, list) and set(str(f).lower().lstrip(".") for f in formats) <= {"svg", "pdf", "png"}, formats))
    for name in ir.get("constraints", {}).get("required_checks", []):
        matching = [c for c in result.get("verification", []) if name in c["check"]]
        checks.append(check("mandatory export check: "+name, bool(matching) and all(c["result"] == "pass" for c in matching), matching))
    return checks


def normalize_ir(ir):
    if ir.get("mode") == "edit":
        ir.setdefault("edit_source_id", ir.get("edit", {}).get("source_id"))
        for patch in ir.get("edits", []):
            patch.setdefault("old_value", patch.get("before"))
            patch.setdefault("new_value", patch.get("after"))
    return ir


def make_metrics(ir, result, out, work):
    evidence_checks = {c["check"].split(": ", 1)[1]: c for c in result.get("verification", []) if c.get("check", "").startswith("evidence: ")}
    relations = ir.get("relations", [])
    located = [r["id"] for r in relations if r.get("evidence_ids") and any(evidence_checks.get(e, {}).get("result") == "pass" for e in r["evidence_ids"])]
    relation_svg = {c["check"].split(": ", 1)[1]: c for c in result.get("verification", []) if c.get("check", "").startswith("SVG relation direction/glyph/endpoints: ")}
    endpoint_mismatch = []
    glyph_mismatch = []
    for rid, c in relation_svg.items():
        detail = c.get("detail") if isinstance(c.get("detail"), dict) else {}
        if c["result"] == "fail" and any(isinstance(detail.get(k), dict) and detail[k].get("on_boundary") is False for k in ("source", "target")):
            endpoint_mismatch.append(rid)
        if c["result"] == "fail" and rid not in endpoint_mismatch:
            glyph_mismatch.append(rid)
    compartment_mismatch = []
    for c in result.get("verification", []):
        if c.get("check") == "compartment localization geometry" and c.get("result") == "fail" and isinstance(c.get("detail"), list):
            compartment_mismatch += c["detail"]
    revisions = list((Path(work)/"revisions").glob("*")) if (Path(work)/"revisions").is_dir() else []
    metrics = {"relations_with_original_locator": {"numerator": len(located), "denominator": len(relations), "relation_ids": located},
               "endpoint_mismatch_count": len(set(endpoint_mismatch)), "endpoint_mismatch_ids": sorted(set(endpoint_mismatch)),
               "glyph_or_direction_mismatch_count": len(set(glyph_mismatch)), "glyph_or_direction_mismatch_ids": sorted(set(glyph_mismatch)),
               "compartment_misplacement_count": len(set(compartment_mismatch)), "compartment_misplacement_ids": sorted(set(compartment_mismatch)),
               "unresolved_item_count": len(ir.get("uncertainty", [])),
               "blocking_uncertainty_count": sum(bool(u.get("blocking", True)) for u in ir.get("uncertainty", [])),
               "archived_repair_round_count": len(revisions),
               "scope": "Actual current files and disclosed native IR; not an official score or no-Skill comparison"}
    dump(Path(out)/"metrics.json", metrics)
    result["metrics"] = "metrics.json"


def export_edit_diff(out):
    if not (Path(out)/"before.png").is_file() or not (Path(out)/"figure.png").is_file():
        return check("edit before/after pixel diff", None, "Both decoded previews required")
    from PIL import Image, ImageChops
    with Image.open(Path(out)/"before.png") as a, Image.open(Path(out)/"figure.png") as b:
        if a.size != b.size:
            return check("edit before/after pixel diff", False, "Canvas dimensions changed")
        bbox = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()
        return check("edit before/after pixel diff", bbox is not None, {"difference_bbox": bbox, "note": "Pixel locality still requires native visual inspection"})


def main(args):
    out, work = Path(args.out).resolve(), Path(args.work).resolve()
    case, root, task = load_case(args.case)
    if out == root or out.is_relative_to(root) or work == root or work.is_relative_to(root):
        raise ValueError("Output/work must be separate from immutable input directory")
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    result = skeleton(case)
    if not case.get("case_id"):
        result["missing_information"].append({"field": "case_id", "reason": "Input identifier missing; not fabricated"})
    contract_schema(case.get("output_contract"))
    if args.command == "prepare":
        result["missing_information"].append({"field": "pathway_ir", "reason": "Native Agent must inspect actual biological sources and write reviewed IR"})
        entries = index_inputs(case, root, work)
        result["parse"]["status"] = "partial" if any(e["status"] == "failed" for e in entries) else "ok"
        result["sources"] = entries
        dump(out/"probe.json", probe())
        write_result(out, result, case, {})
        return 0
    if args.command == "verify":
        ir = read(out/"figure_ir.json")
        result = read(out/"diagnostics.json")
        result["verification"] = [c for c in result.get("verification", []) if c.get("stage") == "build"]
        checks = verification(ir, root, out)
        manifest = read(out/"artifact_manifest.json")
        for name, info in manifest.items():
            checks.append(check("artifact integrity: "+name, (out/name).is_file() and sha(out/name) == info["sha256"]))
        result["verification"] += checks+review_checks(ir, out, args.review)
    else:
        if not args.ir:
            raise ValueError("build requires --ir written from native Agent source interpretation")
        ir = normalize_ir(resolve(read(args.ir),root,work))
        settings=ir.pop('publication',{})
        if ir.get("case_id") is not None and ir["case_id"] != case.get("case_id"):
            raise ValueError("IR belongs to a different input case")
        previous = [p for p in out.rglob("*") if p.is_file() and p.name not in {"run_history.json", "probe.json"}]
        if previous:
            archive = work/"revisions"/datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%f")
            for path in previous:
                destination = archive/path.relative_to(out)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(destination))
        dump(out/"figure_ir.json", ir)
        dump(work/"pathway_ir.json", ir)
        result["evidence"] = ir.get("evidence", [])
        result["sources"] = ir.get("sources", [])
        result["uncertainty"] = ir.get("uncertainty", [])
        result["verification"] = audit_ir(ir, root)
        from quality import precheck
        result['verification']+=precheck(3,ir,out)
        if any(c["result"] == "fail" for c in result["verification"]):
            result["case_status"] = "blocked"
            make_metrics(ir, result, out, work)
            write_result(out, result, case, ir)
            return 2
        from pathwaylib.graphics import export_svg
        if ir["mode"] == "custom_svg":
            source = inside(work, ir["custom_svg_path"])
            xml = safe_svg(source)
            ids = {n.get("id") for n in xml.iter() if n.get("id")}
            semantic_ids = {o["id"] for o in ir.get("instances", [])+ir.get("relations", [])+ir.get("compartments", [])}
            if not semantic_ids <= ids:
                raise ValueError("Custom SVG lacks semantic instance/relation/compartment IDs: "+str(sorted(semantic_ids-ids)))
            shutil.copyfile(source, out/"figure.svg")
            generated = {"checks": [check("custom SVG semantic IDs", True)], "changes": [{"change": "Copied native-Agent source-linked custom SVG after safety validation", "sha256": sha(source), "human_confirmation": "not_obtained"}]}
        elif ir["mode"] == "edit":
            generated = edit_svg(ir, root, out)
            original = export_svg(out/"original.svg", out, stem="before", dpi=ir["canvas"]["dpi"])
            result["verification"] += original.get("checks", [])
            result["errors"] += original.get("errors", [])
        elif ir["mode"] == "chart":
            from pathwaylib.charts import render_chart
            generated = render_chart(ir, root, out)
        else:
            from pathwaylib.mechanism import render
            generated = render(ir, root, out)
        result["verification"] += generated.get("checks", [])
        result["change_log"] = generated.get("changes", [])
        publication.decorate(ir,settings,out)
        exports = export_svg(out/"figure.svg", out, dpi=ir["canvas"]["dpi"])
        result["verification"] += exports.get("checks", [])
        result["errors"] += exports.get("errors", [])
        if ir["mode"] == "edit":
            result["verification"].append(export_edit_diff(out))
        for item in result["verification"]:
            item["stage"] = "build"
        result["artifact"] = {"editable_source": "figure.svg", "exports": exports.get("exports", []),
                              "preview": "figure.png" if "figure.png" in exports.get("exports", []) else None,
                              "renderer": exports.get("renderer"), "entity_instances": "entity_instances.csv" if (out/"entity_instances.csv").is_file() else None,
                              "relation_evidence": "relation_evidence.csv" if (out/"relation_evidence.csv").is_file() else None,
                              "legend": "legend.json" if (out/"legend.json").is_file() else None}
        dump(out/"export_report.json", exports)
        for key, src in [("data_map", "data_map.json"), ("edit_audit", "edit_audit.json")]:
            if (out/src).is_file():
                result[key] = src
        for key, filename in ir.get("output_names", {}).items():
            src = {"editable_source": "figure.svg", "pdf": "figure.pdf", "png": "figure.png"}.get(key)
            if src and (out/src).is_file():
                target = inside(out, filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                if target != out/src:
                    shutil.copyfile(out/src, target)
                if key == "editable_source":
                    result["artifact"][key] = filename
                else:
                    result["artifact"]["exports"].append(filename)
        dump(out/"artifact_manifest.json", files_manifest(out))
        result["verification"] += verification(ir, root, out)+review_checks(ir, out, args.review)
    result["verification"] += requested_checks(ir, result)
    # The archive count belongs to the original build. Verification may run
    # in an empty workspace and must never alter the frozen evidence.
    if args.command == "build":
        make_metrics(ir, result, out, work)
    from quality import release_checks
    result['verification']+=release_checks(3,args,ir,root,out,result)
    blocks = bool(result.get("missing_information")) or bool(result.get("errors")) or not case.get("case_id")
    blocks = blocks or any(u.get("blocking", True) for u in ir.get("uncertainty", []))
    result["case_status"] = "complete" if not blocks and all(c["result"] != "fail" for c in result["verification"]) else "incomplete"
    write_result(out, result, case, ir)
    return 0 if result["case_status"] == "complete" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["probe", "prepare", "build", "verify"])
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--ir")
    parser.add_argument("--review")
    args = parser.parse_args()
    if args.command != "probe":
        input_root = Path(args.case).resolve().parent
        for destination in [Path(args.out).resolve(), Path(args.work).resolve()]:
            if destination == input_root or destination.is_relative_to(input_root):
                parser.error("Work/output cannot be inside the immutable input directory")
    start = time.perf_counter()
    code = 0
    try:
        if args.command == "probe":
            dump(Path(args.out)/"probe.json", probe())
        else:
            code = main(args)
    except Exception as exc:
        out = Path(args.out)
        try:
            case = read(args.case)
        except Exception:
            case = {}
        result = skeleton(case)
        result.update(case_status="failed", errors=[{"type": type(exc).__name__, "message": str(exc)}])
        result["parse"]["status"] = "failed"
        result["artifact"] = {n: {"sha256": sha(out/n)} for n in ["figure.svg", "figure.pdf", "figure.png"] if (out/n).is_file()}
        try:
            write_result(out, result, case, {})
        except Exception:
            dump(out/"result.json", result)
            dump(out/"diagnostics.json", result)
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        code = 2
    elapsed = time.perf_counter()-start
    out = Path(args.out)
    history_path = out/"run_history.json"
    history = read(history_path) if history_path.exists() else []
    history.append({"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(), "argv": sys.argv, "seconds": elapsed, "exit_code": code})
    dump(history_path, history)
    print(json.dumps({"command": args.command, "seconds": round(elapsed, 3), "exit_code": code}))
    raise SystemExit(code)
