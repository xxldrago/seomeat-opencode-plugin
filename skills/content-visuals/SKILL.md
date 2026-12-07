---
name: content-visuals
description: Create and verify content visuals using AI raster generation, native SVG and source-backed charts; manage Visual Profile changes when requested.
metadata:
  opencode/autoinvoke: false
---

# Content visuals

Read only the branch required by this task:
- Existing Director material: `references/production.md`. Keep its Run Pack and final publication reviewer.
- Visual Profile configuration or training: `references/profile-administration.md`. No material Run Pack is needed for profile-only work.
- Existing legacy managed run: use its returned next-action owner contract and `references/system/references/visual-contract.md`.

Resolve relative paths from this skill root. Every delegated visual creator or
reviewer receives a closed brief with exact input/output paths and fork_turns none.
Do not load full runtime sources, registry or parent history. A direct request for
visuals belonging to a new article starts through content-system-router; it does
not create a parallel legacy material workflow.
