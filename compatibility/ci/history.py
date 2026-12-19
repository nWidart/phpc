"""Find a verified main result, plan scheduled work and track failed nights."""
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile


TITLE = "Investigate the nightly PHP census failure"
WORKFLOW = ".github/workflows/nightly-census.yml"


def api(path, *args):
    return subprocess.check_output(
        ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}", *args], timeout=30)


def latest():
    # The issue tracker uses a sparse checkout and never needs the registry.
    from reviewed import VERSION, evidence

    # Ignore PR artifacts, tag builds, skipped nights and manual runs on topic branches.
    items = json.loads(api("actions/artifacts?name=verified-php-census&per_page=100"))["artifacts"]
    for item in sorted(items, key=lambda a: a["created_at"], reverse=True):
        source = item.get("workflow_run") or {}
        if item["expired"] or source.get("head_branch") != "main":
            continue
        run = json.loads(api(f"actions/runs/{source['id']}"))
        if (run["path"] != WORKFLOW or run["head_branch"] != "main" or
                run["event"] not in ("schedule", "workflow_dispatch") or
                run["conclusion"] != "success" or run["head_sha"] != source["head_sha"] or
                run["head_repository"]["full_name"] != os.environ["GITHUB_REPOSITORY"]):
            continue
        with zipfile.ZipFile(io.BytesIO(api(f"actions/artifacts/{item['id']}/zip"))) as archive:
            cert = json.loads(archive.read("verified.json"))
        if (cert["revision"] != run["head_sha"] or not re.fullmatch("[a-f0-9]{40}", cert["revision"]) or
                cert["version"] != VERSION or cert["total"] != evidence.RELEASES[VERSION][1] or
                any(type(cert[key]) is not int for key in ("matches", "paths", "total")) or
                not 0 <= cert["matches"] <= cert["paths"] <= cert["total"] or not cert["paths"]):
            raise ValueError("invalid census certificate")
        return dict(cert, date=item["created_at"], run=run["id"])
    return None


def plan(event, revision, baseline):
    previous = baseline["revision"] if baseline else ""
    return event != "schedule" or revision != previous, previous


def open_incidents():
    repo = os.environ["GITHUB_REPOSITORY"]
    return subprocess.check_output([
        "gh", "api", "--paginate", f"repos/{repo}/issues?state=open&per_page=100",
        "--jq", f'.[] | select(.user.login == "github-actions[bot]" and .title == "{TITLE}" and (.pull_request | not)) | .number'
    ], text=True).splitlines()


def track(result, previous):
    # Only the main-branch nightly workflow receives issue write permission.
    repo = os.environ["GITHUB_REPOSITORY"]
    base = f"{os.environ['GITHUB_SERVER_URL']}/{repo}"
    sha = os.environ["GITHUB_SHA"]
    run = f"{base}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    issues = open_incidents()
    if result == "success":
        # A rerun of an older main commit cannot resolve a more recent failure.
        if issues and json.loads(api("git/ref/heads/main"))["object"]["sha"] != sha:
            print("Main advanced. Leave incidents open for the next current main run.")
            return
        for number in issues:
            api(f"issues/{int(number)}/comments", "-f", f"body=Verified recovery on {sha} in {run}.")
            api(f"issues/{int(number)}", "-X", "PATCH", "-f", "state=closed")
        return
    changes = (f"[Changes since the last verified main build]({base}/compare/{previous}...{sha})"
               if previous else f"[Inspect this revision]({base}/commit/{sha})")
    body = (f"The [nightly PHP census]({run}) did not certify `{sha}`. {changes}.\n\n"
            "Inspect the failed job and unexpected paths in the census artifact. "
            "Distinguish infrastructure failures from PHP regressions. "
            "A successful full main run closes this issue.")
    if issues:
        api(f"issues/{int(issues[0])}/comments", "-f", "body=" + body)
    else:
        api("issues", "-f", "title=" + TITLE, "-f", "body=" + body)


def main(command):
    if command == "release":
        if open_incidents():
            raise SystemExit("Open nightly PHP census incident. Verify recovery on main before publishing.")
        return
    if command == "track":
        track(os.environ["RESULT"], os.environ["PREVIOUS"])
        return
    try:
        baseline = latest()
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, subprocess.SubprocessError):
        print("::warning::Verified main census unavailable. No prior score will be used.")
        baseline = None
    revision = os.environ["GITHUB_SHA"]
    if command == "scope":
        Path("scope.json").write_text(json.dumps(dict(
            revision=revision, full=os.environ["FULL"] == "true", baseline=baseline)) + "\n")
    elif command == "plan":
        run, previous = plan(os.environ["GITHUB_EVENT_NAME"], revision, baseline)
        # A failed forced run of an already certified SHA still needs a recovery run.
        if not run and open_incidents():
            run = True
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print(f"run={str(run).lower()}\nprevious={previous}", file=output)
        if not run:
            print(f"Already certified {revision}. Reusing the existing main result.")
    else:
        raise ValueError("unknown command")


if __name__ == "__main__":
    main(sys.argv[1])
