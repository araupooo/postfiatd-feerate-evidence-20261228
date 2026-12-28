#!/usr/bin/env python3
"""Synthetic model of postfiatd fee voting and load-fee tracking.

Standard library only. This harness does NOT execute postfiatd; it
re-implements, in miniature, the arithmetic and branching read from the
pinned upstream sources cited in ../REPORT.md, and checks hand-derived
expectations against that model.
"""
import hashlib
import json
import sys

U32_MAX = 2**32 - 1
U64_MAX = 2**64 - 1
I64_MAX = 2**63 - 1
NORMAL = 256
FEE_MAX = NORMAL * 1_000_000


class VotableValue:
    """FeeVoteImpl.cpp:31-86. Own target vote is seeded in the ctor."""

    def __init__(self, current, target):
        self.current = current
        self.target = target
        self.vote_map = {target: 1}

    def add_vote(self, vote):
        self.vote_map[vote] = self.vote_map.get(vote, 0) + 1

    def no_vote(self):
        self.add_vote(self.current)

    def get_votes(self):
        # std::map iterates ascending; strict '>' keeps the lowest key on ties.
        our_vote, weight = self.current, 0
        lo, hi = min(self.target, self.current), max(self.target, self.current)
        for key in sorted(self.vote_map):
            val = self.vote_map[key]
            if lo <= key <= hi and val > weight:
                our_vote, weight = key, val
        return (our_vote, our_vote != self.current)


def do_validation(current, target, xrp_fees):
    """FeeVoteImpl.cpp:120-194. current/target: (base, reserve, increment)."""
    names = (
        ("sfBaseFeeDrops", "sfReserveBaseDrops", "sfReserveIncrementDrops")
        if xrp_fees
        else ("sfBaseFee", "sfReserveBase", "sfReserveIncrement")
    )
    limits = (None, None, None) if xrp_fees else (U64_MAX, U32_MAX, U32_MAX)
    out = {}
    for name, cur, tgt, limit in zip(names, current, target, limits):
        if cur != tgt and (limit is None or 0 <= tgt <= limit):
            out[name] = tgt
    return out


def do_voting(current, target, validations, xrp_fees=True):
    """FeeVoteImpl.cpp:196-335. validations: list of dicts with keys
    trusted (bool) and votes: tuple of 3 entries, each None (absent),
    'illegal'/'non-native' (rejected), or an int amount."""
    boxes = [VotableValue(c, t) for c, t in zip(current, target)]
    for val in validations:
        if not val["trusted"]:
            continue
        for box, vote in zip(boxes, val["votes"]):
            if isinstance(vote, int) and vote >= 0:
                box.add_vote(vote)
            else:
                box.no_vote()
    chosen = [box.get_votes() for box in boxes]
    if not any(changed for _, changed in chosen):
        return None
    values = [value for value, _ in chosen]
    if xrp_fees:
        fields = ("sfBaseFeeDrops", "sfReserveBaseDrops", "sfReserveIncrementDrops")
        return dict(zip(fields, values))
    # Legacy: dropsAs<T>(current) falls back to current on overflow.
    limits = (U64_MAX, U32_MAX, U32_MAX)
    fields = ("sfBaseFee", "sfReserveBase", "sfReserveIncrement")
    out = {
        f: (v if 0 <= v <= lim else cur)
        for f, v, lim, cur in zip(fields, values, limits, current)
    }
    out["sfReferenceFeeUnits"] = "FEE_UNITS_DEPRECATED"
    return out


def change_preclaim(open_ledger, xrp_fees, fields):
    """Change.cpp:107-168 (ttFEE branch)."""
    if open_ledger:
        return "temINVALID"
    drops = {"sfBaseFeeDrops", "sfReserveBaseDrops", "sfReserveIncrementDrops"}
    legacy = {"sfBaseFee", "sfReferenceFeeUnits", "sfReserveBase", "sfReserveIncrement"}
    if xrp_fees:
        if not drops <= fields or legacy & fields:
            return "temMALFORMED"
    else:
        if not legacy <= fields:
            return "temMALFORMED"
        if drops & fields:
            return "temDISABLED"
    return "tesSUCCESS"


def apply_fee(xrp_fees, tx_fields, existing):
    """Change.cpp:385-422."""
    obj = dict(existing)
    if xrp_fees:
        for f in ("sfBaseFeeDrops", "sfReserveBaseDrops", "sfReserveIncrementDrops"):
            obj[f] = tx_fields[f]
        for f in ("sfBaseFee", "sfReferenceFeeUnits", "sfReserveBase", "sfReserveIncrement"):
            obj.pop(f, None)
    else:
        for f in ("sfBaseFee", "sfReferenceFeeUnits", "sfReserveBase", "sfReserveIncrement"):
            obj[f] = tx_fields[f]
    return obj


