#!/usr/bin/env bash
# Use a compiler-only client and the two public v0.1.0 image indexes.
set -euo pipefail
client=${1:?supply a phpc binary for this host}
runtime=$(sed -n 's/^runtime=//p' src/docker/v0.1.0.txt)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/bin" "$work/project with spaces" "$work/moved"
cp "$client" "$work/bin/phpc"
ln -s "$(command -v docker)" "$work/bin/docker"
cp examples/demo.php "$work/project with spaces/demo.php"
cd "$work"
# The client must not invoke system PHP, a compiler or other build tools.
PATH="$work/bin" phpc compile --docker "project with spaces/demo.php" -o first
PATH="$work/bin" phpc compile --docker --offline "project with spaces/demo.php" -o second
echo '<?php function incomplete(' > broken.php
if PATH="$work/bin" phpc compile --docker --offline broken.php -o rejected; then
    echo "invalid PHP compiled" >&2
    exit 1
fi
test ! -e rejected
mv first second moved/
rm -r bin "project with spaces"
cd moved
for executable in first second; do
    docker run --rm -i --network none --read-only --tmpfs /tmp:exec,nosuid,nodev \
        --entrypoint sh -e PHPC_TRACE=1 "$runtime" -ec '
        test "$(id -u)" != 0
        if command -v cc || command -v php; then exit 1; fi
        cat >/tmp/demo
        chmod 700 /tmp/demo
        exec /tmp/demo
    ' <"$executable" >result 2>trace || { cat trace >&2; exit 1; }
    grep -Fx 'Direct call: 42' result
    grep -Fx 'Dynamic call: 42' result
    grep -Fx 'Zend handled overflow: add(): Return value must be of type int, float returned' result
    grep -Fx 'phpc_native_0 native' trace
    grep -Fx 'phpc_native_0 fallback' trace
done
