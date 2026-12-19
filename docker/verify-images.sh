#!/usr/bin/env bash
# Run on a clean release runner with an empty Docker config.
set -euo pipefail

for role in builder runtime; do
    pin=$(sed -n "s/^$role=//p" dist/phpc-web-images.txt)
    docker pull "$pin" || {
        echo "Check public visibility of $role on GHCR, then rerun the failed release job." >&2
        exit 1
    }
done

repo=docker.io/nwidart/phpc-trial
docker buildx imagetools inspect --raw "$repo:$GITHUB_REF_NAME" > trial.json || {
    echo "Publish the tested trial archives with docker/publish-trial.sh, then rerun the failed release job." >&2
    exit 1
}
jq -e '.manifests | length == 2' trial.json
for arch in amd64 arm64; do
    manifest=$(jq -er --arg arch "$arch" '.manifests[] |
        select(.platform.os == "linux" and .platform.architecture == $arch) | .digest' trial.json)
    # The config binds the uncompressed layer hashes even if the registry
    # stores compressed blobs. Compare it to the native job's Docker archive.
    archive="images/trial-$arch/trial.tar"
    config=$(tar -xOf "$archive" manifest.json | jq -er 'select(length == 1) | .[0].Config')
    expected="sha256:$(tar -xOf "$archive" "$config" | sha256sum | cut -d' ' -f1)"
    docker buildx imagetools inspect --raw "$repo@$manifest" |
        jq -e --arg expected "$expected" '.config.digest == $expected'
done
pin="$repo@sha256:$(sha256sum trial.json | cut -d' ' -f1)"
docker pull "$pin"
bash docker/test-trial.sh "$pin"
echo "trial=$pin" > dist/phpc-trial-image.txt
