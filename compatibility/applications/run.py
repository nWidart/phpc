#!/usr/bin/env python3
"""Offline application parity. Only use audited local Composer installations."""

import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPOSITORY_TEST = "526144f34e9e38f32578ee8c2e42ac28ff0abaac1fbb1f4fe548c0cfc771f599"
REQUIRE = {
    "symfony": ["symfony/console", "symfony/dependency-injection"],
    "laravel": ["laravel/framework"],
    "twig": ["twig/twig"],
    "packages": ["brick/math", "doctrine/inflector", "guzzlehttp/psr7"],
    "upstream": ["laravel/framework", "phpunit/phpunit"],
}


class Output(NamedTuple):
    status: int = 0
    stdout: bytes = b""
    stderr: bytes = b""


CASES = {
    "control": [
        (["Blue Room"], Output(stdout=b"Blue Room (99 seats)\n")),
        (["closed"], Output(4, stderr=b"unknown hall\n")),
    ],
    "symfony": [
        (["hall:capacity", "10"], Output(stdout=b"Arts & Crafts free: 81\n")),
        (["hall:capacity", "92"], Output(2, stderr=b"Expected 0 to 91 reservations\n")),
    ],
    "laravel": [
        (["hall:capacity", "Blue Room"], Output(stdout=b"Blue Room: 91\n")),
        (["hall:capacity", "  "], Output(2, stdout=b"Hall label cannot be blank\n")),
        (["http", "GET", "/halls/3"], Output(stdout=(
            b'200 application/json\n{"id":"3","label":"Arts & Crafts","total":91}\n'
        ))),
        (["http", "GET", "/halls/5?poster=1"], Output(stdout=(
            b"200 text/html; charset=utf-8\n<h1>Arts &amp; Crafts #5</h1>\n<p>91 seats</p>\n"
        ))),
        (["http", "GET", "/halls/0"], Output(stdout=b'409 application/json\n{"error":"closed"}\n')),
        (["http", "GET", "/halls/abc"], Output(stdout=(
            b'404 application/json\n{\n    "message": "The route halls/abc could not be found."\n}\n'
        ))),
        (["http", "POST", "/halls/3"], Output(stdout=(
            b'405 application/json\n{\n    "message": "The POST method is not supported for route halls/3.'
            b' Supported methods: GET, HEAD."\n}\n'
        ))),
    ],
    "twig": [
        (["hall", "10"], Output(stdout=b"<h1>Arts &amp; Crafts</h1>\n<p>81 seats available</p>\n")),
        (["missing", "0"], Output(3, stderr=b"Twig\\Error\\LoaderError\n")),
        (["hall", "12"], Output(stdout=b"<h1>Arts &amp; Crafts</h1>\n<p>79 seats available</p>\n")),
    ],
    "packages": [
        (["1000000000000000000"], Output(stdout=b"/galleries Arts & Crafts 91000000000000000000\n")),
        (["invalid"], Output(3, stderr=b"Brick\\Math\\Exception\\NumberFormatException\n")),
    ],
    "upstream": [
        ([], Output(stdout=b"33 tests, 0 unsuccessful\n")),
    ],
}


def compare(label, expected, actual):
    if actual != expected:
        raise ValueError(f"{label} expected {expected!r}, got {repr(actual)[:1400]}")


def execute(cmd, cwd, env, timeout=60):
    p = subprocess.run(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=timeout)
    return Output(p.returncode, p.stdout, p.stderr)


def build(cmd, cwd, env):
    result = execute(cmd, cwd, env, timeout=300)
    if result.status:
        raise ValueError(f"{cmd} exited {result.status}: "
                         f"{(result.stdout + result.stderr)[-1800:].decode(errors='replace')}")


def twig_versions(records):
    lock = json.loads((HERE / "twig-dependencies/composer.lock").read_bytes())
    pins = {p["name"]: (p["version"], p["dist"]["reference"]) for p in lock["packages"]}
    found = {p["name"]: (p["version"], p.get("dist", {}).get("reference"))
             for p in records if p["name"] in pins}
    compare("Twig installation", pins, found)
    return {name: version for name, (version, _) in pins.items()}


