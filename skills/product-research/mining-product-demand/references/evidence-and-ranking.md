# Evidence, deduplication and ranking

## Record contract

Use [evidence.schema.json](../examples/evidence.schema.json) as the interchange format. JSONL, SQLite, a database or a user-configured workspace may store equivalent records. Keep raw private material out of public repositories and reports. Store only short evidence excerpts needed for research; obey source licensing and quotation limits. Do not collect unrelated personal data, infer demographics, or attempt cross-platform identity resolution.

A record identifies one post/comment/issue/review, not a theme. Stable ID is a platform namespace plus immutable source item ID (e.g. github:owner/repo:issue:123, reddit:comment:abc, forum:site:post:42); if unavailable, use canonical permalink plus a stable fragment and deterministic hash, retaining the canonical URL. Normalize host, remove tracking parameters, preserve meaningful query parameters and comment anchors. Store separate published, updated, collected and checked times. Unknown values are null. A comment in the same thread can be a separate source record, but not necessarily a distinct demand report. Record source role, actual experience, ask, workaround, paid behavior, counterevidence and evidence type separately.

Confidence: verified primary means the original record was actually read, not that the user's claim is independently proven. A vendor statement verifies a vendor claim, not user adoption. Secondary descriptions and snippets are leads; don't count them as verified reports. Inferences must be labeled and linked to source IDs. Never use synthetic examples as real evidence.

## Deduplication

1. Upsert stable ID; unchanged content is a new observation only if timestamp or status is relevant. Maintain history of material changes and engagement snapshots; do not increment demand for a repeated fetch.
2. Canonicalize crossposts, syndicated posts and repeated excerpts to one origin where proven. Keep duplicate relations and all source URLs. A GitHub duplicate may be a distinct reporter of the same problem: count as an additional reporter only when its own report and distinct platform author are supported.
3. Cluster by job, affected segment and constraint. Multiple comments by the same known account about the same pain count once for the conservative reporter count. Do not merge identities across websites; report cross-platform independent identity as unknown and use distinct threads/platforms as separate breadth measures.
4. Track explicitly stated paid purchase, paid workaround, budget or bounty separately from inferred willingness to pay. Votes, stars, views and installs are attention/adoption proxies, not unique reporters or revenue. A launch by a maker is supply-side evidence; user comments with actual experience may be demand-side.
5. Status changes are not new demand. A shipped fix can retire a hypothesis; unresolved scope or later regression can reopen it. Keep reasons and references.

## Synthesis and scores

State the actual sample: searches executed, platforms inspected, original records read, duplicates, excluded marketing and inaccessible records. Use qualitative labels (recurring across sources, concentrated in a single community/thread, isolated) and lower bounds from verified records. These are convenience samples, not population estimates.

For each opportunity:
- Job / segment / trigger / frequency (when known) / consequence / current workaround.
- Evidence IDs: positive, negative, competitor and unresolved leads; mention what could falsify it.
- Competitor status, latest verified version/date and actual substitute friction.
- Product mapping (shipped with evidence / partial / planned / adjacent / new / unknown).
- Scored dimensions (0-3, null when unknown): demand breadth, urgency/frequency, spending or effort signal, unmet competitive gap, product fit, distribution/demo, delivery feasibility; score recurring cloud value and unit-economics feasibility only when monetization is relevant. Keep observed facts separate from analyst judgments. No composite if important dimensions are unknown; if a user wants a weighted ranking, publish weights and sensitivity to plausible alternatives.
- Confidence: high for repeated verified independent experiences across multiple threads/sources with current competitor checks; medium for a few verified experiences or one well-supported segment; low for isolated, maker-only, stale or unverified material. Confidence describes the observed pattern, not PMF.
- Commercial thesis: payer and recurring job, pricing hypothesis (not a forecast), existing spend or pricing proxy, recurring infrastructure/control-plane value, costs and trust/support risks. For cloud products consider BYOS/managed storage, data residency, auth, quota and egress; never assume all storage providers are cheap or zero-egress.
- Action: pursue test / improve existing / monitor / defer / insufficient evidence. Define smallest experiment, measurable outcome and explicit negative result. Separate reach/virality from revenue.

## Report example (fictional)

A small-business user repeatedly exports reports manually to share with contractors; two other verified threads describe the same workaround. A paid competitor has scheduled exports but not project-scoped delivery. Hypothesis: recurring scoped artifact delivery is useful for teams. Confidence medium; no payment willingness observed. Test a scoped link and delivery log with five real workflows; abandon or revise if users prefer existing export or never reuse it. This fictional example is not a data record or proof of demand.
