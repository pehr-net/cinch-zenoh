# This library judged by two others: Zenoh's own codec (conformance/judge) and zenoh-pico
# (conformance/pico). All three read the same batches, and both judges read what this library writes
# again. Then each judge is given false answers, which it must refuse (conformance/run.py). The
# counts go to conformance/result.json (port.json, step "conformance"). Argument: the optimisation
# level (2).
set -eo pipefail
export CARGO_TARGET_DIR="$PORT_CACHE/judge"
cargo build --release --locked --offline --quiet --manifest-path conformance/judge/Cargo.toml
pico="$PORT_SRC/zenoh-pico"; built="$PORT_CACHE/pico-$(git -C "$pico" rev-parse HEAD)"
mkdir -p "$built"
python3 -I conformance/pico/configure.py "$pico" "$built"
make --no-print-directory -j "$(nproc)" -f conformance/pico/Makefile PICO="$pico" BUILT="$built"

CINCH_SHARED_CACHE="$CINCH_STAGE3_CACHE" "$CINCH_PROJECT" --stage "$CINCH_STAGE3" --root . \
  --out "$PORT_CACHE/programs" --opt "${1:-2}" testee.cinch 2>&1 | tail -20
work=$(mktemp -d "$PORT_OUT/judge.XXXX"); trap 'rm -rf "$work"' EXIT
codec="$CARGO_TARGET_DIR/release/zenoh-judge"
python3 -I conformance/fixed.py "$work/fixed"
"$codec" make "$work/fixed" "$work/batches"
"$PORT_CACHE/programs/testee" < "$work/batches" > "$work/answers"
JUDGE_DATE=$(date +%F) python3 -I conformance/run.py "$work" "$codec" "$built/pico-judge" "$PORT_OUT/result.json"
