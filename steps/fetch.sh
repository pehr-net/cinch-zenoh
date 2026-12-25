# The upstreams the port follows and is judged by, each at upstream.json's commit, and the
# judge's crates; runs none of them
# (port.json, step "fetch", in the fetch sandbox).
set -e
python3 -I -c '
import json
for k, u in json.load(open("upstream.json"))["upstreams"].items():
    print(k, u["repo"], u["commit"])' | while read -r name repo commit; do
  dir="$PORT_SRC/$name"
  if [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" != "$commit" ]; then
    rm -rf "$dir"; git init -q "$dir"
    git -C "$dir" fetch -q --depth 1 "$repo" "$commit"
    git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
  fi
  git -C "$dir" log -1 --format="$name %H %cs"
  du -sh "$dir" | cut -f1
done
# The judge's crates. Its lock is committed; without one it is made and printed, to be committed.
judge=conformance/judge
[ -e $judge/Cargo.lock ] || { cargo generate-lockfile --quiet --manifest-path $judge/Cargo.toml; echo "BEGIN LOCK"; cat $judge/Cargo.lock; echo "END LOCK"; }
cargo fetch --locked --quiet --manifest-path $judge/Cargo.toml
