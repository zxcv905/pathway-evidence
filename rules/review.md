# Current review protocol

Use the generated /app/output/review_template.json as the complete list of fields and element IDs. Copy it to /app/work/review.json only after rendering. Preserve all four hashes including proof_sha256. Open the real PNG, thumbnail and PDF (pdf-view.png is its local raster when available). For edits open original XML, before PNG/PDF, edit audit and the delta. Compare each ID with actual evidence in trace.json and original materials.
Record reviewer, review_method, semantic_review.status and one item per listed ID with concrete reason and source location. Only supported items can pass. Record visual_review, pdf_review and, for edits, before_review with status and specific observations arrays. Set coverage.status and coverage.detail against the requested outputs. Disclose uncertainty. A clean review uses supported for semantics and pass for checked views and coverage. Leave incomplete work unresolved. Never auto-sign. The first build deliberately awaits review. Run verify after inspection. A changed source, render, map or evidence file requires a fresh build, inspection and review. Use an empty output directory after archiving a prior build to work/revisions/.

# Native review rules

Before `verify` can mark a case complete, the native Agent must actually open the rendered products and write `/app/work/review.json` bound to current hashes. Structural checks never prove scientific entailment.

## Required hash binding

`figure_sha256`, `ir_sha256` and `preview_sha256` must equal the SHA-256 of the current `figure.svg`, `figure_ir.json` and `figure.png`. A stale review fails verification.

## Required sections

- `semantic_review.status` must be `supported` and `items[]` must cover every entity, instance, relation, compartment and data-encoding ID. Each item states `status:"supported"` and a reason naming the actual source line/figure/cell it was checked against. Any contradicted claim fails.
- `visual_review.status` must be `pass` with observations from opening the real PNG: direction, end shapes, compartment membership, no overlap/clipping/glyph loss, legend consistency.
- `pdf_review.status` must be `pass` with observations from reopening the real PDF (page size, embedded fonts, selectable text).
- `coverage.status` must be `pass` and state which requested elements and export files were checked.
- `uncertainty[]` must be empty for completion; any blocking unresolved uncertainty prevents complete.

## Edits

For `mode:"edit"`, also inspect `original.svg`, `before.png`/`before.pdf` and `edit_audit.json`, and add a `before_review` section confirming the original was actually opened and that non-target content is unchanged.

The reviewer field must identify who performed the review (e.g. the same native development Agent) and must not claim an independent model or a human review that did not happen.
