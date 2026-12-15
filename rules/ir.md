# Pathway IR authoring rules (native Agent writes, scripts validate)

The IR is the structured record the native Agent writes from actual source interpretation. Write it as UTF-8 JSON to `/app/work/pathway_ir.json` and pass the same file to `build`. Required top-level fields: `schema_version`, `mode`, `sources`, `canvas`, `evidence`.

## Sources and evidence

- `sources[]`: one entry per actually read input, with `id`, `path` relative to the immutable input root, and the real `sha256`.
- `evidence[]`: one entry per fact. Each has a unique `id`, `source_id`, a physical `locator` (line range, page/figure, or table row/column), the exact `quote`, a `claim` limited to what the quote supports, and a `basis` (explicit, native_visual_transcription, or an explicit hypothesis label). Do not invent a locator you did not read.
- Every entity, instance, relation, compartment and data encoding must link evidence via `evidence_ids`.

## Entities, instances and compartments

- `entities[]`: identity-level objects with `id`, `label`, `kind` (gene, protein, complex, family, small_molecule, cell_type, other), optional `aliases`, `species`, and `evidence_ids`. Same name ≠ same entity; homonyms get distinct IDs.
- `instances[]`: display-level objects with `id`, `entity_id`, optional `compartment_id`, `localization` (inside, membrane_spanning, unknown), optional explicit `x`/`y`/`width`/`height`, and `evidence_ids`. One entity may have several display instances; keep the IDs distinct.
- `compartments[]`: nested boxes with `id`, `label`, `kind` (extracellular, cell, membrane, cytoplasm, nucleus, other), optional `parent_id`, and either explicit `x`/`y`/`width`/`height` for all compartments or none. Containment is position, never an interaction edge.

## Relations

- `relations[]`: `id`, `kind` (activate, inhibit, bind, association, correlation, modification, transport, regulation, unknown), `source`, `target` (instance IDs), `direction` (source_to_target, target_to_source, undirected or unknown as allowed by grammar.py), separate condition, qualifier and evidence_status, optional `values` for edge-width encodings, and `evidence_ids`.
- activation = filled arrow; inhibition = T-bar at the target; bind = undirected open ends; modification = arrow plus square glyph and a stated `qualifier`; transport = open arrow and identity-traceable source/target (same entity or explicit cargo/carrier qualifier).
- Unknown direction stays `unknown` and must carry a matching `uncertainty` entry; never draw an arrow on association or correlation.

## Data encodings

- `data_encodings[]`: `id`, `channel` (fill, node_size, edge_width), `applies_to` (instances or relations), `scale`, `domain`, `range`, `missing_style`, `unit`, `legend_title`, and `evidence_ids`.
- Instance/relation `values` keys must exactly equal encoding IDs. Missing values use `missing_style`; never impute, never assume zero, never compute statistics.

## Modes

- `mechanism`: default generation.
- `edit`: requires `edit_source_id` and a bounded `edits[]` plan of exact `old_value` → `new_value` leaf patches on stable IDs.
- `custom_svg`: requires `custom_svg_path` (a safe SVG in `/app/work`) whose IDs cover all instance/relation/compartment IDs.
- `chart`: minimal grouped source-data branch; see `scripts/pathwaylib/charts.py` for its limits.

## Uncertainty and result binding

- `uncertainty[]`: `id`, `element_id`, `kind` (missing, ambiguous, hypothesis, unverified), `blocking` (default true), `detail`. Missing, ambiguous and failed are different entries.
- `result_bindings`/`result_fields` map actual computed values into required `output_contract` fields. Never fill a required field with a schema description or a speculative value.


## Additional supported fields

For supplied annotations only, distinguish canonical entities from their visible instances. Use aliases[] and authority_id on entities only if supported. Resolve same-name displays in one compartment with distinct instance.label strings. When source statements differ in certainty, declare support_level on evidence and evidence_status on the relation. Use observed, reported, inferred, hypothesized or unknown with the source's exact strength. Prefer direct evidence links over mixed-strength bundles. Specify condition separately. Same-context opposing signs require an explicit conflict_note and visible qualifier; unresolved conflicts stay uncertain. Use via as an array of {x,y} bends to separate conditions. Inspect identity.json, context.json, line styles, terminal marks and compartment labels together. No inference of new biological links.
