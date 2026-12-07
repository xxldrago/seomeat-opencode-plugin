# Visual Profile administration


When the user asks to train or configure the project Visual Profile without
also requesting a material, treat it as Project Pack administration and work
without a production Run Pack or active-run marker. Read the live visual
profile and persist a separate `change-preview` proposal for every changed
trainable envelope such as `raster`, `svg`, or `charts`; `--profile` points to
the live YAML/JSON file and `--target-file` uses its Project Pack-relative path
such as `profiles/visual/default.yaml`. Present the proposals as one approval
set, but do not ask for consent until every promised proposal file exists. A
natural-language list of rules is not a managed preview. On exact approval,
prepare and independently review each project-trainable change before
`change-apply`; apply only the previewed fields and the user's chosen rerun
scope.

Multiple visual proposals previewed together normally share one profile
version and CAS hash. After the user approves the complete set, process fields
in a stable order and never submit a now-stale proposal after an earlier field
has been applied. Before each later field, call `change-preview` again against
the current live profile using exactly the already approved `new_value` and
`behavior_preview`, and record an external mapping from the original proposal
ID to the rebased proposal ID. This metadata-only CAS rebase needs no new
consent only when the field value and behavior preview are
byte-for-byte unchanged and the same approval explicitly covered the complete
set. Then run
its learning preparation, fresh independent review, and apply. If the field or
behavior changes, or another transaction touched that same field, stop and ask
for a fresh preview approval.


Use the training skill’s profile-training branch for independent intake and activation. All delegated reviewers use fork_turns none and exact source/output paths. Read scoped command help only; do not preload the runtime, registry or material-publication protocol. Resolve CLI paths from the content-visuals skill root.
