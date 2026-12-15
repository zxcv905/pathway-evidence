"""Task03 biological relation grammar shared by drawing and final-SVG audits.

These are deliberately small, documented graphical conventions, not a claim of
SBGN certification and not a natural-language relation extractor.
"""

KIND_LABELS = {
    "activate": "Activation",
    "inhibit": "Inhibition",
    "bind": "Binding / complex formation",
    "association": "Association (undirected)",
    "correlation": "Correlation (noncausal)",
    "modification": "Covalent modification",
    "transport": "Transport / relocalization",
    "regulation": "Regulation, sign unresolved",
    "unknown": "Unknown relationship",
}

# marker: activation, inhibition, binding, transport, or None.  Binding uses
# circles at both ends; it never silently acquires a causal arrow.
KINDS = {
    "activate": {"marker": "activation", "directions": {"source_to_target", "target_to_source"}},
    "inhibit": {"marker": "inhibition", "directions": {"source_to_target", "target_to_source"}},
    "bind": {"marker": "binding", "directions": {"undirected"}},
    "association": {"marker": None, "directions": {"undirected"}},
    "correlation": {"marker": None, "directions": {"undirected"}, "dash": "2 3"},
    "modification": {"marker": "activation", "directions": {"source_to_target", "target_to_source"}, "mid_glyph": "square"},
    "transport": {"marker": "transport", "directions": {"source_to_target", "target_to_source"}, "dash": "8 4"},
    "regulation": {"marker": None, "directions": {"unknown", "undirected"}, "dash": "6 3"},
    "unknown": {"marker": None, "directions": {"unknown", "undirected"}, "dash": "4 3"},
}

STATUS_LABELS = {
    "observed": "Observed",
    "reported": "Reported",
    "inferred": "Inferred",
    "hypothesized": "Hypothesized / proposed",
    "unknown": "Evidence status unresolved",
}

STATUS_DASH = {
    "observed": None,
    "reported": None,
    "inferred": "7 3",
    "hypothesized": "7 3 2 3",
    "unknown": "2 2",
}


def dash_for(kind, evidence_status):
    """Status dash overrides the default only when it adds uncertainty."""
    status_dash = STATUS_DASH[evidence_status]
    return status_dash or KINDS[kind].get("dash")

ZH_KINDS = dict(activate="激活",inhibit="抑制",bind="结合或形成复合物",association="无向关联",correlation="相关（非因果）",modification="共价修饰",transport="转运或重定位",regulation="调控方向未明",unknown="关系未知")
ZH_STATUS = dict(observed="已观察",reported="文献报告",inferred="推断",hypothesized="假设",unknown="证据等级未明")
def chinese(ir):return str(ir["canvas"].get("language","")).lower().startswith("zh")
def kind_label(ir,key):return (ZH_KINDS if chinese(ir) else KIND_LABELS)[key]
def status_label(ir,key):return (ZH_STATUS if chinese(ir) else STATUS_LABELS)[key]
def qualifier_label(ir,key):return ZH_STATUS[key] if chinese(ir) else key


def terminal_markers(kind, direction):
    """Return marker-start and marker-end names for the visible semantics."""
    marker = KINDS[kind]["marker"]
    if marker is None:
        return None, None
    if marker == "binding":
        return "binding", "binding"
    if direction == "source_to_target":
        return None, marker
    if direction == "target_to_source":
        return marker, None
    raise ValueError("A directed terminal requires explicit source_to_target or target_to_source")


def legend_spec(kind):
    rule = KINDS[kind]
    start, end = terminal_markers(rule and kind, "source_to_target") if rule["directions"] != {"undirected"} and kind not in {"regulation", "unknown"} else ((rule["marker"], rule["marker"]) if kind == "bind" else (None, None))
    return {
        "kind": kind,
        "label": KIND_LABELS[kind],
        "marker_start": start,
        "marker_end": end,
        "stroke_dasharray": rule.get("dash"),
        "mid_glyph": rule.get("mid_glyph"),
        "allowed_directions": sorted(rule["directions"]),
    }
