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

Protected areas (`protected_areas` — auth, authorization, peer identity, crypto, wire protocol, deletion/confinement, capture/recording consent) require **one** focused independent security/design review; a second reviewer of a different kind/model is optional for genuinely novel critical designs, not mandatory by default. Commands are argv lists with `{model}`, `{prompt}`, `{out}` placeholders; never build them by string interpolation. An instruction source can hold the whole reviewer procedure instead.

## Defaults when the user says nothing

1. **Proportional by risk (not mandatory for every task).**
   - **Tier 0 / Tier 1 (low-risk UI, wiring, tests, fixtures, comments, docs, routine changes inside existing contracts):** the executor runs focused checks/gates and real verification; **do not** spawn an independent architecture or code reviewer.
   - **Tier 2 (trust boundaries, auth/revocation, crypto, protocol, deletion/confinement, capture consent, or complex cross-module design):** run **one** focused independent review (not the author's session, preferably a stronger/different model). For coherent multi-slice features, let the feature work end-to-end first and review the coherent batch once rather than slice-by-slice.
1a. **Baseline first.** For a design, the first checklist item: does every row of the *Conflicts and supersessions* table hold? A `keep` that changes behavior is a P1 ([baseline](baseline.md)).
2. **When.** Design review before anything later is built on a new boundary, wire format, trust decision or phase plan. Code review before merging changes that touch security, authorization, lifecycle, data integrity or default-on behavior.
3. **Prompt.** Name the commit range or plan, the files, the threat model or constraints, what is already settled by the owner, what you want judged, and "do not endorse a recommendation just because an earlier round made it". The reviewer must be able to read the tree.
4. **Verdict format.** PASS / PASS WITH FIXES / FAIL with P0-P3 findings, each with file:line and evidence. List all evidence-backed findings in round 1 so the author fixes them in one pass.
5. **Handling findings.** Verify each at file:line yourself. Fix P0/P1 and any reachable security/permission/lifecycle/data-loss P2. Record non-blocking polish/wording P2+ in follow-ups rather than turning them into merge gates.
6. **Stop loops instead of chasing round counts.** Reaching a round count is a signal that the diagnosis or approach is failing — switch approach or escalate rather than re-running the same full review. Never ship a reachable security, permission, or data-loss bug merely because a round limit was reached.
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

## Re-review rounds resume the reviewer (owner, 2026-11-20 & 2026-12-10)

First review of a change is independent of the author; fix-verification rounds **resume the same reviewer session** (`send` back to that reviewer, fix diff + affected callers only). Do **not** spawn an extra fresh "final gate" reviewer after a clean diff re-check unless the fix introduced a new security or trust boundary. Fresh reviewers every round never converge and waste tokens. Rules, numbers and the stop condition: the `model-routing` skill, `guides/session-reuse.md`, section "Review loops".

## Equivalence tables for "behaviour unchanged" claims (owner, 2026-11-25)

When a refactor or move is argued with a table ("old code ↔ new code, behaviour unchanged"), the table counts as evidence only if it has all of:

1. **Short-circuit conditions**: for each judgment, when it does *not* read the state (trust, store, network) and when it returns early. Refactors most often break here.
2. **Public contract column**: whether the signature, the binding between parameters, the trait's method count, or `dyn`/generic return types changed. An unchanged function body does not mean an unchanged contract.
3. **Line numbers taken at tip** (`git show <sha>:path`), or function names only. Stale coordinates are navigation hints, not evidence.
4. **A scope statement**: "this table proves X; it does not prove Y". Without one, reviewers read it as full coverage.

Why (a real case, PR #29 in one project): The inventory and equivalence tables were accurate as a policy map and as body equivalence, but they missed every short-circuit and the one real bug. The function bodies were unchanged, but the new public verifiers took `document` and `creator` as two independent inputs, so the two were no longer bound together. sol found this; the tables could not have shown it.

Title such PRs "function bodies moved unchanged, public boundary narrowed", not "pure move". In #29 both must-fix findings were at the public boundary (the signatures), not in the moved bodies, and the title must not tell reviewers they can skip the signatures.

Lesson (same case, 2026-11-25): when a must-fix is about a library guarantee ("this verifier only accepts X"), do not fix it by asking callers to supply the right thing: a value, a parser, or a one-caller rule enforced by a source scan. Make the library choose for itself. Two rounds of caller-supplied fixes kept the P2 open; moving the grammar to where the library could reach it closed it in one round.
