# This library judged by Zenoh's own codec (conformance/judge): the same batches read by both, and
# what this library writes again read by the codec. The counts go to conformance/result.json
# (port.json, step "conformance"). Argument: the optimisation level (2).
set -eo pipefail
export CARGO_TARGET_DIR="$PORT_CACHE/judge"
cargo build --release --locked --offline --quiet --manifest-path conformance/judge/Cargo.toml
CINCH_SHARED_CACHE="$CINCH_STAGE3_CACHE" "$CINCH_PROJECT" --stage "$CINCH_STAGE3" --root . \
  --out "$PORT_CACHE/programs" --opt "${1:-2}" testee.cinch 2>&1 | tail -20
work=$(mktemp -d "$PORT_OUT/judge.XXXX"); trap 'rm -rf "$work"' EXIT
python3 -I conformance/fixed.py "$work/fixed"
"$CARGO_TARGET_DIR/release/zenoh-judge" make "$work/fixed" "$work/batches"
"$PORT_CACHE/programs/testee" < "$work/batches" > "$work/answers"
JUDGE_DATE=$(date +%F) "$CARGO_TARGET_DIR/release/zenoh-judge" check "$work/batches" "$work/answers" "$PORT_OUT/result.json"