class LoadFeeTrack:
    """LoadFeeTrack.h:44-157 and detail/LoadFeeTrack.cpp:31-78."""

    def __init__(self, local=NORMAL, remote=NORMAL, cluster=NORMAL, raise_count=0):
        self.local, self.remote, self.cluster = local, remote, cluster
        self.raise_count = raise_count

    def raise_local_fee(self):
        self.raise_count += 1
        if self.raise_count < 2:
            return False
        orig = self.local
        if self.local < self.remote:
            self.local = self.remote
        self.local += self.local // 4
        if self.local > FEE_MAX:
            self.local = FEE_MAX
        return orig != self.local

    def lower_local_fee(self):
        orig = self.local
        self.raise_count = 0
        self.local -= self.local // 4
        if self.local < NORMAL:
            self.local = NORMAL
        return orig != self.local

    def get_load_factor(self):
        return max(self.cluster, self.local, self.remote)

    def get_scaling_factors(self):
        return (max(self.local, self.remote), max(self.remote, self.cluster))

    def is_loaded_local(self):
        return self.raise_count != 0 or self.local != NORMAL

    def is_loaded_cluster(self):
        return (
            self.raise_count != 0
            or self.local != NORMAL
            or self.cluster != NORMAL
        )


def scale_fee_load(fee, track, unlimited):
    """detail/LoadFeeTrack.cpp:83-110; mulDiv floor division, Units.h:401-444."""
    if fee == 0:
        return 0
    fee_factor, rem_fee = track.get_scaling_factors()
    if unlimited and fee_factor > rem_fee and fee_factor < 4 * rem_fee:
        fee_factor = rem_fee
    result = fee * fee_factor // NORMAL
    if result > I64_MAX:
        raise OverflowError("scaleFeeLoad")
    return result


