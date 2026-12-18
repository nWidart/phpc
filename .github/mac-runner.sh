#!/usr/bin/env bash
# The Mac publishes the Unix time only while its runner is idle.
# Retry on GitHub if the Mac went to sleep after we picked it.
set -eu
runner=macos-15
if [[ $GITHUB_REPOSITORY == nWidart/phpc && $GITHUB_ACTOR == nWidart &&
      $GITHUB_RUN_ATTEMPT == 1 && ${MAC_IDLE_AT:-} =~ ^[1-9][0-9]{9}$ ]]; then
  age=$(( $(date +%s) - MAC_IDLE_AT ))
  if (( age >= 0 && age < 90 )); then
    case "$GITHUB_EVENT_NAME" in
      push|workflow_dispatch) runner=phpc-mac ;;
      pull_request)
        if [[ $HEAD_REPO == "$GITHUB_REPOSITORY" && $PR_AUTHOR == nWidart ]]; then
          runner=phpc-mac
        fi ;;
    esac
  fi
fi
echo "$runner"
