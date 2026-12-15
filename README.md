# PathwayEvidence

Offline biological mechanism/pathway Skill: native Agent interpretation → evidence-linked entity/instance/relation/compartment IR → deterministic layered SVG with distinguishable relation glyphs → real PDF/PNG → independent file checks and hash-bound native scientific/visual review. It supports nested compartments, membrane-spanning instances, parallel branches, negative feedback, transport, binding/activation/modification/inhibition, linear data encodings (fill/node size/edge width), and source-preserving existing-SVG edits. It is not a biological knowledge model or a statistical-analysis tool.

Load `SKILL.md` in the Agent. Python 3.10+ is required. Prepare/build/verify commands and production paths are in `SKILL.md`. Run `python ABSOLUTE_SKILL/scripts/pathway.py probe --out OUTPUT` to discover actual libraries and commands before choosing a path. No network or API credentials are used at runtime.

For the clearly synthetic minimal example, from any directory:

```bash
python ABSOLUTE_SKILL/scripts/pathway.py prepare --case ABSOLUTE_SKILL/examples/minimal/case.json --work LOCAL_WORK --out LOCAL_OUTPUT
python ABSOLUTE_SKILL/scripts/pathway.py build --case ABSOLUTE_SKILL/examples/minimal/case.json --ir ABSOLUTE_SKILL/examples/minimal/ir.json --work LOCAL_WORK --out LOCAL_OUTPUT
```

The example is explicitly invented and only illustrates the interface. Real generated files are `LOCAL_OUTPUT/figure.svg`, `figure.pdf`, `figure.png`, `figure_ir.json`, `entity_instances.csv`, `relation_evidence.csv`, `layout.json`, `legend.json`, `data_encoding_map.json`, `diagnostics.json`, `artifact_manifest.json` and `result.json`. The first build is incomplete (exit 1) until a native Agent views the real output and writes a hash-bound review following `rules/review.md`. Then:

```bash
python ABSOLUTE_SKILL/scripts/pathway.py verify --case ABSOLUTE_SKILL/examples/minimal/case.json --work LOCAL_WORK --out LOCAL_OUTPUT --review LOCAL_WORK/review.json
```

Exit 0: prepare succeeded or reviewed case complete. Exit 1: incomplete delivery; inspect `diagnostics.json`. Exit 2: blocked/failed execution. Actual artifacts survive late failures; repeated builds archive prior artifacts under `LOCAL_WORK/revisions/`. Inputs are read-only. Every stage records measured seconds and exact arguments in `run_history.json`.

## Dependencies

Host-installed prerequisites, never installed by the Skill itself. The tested complete offline path uses Python 3.12, Matplotlib (Agg SVG/PDF/PNG writer and font discovery), Pillow (font measurement, PNG decode/metadata/pixel checks), fontTools (cmap/name coverage) and jsonschema (IR and contract validation). Poppler `pdfinfo`/`pdffonts`/`pdftoppm` independently inspect PDFs when present; Graphviz is probed but not required. `requirements.txt` lists the host prerequisites. With fewer capabilities the Skill keeps the available editable SVG and reports unavailable stages. No font binaries are bundled; font discovery checks cmap coverage, records replacement and preserves source language. Missing glyph coverage yields failure rather than translation.

Fallback export covers explicit-position text/tspans, markers, paths and basic shapes. Unsupported CSS/paint servers/masks/filters and flowing/transformed text are rejected rather than silently mangled; use a genuinely available compatible renderer or deliver a partial with the editable source preserved.

## Outputs

- `figure.svg` — editable layered master (`layer-background`, `layer-compartments`, `layer-edges`, `layer-edge-glyphs`, `layer-instances`, `layer-labels`, `layer-legends`), stable semantic IDs, evidence attributes.
- `figure.pdf` / `figure.png` — real vector PDF and 300-DPI preview; PNG DPI and PDF page size/embedded fonts are checked.
- `entity_instances.csv`, `relation_evidence.csv` — entity/instance and relation ledgers with evidence IDs and locators.
- `layout.json`, `legend.json`, `data_encoding_map.json` — geometry, grammar legend and numeric encoding records.
- `result.json`, `diagnostics.json` — contract-bound result and full verification detail.

The minimal example is not an official answer. No formal cases, test outputs or private development documents are included. A public project URL has not been authorized, so `GITHUB_URL.txt` is intentionally absent and the GitHub bonus remains pending. See `SOURCES.md` for investigated upstream methods/licenses and exact verification limits.
