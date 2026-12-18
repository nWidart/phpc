#!/usr/bin/env bash
# Tag release job only. Stdout becomes the release's digest file.
set -euo pipefail
[[ "$GITHUB_REF" == refs/tags/v* && "$GITHUB_EVENT_NAME" == push ]]
registry="ghcr.io/$(echo "$GITHUB_REPOSITORY" | tr '[:upper:]' '[:lower:]')"

for image in builder runtime; do
    repo="$registry-$image"
    for arch in amd64 arm64; do
        source="docker-archive:images/web-images-$arch/$image.tar"
        skopeo inspect --config "$source" | jq -e --arg arch "$arch" --arg version "$GITHUB_REF_NAME" '
            .os == "linux" and .architecture == $arch and
            .config.Labels["org.opencontainers.image.version"] == $version' >&2
        skopeo copy --digestfile "$arch.digest" "$source" \
            "docker://$repo:$GITHUB_SHA-$arch" >&2
        echo "$image-linux-$arch=$repo@$(cat "$arch.digest")"
    done

    amd64=$(cat amd64.digest)
    arm64=$(cat arm64.digest)
    tag="$repo:$GITHUB_REF_NAME"
    docker buildx imagetools create -t "$tag" "$repo@$amd64" "$repo@$arm64" >&2
    skopeo inspect --raw "docker://$tag" > index.json
    jq -e --arg amd64 "$amd64" --arg arm64 "$arm64" '
        .manifests | length == 2 and
        any(.[]; .platform.os == "linux" and .platform.architecture == "amd64" and .digest == $amd64) and
        any(.[]; .platform.os == "linux" and .platform.architecture == "arm64" and .digest == $arm64)
    ' index.json >&2
    echo "$image=$repo@sha256:$(sha256sum index.json | cut -d" " -f1)"
done
