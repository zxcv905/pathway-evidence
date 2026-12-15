# Output contract rules

`result.json` is the contract-bound deliverable and must satisfy the original `output_contract` from `/input/case.json`.

- Preserve `case_id` exactly as supplied. If it is missing, record that in `missing_information`; never fabricate an identifier.
- Every required contract field must be present with the declared type and level. Fields the run cannot truthfully satisfy stay `missing_information` with a specific reason, not a schema description.
- `case_status` is one of `complete`, `incomplete`, `blocked`, `failed`. Complete requires: no `missing_information`, no `errors`, no blocking `uncertainty`, every verification check passed, and a hash-bound native review.
- Distinguish `parse` success (input read and indexed) from case completion. A structurally valid SVG is not scientific correctness.
- Keep `verification`, `change_log`, `sources`, `evidence` and `artifact` as truthful records of actual files, checks, hashes and revisions. `artifact` always names real editable source, real exports and a real preview.
- Extra outputs the contract does not accept go to allowed side files (`diagnostics.json`, `layout.json`, `legend.json`, `data_encoding_map.json`, `metrics.json`, CSVs), never into `result.json` as invented keys.
- Inputs are read-only. Work belongs in `/app/work`; final results and editable artifacts in `/app/output`. Work/output must never be inside the immutable input directory.
- Runtime is offline and bounded. Preserve partial outputs early; at most two repairs, then deliver honest incomplete status.
