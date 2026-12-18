#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export GITHUB_REPOSITORY=nWidart/phpc GITHUB_ACTOR=nWidart GITHUB_RUN_ATTEMPT=1
export GITHUB_EVENT_NAME=pull_request PR_AUTHOR=nWidart HEAD_REPO=nWidart/phpc
now=$(date +%s)
export MAC_IDLE_AT=$now
expect() {
  local expected=$1
  shift
  actual=$(env "$@" bash mac-runner.sh)
  [[ $actual == "$expected" ]] || { echo "Expected $expected, got $actual for $*"; exit 1; }
}
expect phpc-mac
expect phpc-mac GITHUB_EVENT_NAME=push
expect phpc-mac GITHUB_EVENT_NAME=workflow_dispatch
for override in MAC_IDLE_AT= MAC_IDLE_AT=busy MAC_IDLE_AT=$((now-100)) MAC_IDLE_AT=$((now+300)) \
  GITHUB_REPOSITORY=someone/phpc GITHUB_ACTOR=someone GITHUB_RUN_ATTEMPT=2 \
  HEAD_REPO=someone/phpc PR_AUTHOR=someone GITHUB_EVENT_NAME=pull_request_target; do
  expect macos-15 "$override"
done
