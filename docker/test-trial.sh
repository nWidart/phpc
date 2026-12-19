#!/usr/bin/env bash
# The quickstart must work without a checkout, then with a read-only mount.
set -euo pipefail
image=${1:?supply a trial image}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# The demo's one-line add() needs PHPC_COST_MODEL=0 to keep a native entry.
check() {
    docker run --rm --network none -e PHPC_TRACE=1 -e PHPC_COST_MODEL=0 "$@" >"$work/result" 2>"$work/trace" || {
        cat "$work/trace" >&2
        exit 1
    }
    grep -Fx 'Direct call: 42' "$work/result"
    grep -Fx 'phpc_native_0 native' "$work/trace"
    grep -Fx 'phpc_native_0 fallback' "$work/trace"
}
check "$image"
check -v "$PWD/examples:/app:ro" "$image" run demo.php
