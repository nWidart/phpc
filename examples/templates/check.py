"""Offline, destructive only inside a temporary copy of the HTTP fixture."""
import argparse
import base64
import collections
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PHPC = REPO / "target/release/phpc"
PHP = ["php", "-n"]
VIEWS = {
    "quote": """@extends('frame')
@section('quote')
@foreach (['<Alice>', 'Bob & Co'] as $name)
@include('snippets.line')
@endforeach
@endsection
""",
    "frame": """<section>@yield('quote')</section>
{{ count(glob(resource_path('views/snippets/*.blade.php'))) }} partial
""",
    "snippets/line": """<p>{{ $name }}: {{ $total }} {{ $currency }}</p>
""",
}


def check(directory, fixture):
    app = directory / "app"
    artifacts = directory / "artifacts"
    entry = app / "request.php"
    shutil.copytree(fixture, app, symlinks=True)
    for name, template in VIEWS.items():
        path = app / f"resources/views/{name}.blade.php"
        if path.resolve() != path:
            raise ValueError(f"linked fixture view: {path}")
        path.parent.mkdir(exist_ok=True)
        path.write_text(template)
    # No build-time or stock runtime state is available to the executable.
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    env = dict(os.environ, APP_KEY=key, PHPC_STATE_DIR=str(directory / "control"))
    for name in ("PHPC_TRACE", "PHPC_VM_TRACE", "PHPC_BENCH"):
        env.pop(name, None)

    def invoke(cmd):
        return subprocess.check_output(cmd, env=env, cwd=directory)

    stock = {mode: invoke(PHP + [entry, mode, "3"]) for mode in ("blade", "json")}
    for expected in [b"&lt;Alice&gt;", b"Bob &amp; Co", b"3699 EUR", b"1 partial"]:
        if expected not in stock["blade"]:
            raise ValueError(f"unverified control output {stock['blade']!r}")
    audit = directory / "audit.json"
    audit.write_bytes(invoke([PHPC, "audit", "--policy", HERE / "http.json", entry]))
    env["PHPC_STATE_DIR"] = str(directory / "prepare")
    print(invoke(PHP + [HERE / "prepare.php", app, audit, HERE / "blade.php", artifacts]).decode().strip())
    policy = artifacts / "policy.json"
    plan = json.loads(invoke([PHPC, "audit", "--policy", policy, entry]))["plan"]
    if plan["blocked"] or not all(f"resources/views/{name}.blade.php" in plan["templates"] for name in VIEWS):
        raise ValueError(f"unresolved templates: {plan['blocked']}")
    built = directory / "tool"
    print(invoke([PHPC, "standalone", "--composer-vm", "--no-source", "--policy",
                  policy, entry, built]).decode().strip())
    moved = directory / "new location"
    moved.mkdir()
    tool = built.rename(moved / "request")
    for tree in [app, artifacts, directory / "control", directory / "prepare"]:
        shutil.rmtree(tree)
    cache = directory / "cache"
    cache.mkdir(mode=0o700)
    state = directory / "state"
    for mode in ("blade", "json", "blade"):
        result = subprocess.run([tool, mode, "3"], cwd=moved, capture_output=True, env={
            "APP_KEY": key, "PHPC_STATE_DIR": str(state), "TMPDIR": str(cache),
            "PATH": "", "PHPC_VM_TRACE": "1", "PHPC_TRACE": "1",
        })
        lines = result.stderr.decode().splitlines()
        native = [line for line in lines if not line.startswith("phpc_vm ")]
        if (result.returncode or result.stdout != stock[mode] or
                native != ["phpc_native_1 native", "phpc_native_0 native"] * 3):
            raise ValueError(f"{mode} differed: {result.returncode}, {result.stdout[:300]!r}, {native[:12]}")
        views = collections.Counter(line for line in lines if line.endswith(".blade.php"))
        expected = collections.Counter({
            f"phpc_vm resources/views/{name}.blade.php": 6 if name.startswith("snippets/") else 3
            for name in VIEWS
        }) if mode == "blade" else collections.Counter()
        if views != expected:
            raise ValueError(f"unexpected views: {views}")
        print(mode, dict(views), flush=True)
    if any(cache.rglob("*.php")) or any((state / "storage/framework/views").rglob("*")):
        raise ValueError("found extracted PHP or runtime-compiled views")
    print("Moved executable matched stock with no extracted PHP or runtime view files.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="installed examples/frameworks Laravel project")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work).resolve(), args.fixture.resolve())
