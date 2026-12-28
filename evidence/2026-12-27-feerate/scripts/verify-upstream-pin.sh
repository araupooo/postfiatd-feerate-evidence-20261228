#!/bin/sh
# Verify cited upstream files against the pinned commit
# 0085a1ff885d6a446369cf73a4430f75af22be55 by SHA-256 digest and anchor line.
# Usage: bash verify-upstream-pin.sh <upstream-checkout-dir>
# Invoke via bash/sh explicitly: a web upload may drop the executable bit.
set -eu

UP="${1:-${UPSTREAM_DIR:-}}"
if [ -z "$UP" ] || [ ! -d "$UP" ]; then
    echo "PIN-SKIP: no upstream checkout supplied (arg or UPSTREAM_DIR)"
    exit 0
fi

cd "$UP"
sha256sum -c - <<'EOF'
06c1e16b10088c08995ca86254ca86bdb88011967ee666e87f9fef5a47c18bf5  src/xrpld/app/misc/FeeVote.h
39fb77c498f7e67612544fda4872197fdb0c692260a2304571649064c6970fe8  src/xrpld/app/misc/FeeVoteImpl.cpp
5fb3503250f2b50824b08da514a01a127b883afb71ab2fbc9b110602ca6fb2cf  src/xrpld/app/misc/LoadFeeTrack.h
f651538c0fca77d96169c474e4c1abb8251c1c6ca6d869e4f68f1b67d57206a0  src/xrpld/app/misc/detail/LoadFeeTrack.cpp
e7a18a4739593f507074e0e4de808b471e6f255bd2d0e71551558bb25b1e2498  src/xrpld/core/Config.h
95c64fef64dd41bd505f7e1536cf03c4dfe733238a201d021109e079ca7cd639  src/xrpld/core/detail/Config.cpp
d32c6566e165080e908da0c696245853b581e02f1e817486f278b05e58d4faad  include/xrpl/protocol/Fees.h
0adcc813ae9cf1d915d77e45b5e2c7e8f780b44a2daea91ef3a06f87706a0150  src/xrpld/app/tx/detail/Change.cpp
eff20a953d6b6fafe7ca44a2999a4c90c5ef62eea82e43baed8ba3e959da5ef1  src/xrpld/app/ledger/detail/LedgerMaster.cpp
72716393a820832d7fd6f6084f4ac9534fdc7ccf09c10f5aa8d2f129828a0cee  src/xrpld/app/consensus/RCLConsensus.cpp
72ddd0a5bc77f6b3ec29f88fc55583391853992fa66d39b958bf437038c191f0  src/xrpld/app/main/LoadManager.cpp
e08b8fca2955b9c45c4673b4e873712c8d7ded405e3952ee011adea53c3d19da  src/xrpld/consensus/Validations.h
8de044c6d04ad1a88729a7e5b2ff994e92335ac357c9d80aaf905c2051e73c8b  src/xrpld/overlay/detail/PeerImp.cpp
a6ba92416733c6456e16f830d628dad0e5d7c5db5c20c59c09dfb13481e1a640  include/xrpl/protocol/Units.h
8c56833ab46470050f355c06efec642ed4054209ffcb63084aca9da734f82516  src/xrpld/app/ledger/Ledger.cpp
EOF

anchor() {
    file="$1"; line="$2"; text="$3"
    actual="$(sed -n "${line}p" "$file")"
    case "$actual" in
        *"$text"*) echo "anchor OK $file:$line" ;;
        *) echo "anchor FAIL $file:$line expected substring: $text"; echo "  got: $actual"; exit 1 ;;
    esac
}

anchor src/xrpld/app/misc/FeeVoteImpl.cpp 31 "class VotableValue"
anchor src/xrpld/app/misc/FeeVoteImpl.cpp 70 "VotableValue::getVotes"
anchor src/xrpld/app/misc/FeeVoteImpl.cpp 120 "FeeVoteImpl::doValidation"
anchor src/xrpld/app/misc/FeeVoteImpl.cpp 196 "FeeVoteImpl::doVoting"
anchor src/xrpld/app/misc/FeeVoteImpl.cpp 297 "STTx feeTx(ttFEE"
anchor src/xrpld/app/misc/LoadFeeTrack.h 44 "class LoadFeeTrack final"
anchor src/xrpld/app/misc/LoadFeeTrack.h 141 "lftNormalFee"
anchor src/xrpld/app/misc/detail/LoadFeeTrack.cpp 32 "LoadFeeTrack::raiseLocalFee"
anchor src/xrpld/app/misc/detail/LoadFeeTrack.cpp 60 "LoadFeeTrack::lowerLocalFee"
anchor src/xrpld/app/misc/detail/LoadFeeTrack.cpp 84 "scaleFeeLoad("
anchor src/xrpld/core/Config.h 66 "struct FeeSetup"
anchor src/xrpld/core/Config.h 69 "reference_fee{10}"
anchor src/xrpld/core/detail/Config.cpp 1232 "setup_FeeVote"
anchor include/xrpl/protocol/Fees.h 32 "struct Fees"
anchor src/xrpld/app/tx/detail/Change.cpp 107 "Change::preclaim"
anchor src/xrpld/app/tx/detail/Change.cpp 385 "Change::applyFee"
anchor src/xrpld/app/ledger/detail/LedgerMaster.cpp 1021 "fees[fees.size() / 2]"
anchor src/xrpld/app/ledger/detail/LedgerMaster.cpp 1028 "setRemoteFee"
anchor src/xrpld/app/consensus/RCLConsensus.cpp 373 "feeVote_->doVoting"
anchor src/xrpld/app/consensus/RCLConsensus.cpp 903 "feeVote_->doValidation"
anchor src/xrpld/app/main/LoadManager.cpp 181 "raiseLocalFee"
anchor src/xrpld/app/main/LoadManager.cpp 185 "lowerLocalFee"
anchor src/xrpld/consensus/Validations.h 1091 "v.trusted() && v.full()"
anchor src/xrpld/overlay/detail/PeerImp.cpp 1264 "setClusterFee"
anchor include/xrpl/protocol/Units.h 438 "quotient = product / div.value()"
anchor src/xrpld/app/ledger/Ledger.cpp 975 "Ledger::isVotingLedger"

echo "PIN VERIFICATION PASSED commit 0085a1ff885d6a446369cf73a4430f75af22be55"
