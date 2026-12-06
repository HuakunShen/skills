# Rebuilding features from a reference project

When the owner says "look at this repository and bring its features over", the reference is evidence, and its license decides what may be reused.

## 1. Record it at intake

In `00-brief.md`, under *Inputs and references*: the repository URL, the commit or tag you read (not just the branch), and where the local read-only clone is. Clone outside the project's tree, read-only; never add it as a submodule or dependency without a decision.

## 2. License first

Read `LICENSE`, `COPYING`, per-file headers and any `NOTICE` before reading code.

| License family | Examples | What you may do |
|---|---|---|
| Permissive | MIT, BSD, Apache-2.0, ISC, Zlib | Copy with attribution kept; Apache-2.0 also keeps `NOTICE` and patent terms |
| Weak copyleft | MPL-2.0, LGPL, EPL | Copied files keep their license; linking rules vary: record a decision before copying |
| Strong copyleft | GPL, AGPL | Do not copy code into a project with a different license. Clean-room only |
| None or unclear | no license file, "all rights reserved", conflicting headers | Treat as all rights reserved: clean-room only |
| Non-code assets | icons, fonts, sounds, docs | Check each; often a different license |

Using a reference's code in any way other than "permissive with attribution" is a **hard stop** (licensing). Record the license finding as a DEC either way.

## 3. Clean-room when required

- **Spec writer** reads the reference and writes behavior only: what the user sees, inputs and outputs, protocols, edge cases. No code, no identifiers copied beyond public protocol names, no structure that mirrors the source.
- **Implementer** never opens the reference; works from the spec and the project's own code.
- Keep them separate sessions with separate contexts. The spec is reviewed for leaked code before handoff.
- Record who read what in the brief.

## 4. Feature map

Write `research/feature-map.md` in the feature folder (or in `40-Research/` if several features share it):

| Reference feature | Where in the reference (path @ commit) | Have it already? | Want it? (REQ/US) | Effort | License route | Decision |
|---|---|---|---|---|---|---|

Each wanted row becomes requirements (via CR), then features. Rows the owner has not chosen are soft-stop questions with a recommendation; work starts on the recommended ones.

## 5. Keep the trail

Each devlog cites the reference rows it implemented. The report lists them with the license route used, so a later audit can see what came from where.
