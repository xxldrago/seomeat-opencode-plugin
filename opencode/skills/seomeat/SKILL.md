---
name: SEOMEAT
description: Explicit entry point for the SEOMEAT content pipeline. Invoke ONLY when the user explicitly asks to start SEOMEAT (for example «запусти SEOMEAT», «SEOMEAT», «режим SEOMEAT», «СУК», «запусти убийцу копирайтеров», "@seomeat"). Do NOT invoke for ordinary SEO, copywriting, article, or landing-page requests that do not name SEOMEAT.
metadata:
  opencode/autoinvoke: true
---

# SEOMEAT — explicit router

This skill is the only auto-advertised part of the SEOMEAT bundle. Every other
`content-*` skill is registered but hidden from automatic invocation, so a
generic "напиши SEO-статью" request must not enter this pipeline.

## Preconditions

If the user did not explicitly name SEOMEAT, stop and answer their request
normally. Do not silently upgrade a normal content request into a SEOMEAT run.

## Start a run

1. Load the Director skill with the `skill` tool using the exact ID
   `content-system-router`.
2. Follow its instructions. The Director owns routing, modules, quality gates
   and completion; do not invent a parallel workflow.
3. Plugin root is
   `${HOME}/.config/opencode/seomeat-killer-copywriters`.
   The Director resolves it from its own skill directory; use the path it
   returns instead of hardcoding it in commands.
4. Verify the runtime once with the host Python before `init`:

   ```sh
   python3 -X utf8 "<plugin-root>/director/scripts/director_runtime.py" --help
   ```

5. If the user's request has no concrete deliverable (topic, page, audit
   target, series), ask for it before `init`. Never start a run on a guess.

## Loading other modules

The Director may tell you to load a specific module by ID, for example
`content-writing`, `content-research`, `content-semantic-analysis`,
`content-quality-control`. Load exactly those IDs with the `skill` tool. They
are hidden from the model's automatic list by design, not missing.

## Language

Reply in the language the user writes in. All produced content follows the
request's language and the project's Language Profile when one exists.

## Failure rule

If the runtime cannot start, report the concrete error and stop. Do not produce
the requested article manually and do not claim the pipeline completed.
