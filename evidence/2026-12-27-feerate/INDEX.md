# Index — fee voting and load fee (2026-12-27)

Pinned upstream commit: `0085a1ff885d6a446369cf73a4430f75af22be55`.

| File | Contents |
| --- | --- |
| `REPORT.md` | Mechanism walk-through: `FeeSetup` target, `doValidation` emission, `VotableValue` interval counting, `ttFEE` apply, `LoadFeeTrack`, remote/cluster medians, `scaleFeeLoad`; observations and limitations. |
| `harness/model.py` | Synthetic standard-library model, 54 cases. Does not execute postfiatd. |
| `logs/harness.log` | Unedited harness stdout: 54 PASS lines, `passed 54/54`, full digest. |
| `logs/harness.json` | Unedited harness JSON summary with per-case actual/expected. |
| `scripts/verify-upstream-pin.sh` | SHA-256 digests of 15 cited upstream files + 26 anchor-line checks. Invoke via `bash`. |
| `clean-clone-transcript.txt` | Clean-copy rerun: byte-identical logs, manifest OK. |
| `MANIFEST.sha256` | Digests of the other 7 files in this directory. |

Harness result: passed 54/54, digest (SHA-256)
`cd7c41cda0fac221ef0706a81e2590d9e65cc0987d009518dd75534a6324eb92`.

Key upstream anchors: `FeeVoteImpl.cpp:31` (`VotableValue`), `:120`
(`doValidation`), `:196` (`doVoting`); `LoadFeeTrack.h:44`;
`detail/LoadFeeTrack.cpp:32` / `:60` / `:84`; `Config.h:66`
(`FeeSetup`); `Change.cpp:107` / `:385`; `LedgerMaster.cpp:1021`
(remote median); `PeerImp.cpp:1264` (cluster fee store).
