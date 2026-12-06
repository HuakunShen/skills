# Features

One folder per feature, bug or significant request: `F-<YYYYMMDD>-<slug>-<rand>/`, created by `devloop.py feature new`.

| File or folder | What |
|---|---|
| `00-brief.md` | Intake record: the owner's words, every reference with its exact location, outputs and tracking |
| `events/` | One JSON file per state change; never edited |
| `feature.json` | Generated cache of the replayed events (coordinator only) |
| `research/` | Research that serves only this feature |
| `baseline.md` | Generated: what the design must answer |
| `design.md`, `reviews/` | The design (with its conflicts-and-supersessions table) and its reviews |
| `plan.md` | Slices: write sets, dependencies, blocking decisions, acceptance commands |
| `devlog/` | One devlog per slice; each cites the brief and the references it used |
| `report/` | Final report and its screenshots |
