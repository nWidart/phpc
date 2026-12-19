#!/bin/sh
# Install a trusted SDK without exposing its private PHP on the user's PATH.
set -eu
umask 077

fail() { echo "phpc: $*" >&2; exit 1; }
usage="usage: sh install-sdk.sh --run RUN_ID | --tag vVERSION | --from DIRECTORY"
[ "$#" = 2 ] || fail "$usage"
case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) target=aarch64-apple-darwin ;;
    Linux-x86_64) target=x86_64-unknown-linux-gnu ;;
    Linux-aarch64) target=aarch64-unknown-linux-gnu ;;
    *) fail "unsupported SDK target. Try the Docker tutorial." ;;
esac

prefix=${PHPC_PREFIX:-"$HOME/.local"}
case "$prefix" in
    *[[:space:]:]*) fail "choose a PHPC_PREFIX without whitespace or colons" ;;
    /*) ;;
    *) fail "PHPC_PREFIX must be an absolute path" ;;
esac
link="$prefix/bin/phpc"
if [ -e "$link" ] || [ -L "$link" ]; then
    fail "$link already exists. Choose another PHPC_PREFIX or move the existing command first."
fi
mkdir -p "$prefix/bin" "$prefix/share/phpc"
work=$(mktemp -d "$prefix/share/phpc/.install.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
dist="$work/download"
mkdir "$dist"
case "$1" in
    --run)
        case "$2" in ''|*[!0-9]*) fail "$usage" ;; esac
        gh run download "$2" -R nWidart/phpc -n "phpc-sdk-$target" -D "$dist" ;;
    --tag)
        case "$2" in *[!A-Za-z0-9._-]*) fail "$usage" ;; v[0-9]*) ;; *) fail "$usage" ;; esac
        gh release download "$2" -R nWidart/phpc -D "$dist" \
            -p "phpc-sdk-$2-$target.tar.gz" -p "phpc-sdk-$2-$target.tar.gz.sha256" ;;
    --from) dist=$(cd "$2" && pwd -P) ;;
    *) fail "$usage" ;;
esac

set -- "$dist"/phpc-sdk-v*-"$target".tar.gz
[ "$#" = 1 ] && [ -f "$1" ] || fail "expected one phpc SDK archive for $target"
archive=$1
file=${archive##*/}
case "$file" in *[!A-Za-z0-9._-]*) fail "invalid SDK filename" ;; esac
if command -v sha256sum >/dev/null; then
    sum=$(sha256sum < "$archive")
else
    sum=$(shasum -a 256 < "$archive")
fi
digest=${sum%% *}
[ "$(cat "$archive.sha256")" = "$digest  $file" ] || fail "SDK checksum mismatch"
name=${file%.tar.gz}
dest="$prefix/share/phpc/$name-$digest"
[ ! -e "$dest" ] && [ ! -L "$dest" ] || fail "SDK already installed at $dest"
tar -xzf "$archive" -C "$work"
[ -x "$work/$name/bin/phpc" ] && [ -f "$work/$name/sdk.json" ] || fail "incomplete SDK"
mv "$work/$name" "$dest"
ln -s "$dest/bin/phpc" "$link"
echo "Installed $link"
echo "Add $prefix/bin to PATH if needed."
