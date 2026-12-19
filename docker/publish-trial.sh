#!/usr/bin/env bash
# Promote the tested archives with the maintainer's local Docker Hub login.
set -euo pipefail
tag=${1:?supply the checked-out release tag}
run=${2:?supply the Release workflow run ID}
repo=nwidart/phpc-trial
sha=$(git rev-parse HEAD)
[[ "$tag" == v[0-9]* && "$(git rev-parse "$tag^{commit}")" == "$sha" ]]
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
gh api "repos/nWidart/phpc/actions/runs/$run" |
    jq -e --arg sha "$sha" --arg tag "$tag" '
        .path == ".github/workflows/release.yml" and .event == "push" and
        .head_sha == $sha and .head_branch == $tag'
gh run download "$run" -R nWidart/phpc --pattern 'trial-*' --dir "$work"
for arch in amd64 arm64; do
    image="$repo:$sha-$arch"
    docker load -i "$work/trial-$arch/trial.tar"
    docker image inspect "$image" | jq -e --arg arch "$arch" --arg tag "$tag" '
        .[0] | .Os == "linux" and .Architecture == $arch and
        .Config.Labels["org.opencontainers.image.version"] == $tag'
done
for arch in amd64 arm64; do
    docker push "$repo:$sha-$arch"
done
docker buildx imagetools create -t "$repo:$tag" "$repo:$sha-amd64" "$repo:$sha-arm64"
