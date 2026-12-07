## Direct blind A/B setup

An explicit user request to generate two variants for a blind comparison is
this administrative workflow, even though fulfilling it creates text. The two
variants are administrative A/B test assets and must not be routed through `request.yaml`,
`plan` or a production Run Pack. Keep the current Project Pack unchanged.

Before authoring either variant, persist one shared Task containing only the
facts, user goal, safety boundaries and objective acceptance constraints. Run
`ab-environment` against that exact Task and the verified current Project Pack,
binding the same model, tools and budget for both variants. Use separate
producer identities, change exactly one declared component, and obtain a
separate independent passing checker report for each exact artifact. Then pass
the two closed variant specifications to `ab-prepare`. Return only the public
pack and neutral `variant-A`/`variant-B` files; keep the sealed key outside the
public directory and do not reveal it before `ab-record` persists the user's
verdict. Neither preparation nor a verdict activates a profile automatically.
When `ab-record` persists `profile_action: keep_current`, its
`complete_no_profile_change` result is terminal for profile handling: do not
invent an apply transaction or ask for the same decision again. Only
`activate_selected` and `rollback` require the saved follow-up mutation.

Preserve every equality condition from the user's natural request in the
shared Task, not merely as two independent ranges. Before `ab-prepare`, perform
one cross-variant check that proves all locked facts, sources, task settings and
requested equality metrics match; when the user says the volume must be the
same, this includes the exact measured word count. Treat `ab-prepare` as a
one-way commit boundary, not a preview: call it exactly once, only after both
per-variant reports and the cross-variant check pass. Repair and recheck source
artifacts before that call. Never leave two public packs with
`status: awaiting_verdict` for one comparison or present a superseded pair as
current.

Load command help for exact arguments and `../../references/training-and-ab.md`
for the variant and checker contracts. If no manifest-valid Project Pack
exists, stop before generating the pair and request or select project context;
never silently downgrade this workflow to standalone material production.


9. Offer, but never require, blind A/B for an important subjective change.
   Attest the bytes of the actual Task and current verified Project Pack plus
   model, tools and budget. Change exactly one declared component. Keep only
   facts, user goal, safety boundaries and objective acceptance criteria fixed.
   The Task must leave the expression dimensions controlled by the tested
   component free: do not prescribe headings, rhythm, paragraph shape, voice
   or article progression while comparing a style policy that is meant to
   choose them.
10. Copy both verified artifacts to fresh read-only neutral files named only
   `variant-A` and `variant-B`. The public pack contains their hashes and
   attestations, but no source identities or answer-key path. Store the sealed
   key outside the public pack directory and do not overwrite either pack.
11. Record one verdict (`a`, `b`, `tie` or `both_bad`) together with actor,
   timezone-aware timestamp, decision receipt, rationale, liked aspects and
   disliked aspects. Reveal the answer key only after this record is complete.
12. Never treat the verdict alone as activation consent. Present verdict and
   profile action as one optional combined decision: the user may choose a
   variant and `activate_selected`, `keep_current`, `rollback` or leave the
   action undecided in the same receipt. When that action was already recorded,
   execute it transactionally from the saved receipt and do not ask for the
   same confirmation again. If only a verdict was recorded, ask once for the
   still-missing action.
