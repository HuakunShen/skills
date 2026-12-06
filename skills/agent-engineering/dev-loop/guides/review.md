# Review

How review works is configuration, not doctrine. The config's `review` block and any `design_review` / `code_review` instruction sources decide the rest.

## What the config can say

```json
"review": {
  "design": {"when": "new or risky design", "tool": "codex", "model": "<reviewer model>",
             "effort": "high", "command": ["codex","exec","-s","read-only","-m","{model}","-"],
             "prompt_file": "prompts/design-review.md"},
  "code":   {"when": "security, lifecycle, default-on, new auth surface", "tool": "...", "model": "..."},
  "round_limit": 3,
  "reviewer_may_edit": false
}
```

Everything is optional. Missing `tool` and `model` means: ask the user once, or use the strongest available model in a *fresh* context (not the one that wrote the work).

## Reviewer adapters

`review.reviewers` lists who can review, in order of preference:

```json
"reviewers": [
  {"id": "fresh", "kind": "subagent", "notes": "independent context, default"},
  {"id": "codex", "kind": "cli", "command": ["codex", "exec", "-s", "read-only", "-m", "{model}", "-"], "model": "<model>"},
  {"id": "web", "kind": "web-chat", "source_doc": ".repo-local/dev-loop/reviewer-sessions.md", "use_for": ["design_review"]}
]
```

| kind | How | Notes |
|---|---|---|
| `subagent` | The host's own subagent with a fresh context | Default. Independent of the author session. |
| `cli` | Another agent CLI run with `command` (argv list): Codex, Antigravity, Claude, others | Different model families catch different things; good second reviewer for protected areas. |
| `web-chat` | A chat session in a web UI the owner is logged into (for example ChatGPT), driven with the host's built-in browser | Its quota is separate from local CLIs, so it can afford many rounds. |

**web-chat flow.** The owner gives the session URL; record it in a private source document (`source_doc`), never in git: in the docs store when the store is private (a synced drive), or in the untracked `.repo-local/` folder when the store is the repo's git-tracked `docs/`. Typical loop: the owner and the web chat produce design v1 -> the agent reads the code and writes v2 -> v2 is synced to the store -> the agent opens the **same** session in the built-in browser and asks it to review v2 -> iterate until no P1. Save each verdict under the feature's `reviews/` with `source: external-chat` and `source_url` in the header. If the browser is not logged in or the page will not load, say so and fall back to the next reviewer; never type credentials.

Protected areas (`protected_areas`) get a second reviewer of a different kind or model. Web-chat reviewers are optional there, not required. Commands are argv lists with `{model}`, `{prompt}`, `{out}` placeholders; never build them by string interpolation. An instruction source can hold the whole reviewer procedure instead.

## Defaults when the user says nothing

1. **Independence.** The reviewer is not the author's session. Prefer a different model or tool.
1a. **Baseline first.** For a design, the first checklist item: does every row of the *Conflicts and supersessions* table hold? A `keep` that changes behavior is a P1 ([baseline](baseline.md)).
2. **When.** Design review before anything later is built on a boundary, wire format, trust decision or phase plan. Code review for a coherent batch with security, lifecycle, default-on or new-auth surface. Low-risk changes: verify and merge.
3. **Prompt.** Name the commit range or plan, the files, the threat model or constraints, what is already settled by the owner, what you want judged, and "do not endorse a recommendation just because an earlier round made it". The reviewer must be able to read the tree.
4. **Verdict format.** PASS / PASS WITH FIXES / FAIL with P0-P3 findings, each with file:line and evidence.
5. **Handling findings.** Verify each at file:line yourself. Fix P0/P1. Record P2+ in the follow-ups file. A fix touching two sections gets its own check, since defects hide in the composition.
6. **Round limit.** After the limit, merge unless there is a P0 or regression; write residuals down. Re-review a fix only when it changes a security, permission or lifecycle claim.
7. **Output is evidence.** Keep every review output file; run long reviews detached with output in the scratch root and retry if the reviewer is at capacity.
8. **Audit the reviewer occasionally.** Write a short research note on which findings held up; tune rounds and scope from it.

## Plans

A plan meant for a cheaper executor should be executable verbatim: facts tied to files read at a named commit, tests with expected failures, exact code or verified find/replace anchors, negative controls, exact write-set block, a verified/unverified section, and a review-rounds table mapping each finding to its change. Reviewers check executability (anchors exist, signatures match, write sets disjoint, controls prove the stated property).

## Review related work together

Choose review scope by shared interfaces, dependencies and integration behavior.
One review may cover several features in a common plan or a coherent code batch;
record which features, plan revision or commit range the verdict covers. Apply the
[batch boundaries](token-budget.md#reuse-context-before-reading-again) so ready work
can proceed without waiting for unrelated features.

Start with a reviewer independent of the author, then resume that reviewer for
related rounds while its context remains useful. Independence does not require a
fresh reviewer for each feature or fix. Give follow-ups the previous verdict and
findings, the delta since the reviewed version, changed constraints and new checks.
Inspect the delta and affected callers, contracts and interactions; reopen shared
design only where its assumptions changed. Close findings with current evidence.

When replacing the reviewer, supply the common context manifest and review record
instead of the whole author conversation. A summary locates evidence; the reviewer
still reads enough current source to judge the claims independently. A prior PASS
applies only to its recorded scope and version. Extend review when later changes
affect those conclusions, and review the combined diff when integration introduces
behavior that individual lane reviews did not cover.

## Re-review rounds resume the reviewer (owner, 2026-11-20)

First review of a change is fresh; fix-verification rounds resume the same reviewer session (one reviewer, medium effort, fix diff only); one fresh reviewer for the final gate. Fresh reviewers every round never converge and cost the most. Rules, numbers and the stop condition: the `model-routing` skill, `guides/session-reuse.md`, section "Review loops".

## Equivalence tables for "behaviour unchanged" claims (owner, 2026-11-25)

When a refactor or move is argued with a table ("old code ↔ new code, behaviour unchanged"), the table counts as evidence only if it has all of:

1. **Short-circuit conditions**: for each judgment, when it does *not* read the state (trust, store, network) and when it returns early. Refactors most often break here.
2. **Public contract column**: whether the signature, the binding between parameters, the trait's method count, or `dyn`/generic return types changed. An unchanged function body does not mean an unchanged contract.
3. **Line numbers taken at tip** (`git show <sha>:path`), or function names only. Stale coordinates are navigation hints, not evidence.
4. **A scope statement**: "this table proves X; it does not prove Y". Without one, reviewers read it as full coverage.

Why (a real case, PR #29 in one project): The inventory and equivalence tables were accurate as a policy map and as body equivalence, but they missed every short-circuit and the one real bug. The function bodies were unchanged, but the new public verifiers took `document` and `creator` as two independent inputs, so the two were no longer bound together. sol found this; the tables could not have shown it.

Title such PRs "function bodies moved unchanged, public boundary narrowed", not "pure move". In #29 both must-fix findings were at the public boundary (the signatures), not in the moved bodies, and the title must not tell reviewers they can skip the signatures.

Lesson (same case, 2026-11-25): when a must-fix is about a library guarantee ("this verifier only accepts X"), do not fix it by asking callers to supply the right thing: a value, a parser, or a one-caller rule enforced by a source scan. Make the library choose for itself. Two rounds of caller-supplied fixes kept the P2 open; moving the grammar to where the library could reach it closed it in one round.
