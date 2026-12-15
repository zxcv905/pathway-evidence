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
