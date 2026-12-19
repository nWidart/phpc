#!/bin/sh
# Install a trusted SDK without exposing its private PHP on the user's PATH.
set -eu
umask 077

fail() { echo "phpc: $*" >&2; exit 1; }
usage="usage: sh install-sdk.sh [--switch] --tag vVERSION | --run RUN_ID | --from DIRECTORY | --use vVERSION"
# Release assets pin their own tag. Keep the checkout on a published SDK.
default_tag=v0.2.0
if [ "$#" = 0 ]; then set -- --tag "$default_tag"; fi
switch=no
cached=
if [ "${1-}" = --switch ]; then
    switch=yes
    shift
fi
[ "$#" = 2 ] || fail "$usage"
case "$1" in
    --tag|--use)
        case "$2" in *[!A-Za-z0-9._-]*) fail "$usage" ;; v[0-9]*) ;; *) fail "$usage" ;; esac
        if [ "$1" = --use ]; then switch=yes; fi ;;
    --run) case "$2" in ''|*[!0-9]*) fail "$usage" ;; esac ;;
    --from) ;;
    *) fail "$usage" ;;
esac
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
store="$prefix/share/phpc"
link="$prefix/bin/phpc"
# Keep the user-facing link fixed. Only the private selector is ever replaced.
active="$store/current"
check_link() {
    if [ -e "$link" ] || [ -L "$link" ]; then
        [ "$switch" = yes ] || fail "$link already exists. Use --switch for a managed installation or choose another PHPC_PREFIX."
        [ -L "$link" ] && [ "$(readlink "$link")" = "$active/bin/phpc" ] ||
            fail "$link is not managed by this installer. Choose another PHPC_PREFIX."
    fi
}
check_link
mkdir -p "$prefix/bin" "$store"
work=$(mktemp -d "$store/.install.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
mkdir "$work/package" "$work/package/archive"
dist="$work/package/archive"
case "$1" in
    --run)
        gh run download "$2" -R nWidart/phpc -n "phpc-sdk-$target" -D "$dist" ;;
    --tag)
        command -v curl >/dev/null || fail "install curl or use --from DIRECTORY"
        base="https://github.com/nWidart/phpc/releases/download/$2"
        file="phpc-sdk-$2-$target.tar.gz"
        for asset in "$file" "$file.sha256"; do
            curl -q --proto '=https' --proto-redir '=https' -fsSL "$base/$asset" -o "$dist/$asset" ||
                fail "could not download $asset. Check the release tag or use --from DIRECTORY."
        done ;;
    --from|--use)
        if [ "$1" = --use ]; then
            set -- "$store/phpc-sdk-$2-$target-"*/archive
            [ "$#" = 1 ] && [ -d "$1" ] || fail "expected one installed SDK for that version. Use --switch --from DIRECTORY."
            cached=$1
            source_dir=$cached
        else
            source_dir=$(cd "$2" && pwd -P)
        fi
        set -- "$source_dir"/phpc-sdk-v*-"$target".tar.gz
        [ "$#" = 1 ] && [ -f "$1" ] || fail "expected one phpc SDK archive for $target"
        cp "$1" "$1.sha256" "$dist/" ;;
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
dest="$store/$name-$digest"
[ -z "$cached" ] || [ "$cached" = "$dest/archive" ] || fail "cached SDK identity mismatch"
mkdir "$work/extract"
tar -xzf "$archive" -C "$work/extract"
sdk="$work/extract/$name"
for tool in phpc php php-config; do
    [ -x "$sdk/bin/$tool" ] || fail "incomplete SDK: missing bin/$tool"
done
for input in sdk.json embedded.version libphpc.a; do
    [ -f "$sdk/$input" ] || fail "incomplete SDK: missing $input"
done
version=${name%-"$target"}
reported=$("$sdk/bin/phpc" --version) || fail "cannot run the SDK compiler on this host"
[ "$reported" = "phpc ${version#phpc-sdk-v}" ] || fail "SDK compiler version mismatch"
mv "$sdk" "$work/package/sdk"

# Publish only complete trees and serialize the short activation step.
mkdir "$store/.lock" 2>/dev/null || fail "cannot acquire $store/.lock. Check for another SDK install."
trap 'rmdir "$store/.lock"; rm -rf "$work"' EXIT
check_link
if [ -e "$active" ] || [ -L "$active" ]; then
    old=$(readlink "$active") || fail "unmanaged path at $active"
    package=${old%/sdk}
    [ "${package%/*}" = "$store" ] && [ -d "$package/archive" ] || fail "unmanaged link at $active"
    case "$old" in
        "$store"/phpc-sdk-v*-"$target"-*/sdk) ;;
        *) fail "unmanaged link at $active" ;;
    esac
    [ "$switch" = yes ] || [ "$old" = "$dest/sdk" ] || fail "an active SDK already exists. Use --switch."
fi
if [ -e "$dest" ] || [ -L "$dest" ]; then
    if [ -L "$dest" ] || [ ! -x "$dest/sdk/bin/phpc" ] || [ ! -x "$dest/sdk/bin/php" ] ||
       [ ! -x "$dest/sdk/bin/php-config" ] || ! diff -qr "$work/package" "$dest" >/dev/null; then
        fail "existing SDK differs at $dest. Choose another PHPC_PREFIX."
    fi
else
    mv "$work/package" "$dest"
fi
ln -s "$dest/sdk" "$work/current"
# The selector points at a directory. Never follow it during replacement.
case "$target" in
    *-darwin) mv -fh "$work/current" "$active" ;;
    *) mv -fT "$work/current" "$active" ;;
esac
if [ ! -L "$link" ]; then
    ln -s "$active/bin/phpc" "$link"
fi
echo "Installed ${version#phpc-sdk-} at $link"
echo "Add $prefix/bin to PATH if needed, then run phpc doctor."
