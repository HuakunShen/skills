# Ready queue (example)

Optional for projects without feature folders; with v2 features, `devloop.py feature status` lists `ready_slices` instead. One file, updated in place, never a new file per refill.

Format: `- [ ] id | kind | executor/model | what` ; `- [x]` done ; `- [B]` blocked (say by what).
Rule (guides/throughput.md section 1): start every unchecked item now, up to device and quota limits; check RAM and swap headroom before concurrent heavy builds.

- [ ] auth-p1 | TS | <executor> | token refresh contract, after the design review verdict
- [ ] export-s2 | Rust | <executor> | CSV exporter; serial after export-s1 (done)
- [ ] docs-sync | planning | <executor> | update plan for the sync feature
- [B] payments-s1 | TS | - | blocked: DEC-YYYYMMDD-payment-provider-0000 (hard stop: spending money)
- [B] installer-check | owner | - | needs the owner present on the target machine
