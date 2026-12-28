# Fee voting and load fee in postfiatd

Pinned upstream commit: `0085a1ff885d6a446369cf73a4430f75af22be55`.
All citations are `path:line` into that tree, read directly; no upstream
code was executed. The accompanying harness is a synthetic
standard-library model of the arithmetic and branching described here; it
does not execute postfiatd.

Two mechanisms share the word "fee" and must not be conflated:

1. The **ledger fee schedule** — base fee, account reserve, owner
   reserve — is consensus state, changed only by `ttFEE`
   pseudo-transactions produced by fee voting.
2. The **load fee** is local server state: a scale factor over the base
   fee reflecting how loaded this server, its trusted validators, and its
   cluster are. It never writes ledger state; it only scales the fee a
   server demands/advertises and is gossiped in validations as
   `sfLoadFee`.

## 1. Fee schedule state and voting target

`Fees` (`include/xrpl/protocol/Fees.h:32-53`) holds three `XRPAmount`
values for a ledger: `base` (reference transaction cost, drops),
`reserve` (reserve base), and `increment` (per-owned-item reserve
increment); `accountReserve(ownerCount)` is `reserve + ownerCount *
increment` (`Fees.h:48-52`). Fees are constant within a ledger and change
between ledgers (`Fees.h:27-31`).

Each server's voting target is `FeeSetup` (`src/xrpld/core/Config.h:66-79`):
defaults `reference_fee{10}` drops, `account_reserve{10 * DROPS_PER_XRP}`,
`owner_reserve{2 * DROPS_PER_XRP}`. `setup_FeeVote`
(`src/xrpld/core/detail/Config.cpp:1232-1249`) overrides them from the
`[voting]` config section (`reference_fee`, `account_reserve`,
`owner_reserve`); a deprecated `[fee_default]` value can still override
`reference_fee` afterwards (`Config.cpp:645-650`).

## 2. Advertising a vote: `doValidation`

The `FeeVote` interface is `src/xrpld/app/misc/FeeVote.h:31-65`
(`doValidation`, `doVoting`, `make_FeeVote`). Consensus calls
`doValidation` only when the ledger being validated is a voting ledger —
`(seq + 1) % 256 == 0` (`src/xrpld/app/ledger/Ledger.cpp:975-978`,
`FLAG_LEDGER_INTERVAL = 256`) — at
`src/xrpld/app/consensus/RCLConsensus.cpp:898-904`.

`FeeVoteImpl::doValidation` (`src/xrpld/app/misc/FeeVoteImpl.cpp:120-194`)
writes a field into the validation **only when current != target**, per
component independently:

- With `featureXRPFees`: `sfBaseFeeDrops`, `sfReserveBaseDrops`,
  `sfReserveIncrementDrops` as amounts (`FeeVoteImpl.cpp:143-153`).
- Without it: `sfBaseFee` (uint64), `sfReserveBase` / `sfReserveIncrement`
  (uint32) via `dropsAs<T>()`; a target that does not fit the legacy width
  is silently omitted rather than truncated (`FeeVoteImpl.cpp:157-191`).

So an absent field means "no change wanted" (or, legacy only,
"unrepresentable"), never a vote for zero.

## 3. Counting votes: `VotableValue` and `doVoting`

On a flag ledger (`seq % 256 == 0`, `Ledger.cpp:970-973`), and only if
trusted validations meet quorum, consensus calls `feeVote_->doVoting`
(`RCLConsensus.cpp:364-376`). `doVoting`
(`FeeVoteImpl.cpp:196-335`) asserts the flag-ledger precondition
(`FeeVoteImpl.cpp:201-204`) and builds one `VotableValue` per component
from the last closed ledger's fees and the local target
(`FeeVoteImpl.cpp:206-213`).

`VotableValue` (`FeeVoteImpl.cpp:31-86`) is the core counting rule:

- The constructor seeds one vote for the **local target**
  (`FeeVoteImpl.cpp:40-45`): the counting server always votes for its own
  configured values, even before any validation is read.
- Each trusted validation contributes its advertised value; an absent
  field, a non-native amount, or an illegal amount counts as `noVote()`,
  i.e. a vote for the **current** value (`FeeVoteImpl.cpp:218-242` for
  `featureXRPFees`, `247-276` legacy). Untrusted validations are skipped
  entirely (`FeeVoteImpl.cpp:238`, `272`).
