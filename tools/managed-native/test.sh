#!/bin/bash
# Runs only in the isolated build stage of test.Dockerfile.
set -euo pipefail
[[ $PWD == /tmp && $EUID == 10001 && -d /probe && -d first/downloads ]]
for tool in cc gcc ld php docker; do
    if command -v "$tool"; then exit 1; fi
done
[[ ! -e /usr/include/stdio.h && ! -e /var/run/docker.sock ]]
fail_install() {
    if bash /probe/install.sh --from "$1" "$2" >log 2>&1; then
        echo "unexpected install success" >&2
        exit 1
    fi
    grep -F "$3" log
    if compgen -G '.phpc-native.*' >/dev/null; then exit 1; fi
}

downloads=first/downloads
echo preserve >sentinel
ln -s missing dangling
fail_install "$downloads" sentinel 'already exists'
fail_install "$downloads" dangling 'already exists'
[[ $(cat sentinel) == preserve && -L dangling && ! -e missing ]]
# shellcheck disable=SC2016 # Literal dynamic loader tokens are unsafe.
for name in 'bad prefix' '$ORIGIN' 'bad:path' 'bad;path'; do
    fail_install "$downloads" "$name" 'unsafe install path'
    [[ ! -e $name ]]
done

mkdir damaged
cp "$downloads"/* damaged/
for archive in "$downloads"/{gcc-12_*.deb,phpc-sdk-*.tar.gz}; do
    echo damage >"damaged/${archive##*/}"
    fail_install damaged second 'checksum mismatch'
    [[ ! -e second ]]
    cp "$archive" damaged/
done

# Send TERM after checksums pass but before the SDK has been unpacked.
mkdir interrupt
cat >interrupt/tar <<'EOF'
#!/bin/sh
echo interrupted >&2
kill -TERM "$PPID"
EOF
chmod +x interrupt/tar
PATH="/tmp/interrupt:$PATH" fail_install "$downloads" second 'interrupted'
[[ ! -e second ]]

bash /probe/install.sh --from "$downloads" second
fail_install "$downloads" second 'already exists'
du -sh second
second/bin/phpc compile demo.php -o demo
LD_LIBRARY_PATH="$PWD/second/sysroot/usr/lib/$(uname -m)-linux-gnu" PHPC_TRACE=1 ./demo >result 2>trace
grep -Fx 'Direct call: 42' result
grep -Fx 'phpc_native_0 native' trace
grep -Fx 'phpc_native_0 fallback' trace
rm second/sysroot/cc
if second/bin/phpc doctor >log 2>&1; then exit 1; fi
grep -F 'missing private cc' log
# Roll back to the untouched installation after removing the candidate.
rm -r second
first/bin/phpc doctor
