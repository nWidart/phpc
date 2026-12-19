#!/bin/sh
# Use a trusted matching SDK archive. Never download an SDK or edit a real app.
set -eu

archive=${1:?supply an absolute path to the host SDK .tar.gz}
case "$archive" in /*) ;; *) exit 1 ;; esac
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export COMPOSER_HOME="$work/composer-home" COMPOSER_DISABLE_NETWORK=1
export XDG_CACHE_HOME="$work/cache"
unset PHPC_EMBED_RUNTIME PHPC_SERVER_LIB
mkdir "$work/project with spaces" "$work/bin"
cd "$work/project with spaces"
# Fail even if the caller ignores the attempted download's exit status.
cat > "$work/bin/curl" <<'STUB'
#!/bin/sh
touch "$COMPOSER_HOME/download"
exit 1
STUB
chmod +x "$work/bin/curl"
export PATH="$work/bin:$PATH"

printf '%s\n' '{"name":"example/app","repositories":[{"packagist.org":false}]}' > composer.json
composer config repositories.phpc path "$repo/packages/composer"
composer require --dev --no-plugins --no-scripts 'nwidart/phpc:@dev'
if vendor/bin/phpc --version 2>error; then exit 1; fi
grep -F 'vendor/bin/phpc --install-sdk' error
test ! -e "$XDG_CACHE_HOME/phpc"
echo broken > archive
if vendor/bin/phpc --install-sdk archive 2>error; then exit 1; fi
grep -F 'SDK checksum mismatch' error

vendor/bin/phpc --install-sdk "$archive"
vendor/bin/phpc --install-sdk
test ! -e "$COMPOSER_HOME/download"
version=$(vendor/bin/phpc --version)
test "$version" = "phpc 0.2.1"
vendor/bin/phpc --help | grep -F 'compile --docker'
vendor/bin/phpc doctor > report
grep -Fx 'OK  phpc compile' report
cat > 'input script.php' <<'PHP'
<?php echo $argv[1]; exit(37);
PHP
result=0
argument="a b; \$HOME"
vendor/bin/phpc run 'input script.php' "$argument" > output || result=$?
test "$result" = 37
test "$(cat output)" = "$argument"

# A stale or damaged cache must never be repaired by overwriting its contents.
for dest in "$XDG_CACHE_HOME"/phpc/*; do
    mv "$dest" saved
    ln -s "$PWD/saved" "$dest"
    if vendor/bin/phpc --install-sdk "$archive" 2>error; then exit 1; fi
    grep -F 'unexpected SDK symlink' error
    test -L "$dest"
    rm "$dest"
    mkdir "$dest"
    echo keep > "$dest/marker"
    if vendor/bin/phpc --install-sdk "$archive" 2>error; then exit 1; fi
    grep -F 'incomplete SDK' error
    test "$(cat "$dest/marker")" = keep
done