def remote_fee(validations, base=NORMAL):
    """Validations.h:1081-1101 + LedgerMaster.cpp:999-1028 (upper median)."""
    fees = []
    for trusted, full, load_fee in validations:
        if trusted and full:
            fees.append(load_fee if load_fee is not None else base)
    if not fees:
        return base
    fees.sort()
    return fees[len(fees) // 2]


def cluster_fee(reports):
    """PeerImp.cpp:1245-1264. reports: (age_seconds, load_fee)."""
    fees = [fee for age, fee in reports if age <= 90]
    if not fees:
        return 0
    fees.sort()
    return fees[len(fees) // 2]


def votable(current, target, votes):
    box = VotableValue(current, target)
    for vote in votes:
        if vote is None:
            box.no_vote()
        else:
            box.add_vote(vote)
    return box.get_votes()


def scale_case(fee, local, remote, cluster, unlimited=False):
    try:
        return scale_fee_load(fee, LoadFeeTrack(local, remote, cluster), unlimited)
    except OverflowError:
        return "overflow"


CASES = []


def case(name, actual, expected):
    CASES.append((name, actual, expected))


# --- VotableValue interval vote (FeeVoteImpl.cpp:31-86) ---
case("votable-current-equals-target", votable(10, 10, []), (10, False))
case("votable-own-vote-alone-moves-up", votable(10, 20, []), (20, True))
case("votable-two-novotes-hold-current", votable(10, 20, [None, None]), (10, False))
case("votable-tie-upward-keeps-lower-current", votable(10, 20, [None]), (10, False))
case("votable-tie-downward-keeps-lower-target", votable(20, 10, [None]), (10, True))
case("votable-intermediate-most-voted", votable(10, 40, [25, 25, 40]), (25, True))
case("votable-above-interval-ignored", votable(10, 20, [99, 99, 99, None]), (10, False))
case("votable-below-interval-ignored", votable(20, 10, [1, 1, 1, None, None]), (20, False))
case("votable-boundaries-inclusive", votable(10, 20, [20, 20, 10]), (20, True))
case("votable-downward-intermediate", votable(40, 10, [25, 25, 25, None, None]), (25, True))

# --- doValidation field emission (FeeVoteImpl.cpp:120-194) ---
case("validation-xrpfees-all-equal", do_validation((10, 100, 20), (10, 100, 20), True), {})
case(
    "validation-xrpfees-base-only",
    do_validation((10, 100, 20), (15, 100, 20), True),
    {"sfBaseFeeDrops": 15},
)
case(
    "validation-xrpfees-all-differ",
    do_validation((10, 100, 20), (15, 200, 30), True),
    {"sfBaseFeeDrops": 15, "sfReserveBaseDrops": 200, "sfReserveIncrementDrops": 30},
)
case(
    "validation-legacy-all-differ",
    do_validation((10, 100, 20), (15, 200, 30), False),
    {"sfBaseFee": 15, "sfReserveBase": 200, "sfReserveIncrement": 30},
)
case(
    "validation-legacy-reserve-over-u32-omitted",
    do_validation((10, 100, 20), (15, U32_MAX + 1, 30), False),
    {"sfBaseFee": 15, "sfReserveIncrement": 30},
)
case(
    "validation-legacy-equal-omitted",
    do_validation((10, 100, 20), (10, 200, 20), False),
    {"sfReserveBase": 200},
)

# --- doVoting aggregation (FeeVoteImpl.cpp:196-335) ---
V = lambda trusted, votes: {"trusted": trusted, "votes": votes}
case(
    "voting-trusted-absent-is-novote",
    do_voting((10, 100, 20), (20, 100, 20), [V(True, (None, None, None))]),
    None,
)
case(
    "voting-untrusted-ignored",
    do_voting((10, 100, 20), (20, 100, 20), [V(False, (None, None, None))]),
    {"sfBaseFeeDrops": 20, "sfReserveBaseDrops": 100, "sfReserveIncrementDrops": 20},
)
case(
    "voting-illegal-amount-is-novote",
    do_voting((10, 100, 20), (20, 100, 20), [V(True, ("illegal", None, None))]),
    None,
)
case(
    "voting-non-native-is-novote",
    do_voting((10, 100, 20), (20, 100, 20), [V(True, ("non-native", None, None))]),
    None,
)
case(
    "voting-one-component-emits-all-three",
    do_voting(
        (10, 100, 20),
        (10, 200, 20),
        [V(True, (10, 200, 20)), V(True, (10, 200, 20))],
    ),
    {"sfBaseFeeDrops": 10, "sfReserveBaseDrops": 200, "sfReserveIncrementDrops": 20},
)
case(
    "voting-no-change-no-fee-tx",
    do_voting((10, 100, 20), (10, 100, 20), [V(True, (10, 100, 20))]),
    None,
)
case(
    "voting-legacy-overflow-falls-back-to-current",
    do_voting((10, 100, 20), (20, U32_MAX + 5, 20), [], xrp_fees=False),
    {
        "sfBaseFee": 20,
        "sfReserveBase": 100,
        "sfReserveIncrement": 20,
        "sfReferenceFeeUnits": "FEE_UNITS_DEPRECATED",
    },
)
case(
    "voting-ledger-gates",
    (
        255 % 256 == 0,
        (255 + 1) % 256 == 0,
        256 % 256 == 0,
        (256 + 1) % 256 == 0,
    ),
    (False, True, True, False),
)

# --- Change ttFEE preclaim/apply (Change.cpp:107-168, 385-422) ---
DROPS = {"sfBaseFeeDrops", "sfReserveBaseDrops", "sfReserveIncrementDrops"}
LEGACY = {"sfBaseFee", "sfReferenceFeeUnits", "sfReserveBase", "sfReserveIncrement"}
case("change-open-ledger-invalid", change_preclaim(True, True, DROPS), "temINVALID")
case("change-xrpfees-complete", change_preclaim(False, True, DROPS), "tesSUCCESS")
case(
    "change-xrpfees-missing-field",
    change_preclaim(False, True, DROPS - {"sfReserveBaseDrops"}),
    "temMALFORMED",
)
case(
    "change-xrpfees-legacy-field-forbidden",
    change_preclaim(False, True, DROPS | {"sfBaseFee"}),
    "temMALFORMED",
)
case("change-legacy-complete", change_preclaim(False, False, LEGACY), "tesSUCCESS")
case(
    "change-legacy-missing-field",
    change_preclaim(False, False, LEGACY - {"sfReferenceFeeUnits"}),
    "temMALFORMED",
)
case(
    "change-legacy-drops-field-disabled",
    change_preclaim(False, False, LEGACY | {"sfBaseFeeDrops"}),
    "temDISABLED",
)
case(
    "change-apply-xrpfees-removes-legacy",
    apply_fee(
        True,
        {"sfBaseFeeDrops": 15, "sfReserveBaseDrops": 200, "sfReserveIncrementDrops": 30},
        {"sfBaseFee": 10, "sfReferenceFeeUnits": 16, "sfReserveBase": 100},
    ),
    {"sfBaseFeeDrops": 15, "sfReserveBaseDrops": 200, "sfReserveIncrementDrops": 30},
)

# --- LoadFeeTrack state (LoadFeeTrack.h:44-157, detail:31-78) ---
_t = LoadFeeTrack()
case(
    "loadtrack-initial-state",
    (_t.get_load_factor(), _t.get_scaling_factors(), _t.is_loaded_local()),
    (256, (256, 256), False),
)
_t = LoadFeeTrack()
_r = _t.raise_local_fee()
case(
    "loadtrack-first-raise-deferred-but-loaded",
    (_r, _t.local, _t.raise_count, _t.is_loaded_local()),
    (False, 256, 1, True),
)
_t = LoadFeeTrack(raise_count=1)
case("loadtrack-second-raise-quarter", (_t.raise_local_fee(), _t.local), (True, 320))
_t = LoadFeeTrack(remote=1024, raise_count=1)
case(
    "loadtrack-raise-aligns-to-remote-first",
    (_t.raise_local_fee(), _t.local),
    (True, 1280),
)
_t = LoadFeeTrack(local=250_000_000, remote=250_000_000, raise_count=1)
case("loadtrack-raise-capped", (_t.raise_local_fee(), _t.local), (True, FEE_MAX))
_t = LoadFeeTrack(local=FEE_MAX, remote=FEE_MAX, raise_count=1)
case("loadtrack-raise-at-cap-no-change", (_t.raise_local_fee(), _t.local), (False, FEE_MAX))
_t = LoadFeeTrack(local=320, raise_count=3)
case(
    "loadtrack-lower-clamps-to-normal",
    (_t.lower_local_fee(), _t.local, _t.raise_count),
    (True, 256, 0),
)
_t = LoadFeeTrack()
case("loadtrack-lower-at-normal-no-change", (_t.lower_local_fee(), _t.local), (False, 256))
_t = LoadFeeTrack(local=1024)
case("loadtrack-lower-quarter", (_t.lower_local_fee(), _t.local), (True, 768))
case(
    "loadtrack-load-factor-is-max-of-three",
    LoadFeeTrack(local=512, remote=768, cluster=2048).get_load_factor(),
    2048,
)
case(
    "loadtrack-scaling-factor-pairs",
    LoadFeeTrack(local=1000, remote=500, cluster=2000).get_scaling_factors(),
    (1000, 2000),
)
_t = LoadFeeTrack(cluster=0)
case(
    "loadtrack-cluster-zero-counts-as-loaded",
    (_t.is_loaded_cluster(), _t.get_load_factor(), _t.get_scaling_factors()),
    (True, 256, (256, 256)),
)

# --- scaleFeeLoad and fee medians ---
case("scale-zero-fee", scale_case(0, 4096, 4096, 4096), 0)
case("scale-normal-identity", scale_case(10000, 256, 256, 256), 10000)
case("scale-double-at-512", scale_case(10000, 512, 256, 256), 20000)
case("scale-floor-truncation", scale_case(10, 320, 256, 256), 12)
case("scale-unlimited-privilege", scale_case(10000, 768, 256, 256, unlimited=True), 10000)
case(
    "scale-unlimited-boundary-4x-not-privileged",
    scale_case(10000, 1024, 256, 256, unlimited=True),
    40000,
)
case(
    "scale-unlimited-remote-dominant",
    scale_case(10000, 256, 512, 1024, unlimited=True),
    20000,
)
case("scale-overflow", scale_case(I64_MAX, 512, 512, 512), "overflow")
case(
    "remote-fee-upper-median-and-defaults",
    remote_fee(
        [
            (True, True, 512),
            (True, True, None),
            (True, True, 1024),
            (True, True, 2048),
            (False, True, 999999),
            (True, False, 999999),
        ]
    ),
    1024,
)
case(
    "cluster-fee-median-stale-and-empty",
    (cluster_fee([(10, 512), (90, 1024), (91, 999999), (0, 256)]), cluster_fee([(91, 512)])),
    (512, 0),
)


def main():
    results = []
    passed = 0
    for name, actual, expected in CASES:
        ok = actual == expected
        passed += ok
        results.append(
            {"name": name, "actual": repr(actual), "expected": repr(expected), "ok": ok}
        )
        print(f"{'PASS' if ok else 'FAIL'} {name} actual={actual!r} expected={expected!r}")
    canonical = json.dumps(results, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(canonical).hexdigest()
    summary = {
        "model": "synthetic; does not execute postfiatd",
        "passed": passed,
        "total": len(CASES),
        "digest_sha256": digest,
        "results": results,
    }
    print(f"passed {passed}/{len(CASES)}")
    print(f"digest_sha256 {digest}")
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2, sort_keys=True)
            fh.write("\n")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
