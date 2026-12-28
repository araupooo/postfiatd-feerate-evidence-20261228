# postfiatd fee voting and load fee

Technical notes and a synthetic model of two distinct fee mechanisms in
postfiatd at pinned commit
`0085a1ff885d6a446369cf73a4430f75af22be55`:

- **Fee voting** (`FeeVote`): validators advertise target values for the
  base fee, account reserve, and owner reserve in validations on voting
  ledgers; on the following flag ledger the most-voted in-interval values
  are injected as a `ttFEE` pseudo-transaction that rewrites the ledger
  fee schedule.
- **Load fee** (`LoadFeeTrack`): a per-server scale factor (normal = 256)
  driven by local job-queue overload, the median load fee reported by
  trusted validations, and the median cluster load fee; transaction fees
  are scaled by `fee * factor / 256` with floor division.

Contents:

- `evidence/2026-12-27-feerate/REPORT.md` — mechanism walk-through with
  `file:line` citations into the pinned upstream tree, plus observations
  (tie-breaking asymmetry, interval clamping, cluster-fee zero state,
  strict unlimited-fee boundary).
- `evidence/2026-12-27-feerate/harness/model.py` — standard-library-only
  synthetic model, 54 cases. It does not execute postfiatd.
- `evidence/2026-12-27-feerate/logs/` — unedited harness output
  (`harness.log`, `harness.json`). Result: passed 54/54, SHA-256 digest
  `cd7c41cda0fac221ef0706a81e2590d9e65cc0987d009518dd75534a6324eb92`.
- `evidence/2026-12-27-feerate/scripts/verify-upstream-pin.sh` — verifies
  15 cited upstream files by SHA-256 and 26 anchor lines against a
  checkout of the pinned commit. Invoke it via `bash` (a web upload may
  drop the executable bit):
  `bash evidence/2026-12-27-feerate/scripts/verify-upstream-pin.sh <upstream-dir>`
- `evidence/2026-12-27-feerate/MANIFEST.sha256` — digests of the 7 other
  evidence files; `sha256sum -c MANIFEST.sha256` inside that directory.
- `evidence/2026-12-27-feerate/clean-clone-transcript.txt` — clean-copy
  rerun record with byte-identical output.
- `ci-evidence.md` — local verification record and hosted-CI status.