def install(suite, vendor, src, env):
    # Supply only library distributions from the specified Composer 2 installation.
    # Composer resolves their dependencies locally and mirrors the needed directories.
    composer = shutil.which("composer")
    if not composer:
        raise ValueError("Composer 2 required on PATH")
    records = json.loads((vendor / "composer/installed.json").read_bytes())["packages"]
    pins = twig_versions(records) if suite == "twig" else None
    repo = []
    for package in records:
        name = package["name"]
        if (package.get("type") != "library" or package.get("dist", {}).get("type") != "zip"
                or package.get("install-path") != "../" + name
                or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*/[a-z0-9][a-z0-9_.-]*", name)):
            continue
        if (vendor / name).resolve() != vendor / name:
            raise ValueError(f"linked package {name}")
        record = {k: package[k] for k in ("name", "version", "require", "conflict", "replace",
                  "provide", "autoload", "extra") if k in package}
        record["dist"] = {"type": "path", "url": "../pool/" + name}
        record["transport-options"] = {"symlink": False}
        repo.append(record)

    manifest = {
        "name": "compat/venue",
        "config": {"platform-check": True},
        "require": {name: "*" for name in REQUIRE[suite]},
        "autoload": {"psr-4": {"App\\": "app/"}},
        "repositories": [{"packagist.org": False}, {"type": "package", "package": repo}],
    }
    (src / "composer.json").write_text(json.dumps(manifest))
    pool = src.parent / "pool"
    pool.symlink_to(vendor, target_is_directory=True)
    try:
        build(["php", "-n", composer, "--no-plugins", "--no-scripts",
               "--no-interaction", "update", "--no-audit", "--no-dev", "--no-progress",
               "--classmap-authoritative"], src, env)
    finally:
        pool.unlink()
    del manifest["repositories"]
    (src / "composer.json").write_text(json.dumps(manifest))
    (src / "composer.lock").unlink()
    installed = json.loads((src / "vendor/composer/installed.json").read_bytes())["packages"]
    versions = {p["name"]: p["version"] for p in installed}
    if pins is not None:
        compare("resolved Twig dependency tree", pins, versions)
    digest = hashlib.sha256(json.dumps(versions, sort_keys=True).encode()).hexdigest()
    print(suite, " ".join(f"{n}={versions[n]}" for n in REQUIRE[suite]),
          f"({len(versions)} packages, versions sha256={digest})", flush=True)


def environment(work):
    # No inherited framework, Composer, PHP, credential or trace settings.
    return {
        "PATH": os.environ["PATH"], "HOME": str(work), "TMPDIR": str(work),
        "COMPOSER_DISABLE_NETWORK": "1", "COMPOSER_MIRROR_PATH_REPOS": "1",
        "COMPOSER_HOME": str(work / "composer-home"), "APP_ENV": "testing",
        "APP_KEY": "x" * 32, "CACHE_STORE": "array", "SESSION_DRIVER": "array",
        "LOG_CHANNEL": "stderr", "QUEUE_CONNECTION": "sync", "MAIL_MAILER": "array",
        # Native dispatch evidence comes from one-line helpers such as
        # SeatPlan::capacity, which the default scalar cost rule keeps in Zend.
        "PHPC_COST_MODEL": "0",
    }


def invoke(cmd, work, env):
    with tempfile.TemporaryDirectory(dir=work) as state:
        views = Path(state) / "views"
        views.mkdir()
        caches = {f"APP_{key}_CACHE": f"{state}/{key}.php"
                  for key in ("SERVICES", "PACKAGES", "CONFIG", "ROUTES", "EVENTS")}
        return execute(cmd, work, dict(env, **caches, PHPC_STATE_DIR=state,
                                     LARAVEL_STORAGE_PATH=state, VIEW_COMPILED_PATH=str(views)))


def twig_cache(state):
    files = list(state.rglob("*.php"))
    if len(files) != 1 or not files[0].stat().st_size:
        raise ValueError("expected one compiled Twig template")
    template = files[0]
    info = template.stat()
    return template, info.st_ino, info.st_mtime_ns, hashlib.sha256(template.read_bytes()).hexdigest()


def check_cases(suite, mode, cmd, work, env, reference=None):
    results = []
    with (tempfile.TemporaryDirectory(dir=work) if suite == "twig" else nullcontext()) as state:
        for index, (args, expected) in enumerate(CASES[suite]):
            if suite == "twig":
                # Only this sequence shares generated state across processes.
                result = execute([*cmd, *args], work, dict(env, PHPC_STATE_DIR=state))
            else:
                result = invoke([*cmd, *args], work, env)
            compare(f"{suite} {mode} {args}", expected if reference is None else reference[index], result)
            if suite == "twig":
                if index == 0:
                    cold = twig_cache(Path(state))
                else:
                    compare("reused Twig cache", cold, twig_cache(Path(state)))
            results.append(result)
    print(f"PASS {suite} {mode} ({len(results)})", flush=True)
    return results


def check_trace(suite, mode, cmd, work, env):
    # Separate instrumentation probe. Never strip diagnostics from parity runs.
    args, expected = CASES[suite][0]
    traced = invoke([*cmd, *args], work, dict(env, PHPC_TRACE="1", PHPC_VM_TRACE="1"))
    compare(f"{suite} {mode} trace", expected, traced._replace(stderr=b""))
    if suite != "upstream" and not re.search(rb"^phpc_native_\d+ native$", traced.stderr, re.M):
        raise ValueError(f"{suite} {mode} missing native dispatch")
    vendor = rb"^phpc_vm .*vendor/"
    if suite == "twig":
        vendor += rb"twig/twig/src/Environment\.php$"
    if mode == "vm" and not re.search(vendor, traced.stderr, re.M):
        raise ValueError(f"{suite} missing vendor VM dispatch")


def run_suite(suite, options, work):
    env = environment(work)
    src = work / "input"
    shutil.copytree(HERE / suite, src)
    if suite == "upstream":
        test = (options.laravel_source / "tests/Config/RepositoryTest.php").read_bytes()
        if hashlib.sha256(test).hexdigest() != REPOSITORY_TEST:
            raise ValueError("unreviewed tests/Config/RepositoryTest.php")
        (src / "app").mkdir()
        (src / "app/RepositoryTest.php").write_bytes(test)
    elif suite != "control":
        shutil.copytree(HERE / "shared", src, dirs_exist_ok=True)
    if suite != "control":
        install(suite, getattr(options, suite).resolve(strict=True), src, env)

    entry = src / "main.php"
    phpc = options.phpc.resolve()
    stock = check_cases(suite, "stock", ["php", "-n", entry], work, env)
    check_cases(suite, "run", [phpc, "run", entry], work, env, stock)
    directory = work / "build"
    dest = work / "moved"
    dest.mkdir()
    if suite == "control":
        build([phpc, "build", entry, directory], work, env)
        for file in ("notice.php", "hall.ini"):
            shutil.copyfile(src / file, directory / file)
        build([phpc, "pack", "--files", entry, work / "files", "notice.php",
               "--asset", "hall.ini"], work, env)
        modes = ["files"]
    else:
        build([phpc, "build", "--composer", entry, directory], work, env)
        modes = []
        for mode, flag in [("standalone", "--composer"), ("vm", "--composer-vm")]:
            if getattr(options, mode):
                # The temporary HOME must not hide an installed rustup toolchain.
                rustup = os.environ.get("RUSTUP_HOME", str(Path.home() / ".rustup"))
                build([phpc, "standalone", flag, entry, work / mode], work,
                      dict(env, RUSTUP_HOME=rustup))
                modes.append(mode)

    shutil.rmtree(src)
    directory.rename(dest / "build")
    main = "main.php" if suite == "control" else "app/main.php"
    commands = {"build": ["php", "-n", "-d", f"extension={dest}/build/native.so", dest / "build" / main]}
    for mode in modes:
        moved = (work / mode).rename(dest / mode)
        commands[mode] = [phpc, "exec", moved] if mode == "files" else [moved]
    for mode, cmd in commands.items():
        runtime = env
        if mode in ("standalone", "vm"):
            # Start each moved binary with a private, cold extraction cache.
            scratch = work / (mode + "-tmp")
            scratch.mkdir(mode=0o700)
            runtime = dict(env, PATH="", TMPDIR=str(scratch))
        check_cases(suite, mode, cmd, work, runtime, stock)
        check_trace(suite, mode, cmd, work, runtime)

    if suite == "control":
        asset = dest / "files/files/hall.ini"
        asset.write_text("rows = 0\n")
        broken = invoke([*commands["files"], "Blue Room"], work, env)
        expected = Output(1, stderr=f"phpc: bundle checksum mismatch: {asset}\n".encode())
        compare("tampered asset", expected, broken)
        print("PASS rejected modified asset")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    for suite in REQUIRE:
        parser.add_argument("--" + suite, type=Path, metavar="VENDOR",
                            help="trusted Composer vendor directory with " + ", ".join(REQUIRE[suite]))
    parser.add_argument("--laravel-source", type=Path, help="reviewed Laravel checkout for --upstream")
    parser.add_argument("--standalone", action="store_true", help="also move Composer standalone binaries")
    parser.add_argument("--vm", action="store_true", help="also move Composer VM binaries")
    options = parser.parse_args()
    if bool(options.upstream) != bool(options.laravel_source):
        parser.error("--upstream and --laravel-source are required together")
    if (options.vm or options.standalone) and not any(getattr(options, s) for s in REQUIRE):
        parser.error("select at least one Composer suite for standalone binaries")

    print(subprocess.check_output(["php", "-n", "-v"]).splitlines()[0].decode(), flush=True)
    failed = []
    for suite in CASES:
        if suite != "control" and not getattr(options, suite):
            print(f"SKIP {suite} (not selected)")
            continue
        try:
            with tempfile.TemporaryDirectory(prefix="phpc-app-") as root:
                run_suite(suite, options, Path(root).resolve())
        except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as error:
            failed.append(suite)
            print(f"FAIL {suite}: {error}", file=sys.stderr, flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
