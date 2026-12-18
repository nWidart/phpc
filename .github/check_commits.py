"""Check the first line of each non-merge commit introduced by a branch."""

import re
import subprocess
import sys

SUBJECT = re.compile(
    r"(?:feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(?:\([^()\s][^()]*\))?!?: \S.*"
)


def check(base, head):
    # Use raw messages because git's %s folds subsequent lines into the subject.
    log = subprocess.check_output(
        ["git", "log", "--no-merges", "-z", "--format=%h%x00%B", f"{base}..{head}", "--"]
    )
    fields = iter(log.decode(errors="replace").split("\0"))
    failed = False
    for sha, message in zip(fields, fields):
        subject = message.partition("\n")[0]
        if not SUBJECT.fullmatch(subject):
            print(f"{sha}: invalid commit subject {subject!r}")
            failed = True
    if failed:
        print("Use 'type(scope): description' or 'type: description'. See CONTRIBUTING.md#commits.")
    return failed


if __name__ == "__main__":
    sys.exit(check(*sys.argv[1:]))
