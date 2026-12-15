## 本轮方法参考

只研究公开工作方法，统一由本地独立实现。未复制项目代码、提示词、示例资产或模板，未运行上游脚本。引用并不表示拥有再分发授权。

- [ThalesGroup/agilab](https://github.com/ThalesGroup/agilab/blob/aec9394ddd9caab63ee4c7544ed2e2ec2c22618e/.claude/skills/scientific-svg-figures/SKILL.md) · 先确定图稿的使用尺寸，再做层级、标注与路径检查。
- [xuxu88239/scientific-diagram-skill](https://github.com/xuxu88239/scientific-diagram-skill/blob/b5c453796b04b5bcd5b3b0d5c10ac83b583c4e75/SKILL.md) · 从端点、条件和图例分别核对关系，再核对交付文件。

# V4 design references

[NetworkX](https://github.com/networkx/networkx/blob/a4dde6c97addfaaffe2f4734208b666c09bbcd5a/networkx/classes/multidigraph.py#L22-L35) at a4dde6c97addfaaffe2f4734208b666c09bbcd5a. BSD-3-Clause. Distinct edges keep their own IDs, source locations and conditions. The drawing code separates their paths while retaining user bends.

[Markvis instructions](https://github.com/geekplux/markvis/blob/fd13ec9d6bda8b1d0aedd985550e9bc355c1c585/skills/markvis/SKILL.md#L14) at fd13ec9d6bda8b1d0aedd985550e9bc355c1c585. MIT. Its focus on editable source records informed the lookup instructions above the runbook. The implementation indexes SVG IDs and exact evidence references locally.

Design reading only. No upstream code, instructions, assets or new runtime dependencies included.

# Method provenance for the current revision

[sbgn/libsbgn / resources/SBGN.xsd](https://github.com/sbgn/libsbgn/blob/2aae05bb5c28b6d61757f8f3123bea505d57a20b/resources/SBGN.xsd#L1058-L1119) at 2aae05bb5c28b6d61757f8f3123bea505d57a20b, Git blob 0ff658e991c843b8a9fc6f93142e1f36625e9176. Upstream dual-license notices apply to libSBGN. No schema is bundled.

The arc definition and separate endpoint references informed checks of instance identity and visual direction. No SBGN certification is claimed. Consulted for design only. No source files, fragments, prompts, assets or executable dependencies were imported from this repository. All new runtime logic was written locally. Runtime is offline.

## Earlier submission history (claims below refer to the earlier version only)

# Sources, internal reuse and implementation boundaries

Read 2026-12-14 from the task-provided `OPEN_SOURCE.md` and `AGENT_PROMPT.md`. No upstream source, artwork, template, font or Skill text was fetched, copied or redistributed for this task. No network access, credentials, installation, upload or publication was used. The links below are provenance references, not this entry's GitHub link.

## Independently implemented methods from provided reading cards

| Provided reference and fixed material | Method independently implemented here | Destination and verification boundary |
|---|---|---|
| libSBGN `SBGN.xsd` arc class and endpoints, commit `2aae05bb5c28b6d61757f8f3123bea505d57a20b`, `resources/SBGN.xsd#L1058-L1119`, LGPL-2.1-or-later OR Apache-2.0 ([source](https://github.com/sbgn/libsbgn/blob/2aae05bb5c28b6d61757f8f3123bea505d57a20b/resources/SBGN.xsd#L1058-L1119)) | Explicit relation kinds with distinct line/end-glyph conventions; a legend keyed to the same grammar; independent re-reading of path endpoints and markers from the final SVG. | `scripts/pathwaylib/grammar.py` (`KINDS`, `terminal_markers`, `dash_for`) and `mechanism.py` (`verify_mechanism_svg`). SBGN-inspired but not certified SBGN; no XSD text was copied. |
| Cytoscape.js `compounds.mjs` parent/parents, commit `74bc7328f536883bbe36f09637c79ecbaa34864f`, MIT ([source](https://github.com/cytoscape/cytoscape.js/blob/74bc7328f536883bbe36f09637c79ecbaa34864f/src/collection/compounds.mjs#L5-L40)) | Keep containment as a parent chain separate from interaction edges; verify acyclic containment, nested-compartment geometry and instance membership. | `core.py` (`acyclic containment`, `instance compartment`, `compartment localization geometry`, `nested compartment geometry`) and `mechanism.py` (`assign_compartments`, `layout_checks`). A plain parent index; no Cytoscape code copied. |
| Cytoscape.js `properties.mjs` source/target arrow properties, commit `74bc7328f536883bbe36f09637c79ecbaa34864f`, MIT ([source](https://github.com/cytoscape/cytoscape.js/blob/74bc7328f536883bbe36f09637c79ecbaa34864f/src/style/properties.mjs#L469-L487)) | Separate marker/end-shape settings per endpoint; map relation kinds to line type, start/end glyph and legend; re-read `marker-start`/`marker-end` and path direction from actual SVG rather than trusting a color. | `grammar.py` and `mechanism.py` (`render` edges, `verify_mechanism_svg` direction/glyph/endpoint checks). |

## Author-owned internal code reuse

With the task's explicit authorization, general input-isolation, JSON-contract, safe-SVG patch and export modules were copied from the author's own prior `scifigure-guard` submission for a different challenge, then adapted independently here. `scripts/pathwaylib/core.py` and `scripts/pathwaylib/graphics.py` are modified; `grammar.py`, `mechanism.py`, `charts.py`, `pathway_ir.schema.json`, rules and examples are task03-specific. There is no cross-task import, path, package or runtime dependency. All development tests were rerun here. The prior task's GitHub URL and submission artifacts were deliberately excluded.

## Installed libraries actually called

- **Matplotlib** (Agg, paths/patches/text, PDF/PNG writer, font discovery) and **Pillow** (font measurement, PNG decode/metadata/pixel checks) provide the strict fallback export and image inspection.
- **fontTools** parses cmap/name tables and SVG paths for the fallback. Font collections are checked at face 0; this limitation is disclosed.
- **jsonschema** validates the pathway IR and actual output contracts.
- **Python standard library** performs deterministic CSV/JSON parsing, hashing, XML construction/parsing, containment and source-preserving patches.
- **Poppler** commands actually present (`pdfinfo`, `pdffonts`, `pdftoppm`) inspect page dimensions, embedded fonts and real PDF previews. CairoSVG, Inkscape and rsvg-convert were unavailable in development and are not required by the tested path.

`probe` records actual runtime versions/commands instead of assuming these development versions. Licenses for installed libraries remain with those host installations; no binaries or third-party license texts are redistributed here. Exact upstream license obligations were reviewed only to the extent documented in the provided reading cards. No source code from those projects is included.

No public project URL is supplied, `GITHUB_URL.txt` is intentionally absent, and no GitHub bonus or official-harness result is claimed.