- `getVotes()` (`FeeVoteImpl.cpp:70-86`) considers only values **between
  current and target inclusive**; out-of-interval votes are discarded no
  matter how many there are. Among in-interval values the most-voted
  wins. Iteration is over a `std::map` (ascending) with a strict `>`
  comparison, so **ties resolve to the lowest value**.

Consequences, all exercised in the harness:

- A tie between current and a higher target keeps current; a tie between
  current and a **lower** target moves down to the target. Fee decreases
  are therefore easier to pass than increases at equal vote counts — an
  asymmetry produced by map order plus strict `>`, not by an explicit
  rule.
- A lone server (no trusted validations counted) adopts its own target in
  full, because the seeded vote is the only in-interval vote.
- Intermediate values can win: the outcome is the mode of in-interval
  votes, so a compromise value advertised by many validators beats both
  endpoints.
- Extreme advertised values cannot drag the schedule past the counting
  server's own target, nor below/above the current value in the opposite
  direction: the interval clamp bounds every step to
  `[min(current,target), max(current,target)]` per component.

If any component's chosen value differs from current, one `ttFEE`
pseudo-transaction carrying **all three** chosen values (changed or not)
is added to the initial consensus position (`FeeVoteImpl.cpp:284-333`);
legacy encoding falls back to the current value per component when
`dropsAs<T>(current)` overflows, and adds `sfReferenceFeeUnits`
(`FeeVoteImpl.cpp:310-317`). If nothing changed, no transaction is
injected.

## 4. Applying the schedule change: `Change::applyFee`

`Change::preclaim` (`src/xrpld/app/tx/detail/Change.cpp:107-168`) rejects
`ttFEE` against an open ledger (`temINVALID`) and enforces a strict field
matrix keyed on `featureXRPFees`:

- Enabled: the three `*Drops` fields are required and the four legacy
  fields forbidden — either violation is `temMALFORMED`
  (`Change.cpp:120-136`).
- Disabled: the four legacy fields are required (`temMALFORMED` if
  missing) and any `*Drops` field is `temDISABLED`, a different error
  code for the mirror-image violation (`Change.cpp:140-155`).

`Change::applyFee` (`Change.cpp:385-422`) writes the three values into
the fee settings object (creating it if absent); under `featureXRPFees`
it also removes the legacy fields so stale encodings cannot survive the
transition (`Change.cpp:399-408`).

## 5. Load fee state: `LoadFeeTrack`

`LoadFeeTrack` (`src/xrpld/app/misc/LoadFeeTrack.h:35-157`) tracks three
uint32 scale factors — local, remote, cluster — all initialised to
`lftNormalFee = 256` (`LoadFeeTrack.h:141-147`); the cap is
`lftFeeMax = 256 * 1,000,000`. `getLoadFactor()` is the max of the three
(`LoadFeeTrack.h:94-100`); `getScalingFactors()` returns the pair
`(max(local, remote), max(remote, cluster))` (`LoadFeeTrack.h:102-110`),
which is what fee scaling actually consumes — note cluster load alone
does not raise the first element.

Local adjustment (`src/xrpld/app/misc/detail/LoadFeeTrack.cpp:31-78`),
driven by job-queue overload in `LoadManager`
(`src/xrpld/app/main/LoadManager.cpp:176-193`):

- `raiseLocalFee()`: the first call only increments `raiseCount_` and
  returns false (hysteresis); from the second consecutive call, local is
  first raised to at least the remote fee, then increased by a quarter
  (`local += local / 4`), clamped to the cap. Returns whether the value
  actually changed — at the cap it returns false.
- `lowerLocalFee()`: resets `raiseCount_` to 0 and decreases local by a
  quarter, floored at 256.
- `isLoadedLocal()` is true while `raiseCount_ != 0` even if the fee
  value has not moved yet (`LoadFeeTrack.h:125-130`): one overload signal
  already marks the server loaded for callers that check it.

Remote fee: on each validated ledger, the load fees from trusted, full
validations of that ledger and its parent are pooled; a validation
without `sfLoadFee` contributes the base 256
(`src/xrpld/consensus/Validations.h:1081-1101`). The **upper median**
(sorted index `size / 2`) becomes the remote fee, or 256 when the pool is
empty (`src/xrpld/app/ledger/detail/LedgerMaster.cpp:999-1028`). A server
advertises `sfLoadFee = max(local, cluster)` in its validation only when
that exceeds 256 (`RCLConsensus.cpp:865-871`) — so silence means normal
load, matching the defaulting rule on the receiving side.

