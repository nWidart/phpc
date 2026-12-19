#!/bin/bash
# Experimental private compiler and SDK. No apt install, maintainer scripts
# or changes to the caller's environment or existing installations.
set -euo pipefail
umask 077

fail() { echo "phpc: $*" >&2; exit 1; }
usage="usage: bash install.sh [--from DOWNLOADS] NEW_DIRECTORY"
from=
if [[ ${1:-} == --from ]]; then
    [[ $# == 3 && -d $2 ]] || fail "$usage"
    from=$(realpath -e -- "$2")
    shift 2
fi
[[ $# == 1 && -n $1 && $1 != -* ]] || fail "$usage"
[[ $EUID != 0 ]] || fail "use a regular account"
case $(uname -sm) in
    'Linux aarch64') arch=arm64; loader=/lib/ld-linux-aarch64.so.1 ;;
    'Linux x86_64') arch=amd64; loader=/lib64/ld-linux-x86-64.so.2 ;;
    *) fail "requires Debian 12 on arm64 or amd64" ;;
esac
triplet=$(uname -m)-linux-gnu
if ! grep -qx 'ID=debian' /etc/os-release || ! grep -qx 'VERSION_ID="12"' /etc/os-release; then
    fail "requires Debian 12"
fi

# The v3 SDK and the loader cannot safely use arbitrary PATH entries.
export LC_ALL=C
[[ $1 =~ ^[a-zA-Z0-9_./-]+$ ]] || fail "unsafe install path (use letters, digits, _, ., / and -)"
here=$(dirname "$(realpath -e -- "$0")")
parent=$(realpath -e -- "$(dirname -- "$1")")
dest="$parent/$(basename -- "$1")"
[[ ! -e $dest && ! -L $dest ]] || fail "$1 already exists"
[[ $dest =~ ^[a-zA-Z0-9_./-]+$ ]] || fail "unsafe install path"
stage=$(mktemp -d -- "$parent/.phpc-native.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 1' HUP INT TERM
mkdir "$stage"/{bin,sdk,sysroot,downloads}
while read -r sha url; do
    file="$stage/downloads/${url##*/}"
    if [[ -n $from ]]; then
        cp -- "$from/${url##*/}" "$file"
    else
        curl -q --proto '=https' --fail --silent --show-error --location --retry 2 -o "$file" "$url"
    fi
    [[ $(sha256sum < "$file") == "$sha  -" ]] || fail "checksum mismatch for ${url##*/}"
done < "$here/bookworm-$arch.lock"

tar -xzf "$stage"/downloads/phpc-sdk-*.tar.gz --strip-components=1 -C "$stage/sdk"
for deb in "$stage"/downloads/*.deb; do
    dpkg-deb --extract "$deb" "$stage/sysroot"
done

# Debian's libc linker script uses absolute paths inside the sysroot. Use
# the host loader and runtime libraries with the private startup objects.
mkdir -p "$stage/sysroot/lib/$triplet" "$stage/sysroot$(dirname "$loader")"
ln -sT "$loader" "$stage/sysroot$loader"
for name in libc.so.6 libm.so.6 libgcc_s.so.1; do
    ln -sT "/lib/$triplet/$name" "$stage/sysroot/lib/$triplet/$name"
done
if [[ $arch == amd64 ]]; then
    ln -sT "/lib/$triplet/libmvec.so.1" "$stage/sysroot/lib/$triplet/libmvec.so.1"
fi
bin="$stage/sysroot/usr/bin"
ln -s "$triplet-as" "$bin/as"
ln -s "$triplet-ld" "$bin/ld"
lib="$stage/sysroot/usr/lib/$triplet"
for name in libxml2.so.2 libonig.so.5 libsqlite3.so.0; do
    ln -s "$name" "$lib/${name%.*}"
done
for name in libcrypto.so.3 libssl.so.3 libcurl.so.4; do
    ln -s "/lib/$triplet/$name" "$lib/${name%.*}"
done
ln -sfT "/lib/$triplet/libz.so.1" "$lib/libz.so"

install -m 700 "$here/cc" "$stage/sysroot/cc"
install -m 700 "$here/phpc" "$stage/bin/phpc"
"$stage/bin/phpc" doctor
mv -Tn -- "$stage" "$dest"
[[ ! -d $stage ]] || fail "destination appeared during installation"
trap - EXIT
echo "Installed $dest/bin/phpc"
