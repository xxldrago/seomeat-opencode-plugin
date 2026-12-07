# Claude Cowork adapter

Load `skills/content-system-router/SKILL.md` and map Cowork task workers to
the contracts in `registry/skill-contracts.yaml`. Keep writer and final
checker in separate task contexts. Create a fresh dedicated task for the
blueprint redundancy gate. For final text, use the one independent final
checker task itself as the dedicated redundancy reviewer: it receives the full
candidate and complete H2-section pair matrix and returns semantic-concept
verdicts, final redundancy and full acceptance in one response. Never create an
additional sequential post-writer reviewer. Use Project Pack and Run Packs for
durable state, not chat memory.
For a series, one final portfolio checker returns the shared final report and
full-series acceptance; downstream final QC only verifies and binds that result.

If no image generator is attached, return raster prompts and continue with
native SVG/chart generation. Do not claim missing independent checks passed.