Cluster fee: from cluster reports no older than 90 seconds, the element
at index `size / 2` (via `nth_element`) is stored
(`src/xrpld/overlay/detail/PeerImp.cpp:1245-1264`). With no fresh reports
the stored cluster fee is **0**, below normal: `getLoadFactor()` is
unaffected (max with local/remote), but `isLoadedCluster()` reports true
because 0 != 256 (`LoadFeeTrack.h:132-138`), and the second scaling
factor `max(remote, cluster)` simply ignores the zero.

## 6. Scaling a fee: `scaleFeeLoad`

`scaleFeeLoad` (`detail/LoadFeeTrack.cpp:83-110`):

- A zero fee stays zero regardless of load.
- `feeFactor = max(local, remote)`, `uRemFee = max(remote, cluster)`.
- Privileged (`bUnlimited`) callers pay at the remote rate while local
  load is above remote but **strictly below** `4 * uRemFee`; at exactly
  4x the privilege ends (`detail/LoadFeeTrack.cpp:98-99`).
- Result is `fee * feeFactor / 256` via `mulDiv`, which is floor
  division on a 128-bit product and returns no value on overflow of the
  destination type (`include/xrpl/protocol/Units.h:401-444`, quotient at
  `Units.h:438`); overflow is rethrown as `std::overflow_error`
  (`detail/LoadFeeTrack.cpp:105-109`). Small fees therefore truncate:
  e.g. fee 10 at factor 320 scales to 12, not 13.

## 7. Harness

`harness/model.py` (standard library only, synthetic — it does not
execute postfiatd) re-implements `VotableValue`, `doValidation` field
emission, `doVoting` aggregation, the `ttFEE` preclaim/apply field
matrix, `LoadFeeTrack` raise/lower/scaling state, `scaleFeeLoad`
(including the strict 4x boundary and overflow), and the remote/cluster
upper-median rules. 54 cases cover: interval clamping both directions,
tie asymmetry, seeded own-vote, absent/illegal/non-native votes,
untrusted exclusion, legacy width omission and fallback, error-code
asymmetry (`temMALFORMED` vs `temDISABLED`), raise hysteresis and cap,
lower floor, cluster-zero state, floor truncation, and median
defaulting/staleness.

Result (unedited in `logs/harness.log` / `logs/harness.json`):
passed 54/54; SHA-256 digest of the canonical result list:
`cd7c41cda0fac221ef0706a81e2590d9e65cc0987d009518dd75534a6324eb92`.

## 8. Observations

1. **Downward tie bias.** Equal votes for current vs a lower target
   adopt the lower value; equal votes vs a higher target keep current
   (map order + strict `>`, `FeeVoteImpl.cpp:70-86`).
2. **Self-vote seeding.** The counting server's target starts with one
   vote, so with no other counted validations the schedule moves
   straight to its target (`FeeVoteImpl.cpp:40-45`).
3. **Interval clamp is per-server.** No validator majority can move a
   component beyond the counting server's own target in one flag ledger;
   convergence to a far value is necessarily multi-step and depends on
   each server's configured target.
4. **Cluster fee can be 0.** Empty/stale cluster reports store 0, which
   flips `isLoadedCluster()` true while leaving scaling unchanged
   (`PeerImp.cpp:1245-1264`, `LoadFeeTrack.h:132-138`).
5. **Loaded before raised.** `isLoadedLocal()` turns true on the first
   overload signal, one step before the fee value moves
   (`detail/LoadFeeTrack.cpp:36-37`, `LoadFeeTrack.h:125-130`).
6. **Strict privilege boundary.** Unlimited callers lose remote-rate
   pricing at exactly `feeFactor == 4 * uRemFee`, not above it
   (`detail/LoadFeeTrack.cpp:98`).
7. **Asymmetric legacy errors.** Drops fields before `featureXRPFees`
   yield `temDISABLED`; legacy fields after it yield `temMALFORMED`
   (`Change.cpp:120-155`).
8. **Upper medians.** Both remote and cluster fees use index `size / 2`,
   so with an even count the higher of the two middle values wins
   (`LedgerMaster.cpp:1021`, `PeerImp.cpp:1260-1261`).

## 9. Limitations

The harness models values as plain integers; it does not model
`XRPAmount` legality bounds beyond sign/width checks, SHAMap insertion
failure (`FeeVoteImpl.cpp:328-332`, "Ledger already had fee change"),
consensus quorum computation, or the job-queue overload predicate. Line
citations were verified against the pinned tree by
`scripts/verify-upstream-pin.sh` (15 file digests, 26 anchor lines).
