# Collections under one Director

Create one Director run with operation collection. Prepare the existing Series
Pack structure using the bundled `references/series-pack.md` contract (Codex:
anchor skill references/system; Claude: core/system). Keep one shared structure,
scoped fact reuse and distinct member reader jobs, angles and query clusters.
Register it with `collection-plan --run-root COLLECTION --path SERIES_PACK_JSON`.
That command runs the existing structure and Series Pack validators; fix the
reported fields rather than creating a legacy Run Pack. Structure acceptance
must precede member production.
When the user supplies identical headings across members, preserve them: set
`reuse_policy.headings` to `shared_by_request` and `heading_request_ref` to the
saved request containing that instruction. This permits only planned heading
reuse; distinct reader jobs, prose and the complete independent pair review
remain required. Do not abandon the collection or rewrite the user's headings
to satisfy the default uniqueness preference.
This shared Series Pack is not one article with every page's H2 concatenated.
Do not feed that flattened list to the single-article blueprint-reviewer: it
would invent cross-page H2 pairs. The collection contract owns shared structure,
within-page pairs and cross-page comparisons in their proper scopes.

Produce each member with its own Director run and clean writer/editor. Pass the
approved shared structure as an imported content_blueprint plus the member's
request, facts and sources. For a series member, use a custom plan containing only
needed production modules and scoped acceptance; the collection owns the shared
structure and final pair review. Finish members as requested_deliverable_ready
after checking the requested scope. Do not add per-member blueprint/portfolio
reviewers that duplicate the two collection checks.
After initializing the member with operation create, bind its real owner:
`bind-collection-member --run-root MEMBER --collection-root COLLECTION --item-id ID`.
Then use `checkpoint --director-decision accept --reason EVIDENCE --finish
requested_deliverable_ready` on its final production node. No numerical member
scorecard is required. Its publication assessment remains with the collection.
If a good member is already produced, bind it before finish; do not create a
second edit-only Run Pack merely to certify the same unchanged bytes.

Register every member with one `collection-members --run-root COLLECTION
--member item-a=/absolute/member-run --member item-b=/absolute/member-run`.
It checks real final hashes, snapshots native texts, preserves producer identities,
and calls the existing full-pair `verify_content_series`. All expected members are
required. If a member needs repair, continue that member's existing Run Pack and
register a new collection candidate; retain previous candidates and decisions.

Install a one-node custom plan using module portfolio-reviewer. Run the normal
prepare/host/complete/checkpoint sequence. The independent reviewer sees all
within-page H2 pairs and cross-page pairs plus the complete member prose. It also
checks each member's quality in that single pass. `finish` reuses that result and
rechecks its matrix binding; it does not spawn another content reviewer. Delivery
includes every native member, collection manifest and final review in collection.zip.

Use this adapter for Director collections. The legacy managed sequence
series-review-prepare/submit/finalize remains available for existing legacy series
runs; do not mix their state formats or move a run to /tmp to bypass validation.
