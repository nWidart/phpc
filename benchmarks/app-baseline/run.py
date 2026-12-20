#!/usr/bin/env python3
"""Compare matched offline Laravel, Symfony and WordPress requests with stock PHP.

Each framework is staged from trusted local inputs, checked against pinned
responses under stock PHP and built with `phpc build --composer`, with
`phpc standalone --embedded --composer` for Laravel and Symfony and, on macOS,
with `phpc standalone --composer-vm`. The builds are moved and their source renamed
away before each candidate must match stock byte for byte. Timing runs only
after every check passes. Raw samples go to a private JSON file outside the
repository.
"""

import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import closing

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
APPS = ROOT / "compatibility/applications"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Reuse the compatibility runners' installer, process helpers and WordPress staging.
apps = load("application_compatibility", APPS / "run.py")
wordpress = load("wordpress_compatibility", APPS / "wordpress/check.py")

FRAMEWORKS = ("laravel", "symfony", "wordpress")
# Pinned stock responses: status, sorted headers without Date, blank line, body.
JSON_HEADERS = "cache-control: no-cache, private\ncontent-type: application/json\n"
REQUESTS = {
    "laravel": {
        "json": (["GET", "/halls/3"], f'200\n{JSON_HEADERS}\n{{"id":"3","label":"Arts & Crafts","total":91}}\n'),
        "html": (["GET", "/halls/5?poster=1"], (
            "200\ncache-control: no-cache, private\ncontent-type: text/html; charset=utf-8\n\n"
            "<h1>Arts &amp; Crafts #5</h1>\n<p>91 seats</p>\n")),
        "missing": (["GET", "/halls/abc"], (
            f'404\n{JSON_HEADERS}\n{{\n    "message": "The route halls/abc could not be found."\n}}\n')),
    },
    "symfony": {
        "json": (["GET", "/halls/3"], f'200\n{JSON_HEADERS}\n{{"id":"3","label":"Arts \\u0026 Crafts","total":91}}\n'),
        "missing": (["GET", "/halls/abc"], (
            f'404\n{JSON_HEADERS}\n{{"message":"No route found for \\u0022GET http:\\/\\/localhost\\/halls\\/abc\\u0022"}}\n')),
    },
    "wordpress": {
        "html": (["GET", "/"], None),  # Headers depend on the site; body pinned below.
    },
}
WORDPRESS_BODY = "<main><h1>WordPress</h1><p>Hello from SQLite</p>\n</main>\n"
# Configurations this harness deliberately does not measure, with the reason.
UNSUPPORTED = {
    "symfony html": "the pinned dependency tree has no template engine; Twig uses a separate lock",
    "wordpress json": "the fixture theme renders HTML only",
    "wordpress missing": "the fixture theme exits for any non-front page",
    "wordpress warm": "WordPress defines constants and globals while loading, so one process serves one request",
    "wordpress active plugin": "a moved build cannot read plugin headers; see compatibility/applications/wordpress",
    "phpc run": "compiles on every launch, so it is a compiler measurement, not an application baseline",
    "wordpress embedded": "strict source-free packaging rejects 102 WordPress core assets that contain <?",
    "vm --no-source": "source-free VM builds need precompiled Blade templates and an audited resource policy",
    "HTTP serving": "requests are in-memory; no socket, web server or worker pool is involved",
    "OPcache and JIT": "stock and build run php -n with the same extensions; vm uses OPcache only as its compiled module cache, with JIT off",
}
# Packaged VM modules need the macOS extracting launcher.
VM_PLATFORM = "the Composer VM launcher (phpc standalone --composer-vm) is macOS only"
NATIVE = re.compile(rb"^phpc_native_\d+ native$", re.M)
VM_MODULE = re.compile(rb"^phpc_vm vendor/", re.M)
# Strict embedded packaging blocks unreviewed files containing <?. The fixtures
# never run or read these, so the policy compiles the two extensionless
# Symfony scripts as modules and omits the Markdown file. Paths missing from a
# staged tree are left out of its policy.
EMBEDDED_POLICY = {
    "modules": ["vendor/symfony/error-handler/Resources/bin/patch-type-declarations",
                "vendor/symfony/var-dumper/Resources/bin/var-dump-server"],
    "exclude": ["vendor/psr/log/README.md"],
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def percentile(values, fraction):
    """Nearest-rank percentile of a non-empty list."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def summarize(values):
    if not values:
        return None
    return {"count": len(values), "min": min(values), "median": statistics.median(values),
            "p95": percentile(values, 0.95), "max": max(values)}


def inside(path, parent):
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def output(cmd, **kwargs):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60, **kwargs).stdout.strip()


def host():
    load = os.getloadavg()
    return {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "loadavg": list(load)}


def standalone_command(phpc, entry, executable, flags):
    return [str(phpc), "standalone", *flags, str(entry), str(executable)]


class Variant:
    """One way to run an entry script, with its private environment.

    Packaged variants are standalone executables that load compiled modules.
    """

    def __init__(self, name, cmd, env, packaged=False):
        self.name, self.cmd, self.env, self.packaged = name, cmd, env, packaged

    def traced(self):
        """The same command with native dispatch and, for packaged builds, module loading traced."""
        trace = {"PHPC_TRACE": "1", **({"PHPC_VM_TRACE": "1"} if self.packaged else {})}
        return Variant(f"traced {self.name}", self.cmd, dict(self.env, **trace), self.packaged)

    def launch(self, args, cwd, extra=None, timeout=120):
        started = time.perf_counter_ns()
        proc = subprocess.run([*self.cmd, *args], cwd=cwd, env=dict(self.env, **(extra or {})),
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        return time.perf_counter_ns() - started, apps.Output(proc.returncode, proc.stdout, proc.stderr)


class App:
    """A staged framework fixture with stock and moved-build variants."""

    framework = ""
    # Exact `phpc standalone` stderr line per executable name that marks a known, recorded blocker.
    blockers = {}

    def __init__(self, options, work):
        self.options, self.work = options, work
        self.versions = {}
        self.notes = []
        self.unsupported = {}

    # Each subclass stages `self.source` and sets `self.env`.
    def stage(self):
        raise NotImplementedError

    def state(self, directory):
        """Extra environment for one process in a fresh private directory."""
        return {}

    def expected(self, name):
        return REQUESTS[self.framework][name][1].encode()

    def check_stock(self, name, result):
        apps.compare(f"{self.framework} stock {name}", apps.Output(stdout=self.expected(name)), result)

    def standalone_builds(self):
        """Names and `phpc standalone` flags of the packaged executables to build."""
        builds = []
        if self.framework != "wordpress":
            builds.append(("embedded", ["--embedded", "--composer", "--policy", str(self.embedded_policy())]))
        if sys.platform == "darwin":
            builds.append(("vm", ["--composer-vm"]))
            if self.framework == "laravel" and self.options.laravel_http:
                builds.append(("vm-http", ["--composer-vm", "--laravel-http"]))
        return builds

    def embedded_policy(self):
        """Write the embedded resource policy for the staged tree and return its path."""
        policy = {key: [path for path in paths if (self.source / path).is_file()]
                  for key, paths in EMBEDDED_POLICY.items()}
        path = self.work / "embedded-policy.json"
        path.write_text(json.dumps(policy))
        return path

    def build_standalone(self, name, flags):
        """Build one executable from the staged source. Return its path, or None for a known blocker."""
        executable = self.work / name
        # The temporary HOME must not hide an installed rustup toolchain. Embedded
        # builds link the SDK that holds the stock PHP binary.
        env = dict(self.env, RUSTUP_HOME=os.environ.get("RUSTUP_HOME", str(Path.home() / ".rustup")),
                   PHPC_EMBED_RUNTIME=str(self.options.php.parents[1]))
        cmd = standalone_command(self.options.phpc, self.source / "main.php", executable, flags)
        result = apps.execute(cmd, self.work, env, timeout=1800)
        if not result.status:
            return executable
        error = result.stderr.decode(errors="replace")
        blocker = self.blockers.get(name)
        if blocker in error.splitlines():
            reason = blocker.removeprefix("phpc: ")
            self.unsupported[f"{self.framework} {name}"] = f"phpc standalone {flags[0]} fails: {reason}"
            return None
        raise ValueError(f"{cmd} exited {result.status}: {(result.stdout + result.stderr)[-1800:].decode(errors='replace')}")

    def prepare(self):
        self.stage()
        build = self.work / "build"
        apps.build([self.options.phpc, "build", "--composer", self.source / "main.php", build],
                   self.work, self.env)
        executables = [(name, self.build_standalone(name, flags)) for name, flags in self.standalone_builds()]
        # Stock keeps the staged source at a new path; the moved builds must not depend on it.
        self.source = self.source.rename(self.work / "stock")
        moved = self.work / "moved/build"
        moved.parent.mkdir()
        build.rename(moved)
        php = [str(self.options.php), "-n"]
        cmd = [*php, str(moved / "app/main.php")]
        if (moved / "native.so").exists():
            cmd[2:2] = ["-d", f"extension={moved / 'native.so'}"]
        else:
            self.notes.append("phpc build selected no native functions; the build runs wholly in Zend")
        self.variants = [Variant("stock", [*php, str(self.source / "main.php")], self.env),
                         Variant("build", cmd, self.env)]
        # Executables run with an empty PATH. VM launches share one private
        # launcher cache directory, primed by the first check.
        launcher = self.work / "launcher"
        for name, executable in executables:
            if executable is None:
                continue
            if not launcher.exists():
                launcher.mkdir(mode=0o700)
            target = executable.rename(moved.parent / name)
            self.variants.append(Variant(name, [str(target)], dict(self.env, PATH="", TMPDIR=str(launcher)),
                                         packaged=True))

    def run(self, variant, name, count=1, samples=None):
        args = [*REQUESTS[self.framework][name][0]]
        if count > 1:
            args.append(str(count))
        with tempfile.TemporaryDirectory(dir=self.work) as directory:
            extra = self.state(Path(directory))
            if samples:
                extra["APP_BASELINE_SAMPLES"] = str(samples)
            return variant.launch(args, directory, extra)

    def check(self):
        results = {}
        for name in REQUESTS[self.framework]:
            reference = None
            for variant in self.variants:
                _, result = self.run(variant, name)
                if reference is None:
                    self.check_stock(name, result)
                    reference = result
                else:
                    apps.compare(f"{self.framework} {variant.name} {name}", reference, result)
            results[name] = {"stdout_sha256": hashlib.sha256(reference.stdout).hexdigest()}
            for variant in self.variants[1:]:
                # Separate instrumentation probe; never strip diagnostics from parity runs.
                probe = variant.traced()
                _, traced = self.run(probe, name)
                apps.compare(f"{self.framework} {probe.name} {name}", reference, traced._replace(stderr=b""))
                found = {"native_calls": len(NATIVE.findall(traced.stderr))}
                if variant.packaged:
                    found["vm_modules"] = len(VM_MODULE.findall(traced.stderr))
                    require(found["vm_modules"], f"{self.framework} {variant.name} {name} loaded no compiled "
                                                 "vendor modules; PHPC_VM_TRACE printed no phpc_vm vendor/ line")
                results[name][variant.name] = found
                print(f"PASS {self.framework} {name}: {variant.name} matches stock ("
                      + ", ".join(f"{value} {key.replace('_', ' ')}" for key, value in found.items())
                      + " traced)", flush=True)
        return results


class Composer(App):
    """Laravel or Symfony, installed from a trusted vendor tree by the compatibility runner."""

    suite = ""

    def stage(self):
        src = self.work / "input"
        shutil.copytree(APPS / "shared", src)
        if self.framework == "laravel":
            shutil.copytree(APPS / "laravel", src, dirs_exist_ok=True)
        shutil.copyfile(HERE / self.framework / "main.php", src / "main.php")
        self.env = dict(apps.environment(self.work), PATH=f"{self.options.php.parent}:{os.environ['PATH']}")
        # Measure the build users get: the compatibility environment turns the
        # default scalar entry rule off for native dispatch evidence.
        self.env.pop("PHPC_COST_MODEL", None)
        apps.install(self.suite, self.options.vendor.resolve(strict=True), src, self.env)
        installed = json.loads((src / "vendor/composer/installed.json").read_bytes())["packages"]
        self.versions = {p["name"]: p["version"] for p in installed}
        self.source = src

    def state(self, directory):
        if self.framework != "laravel":
            return {}
        views = directory / "views"
        views.mkdir()
        caches = {f"APP_{key}_CACHE": f"{directory}/{key}.php"
                  for key in ("SERVICES", "PACKAGES", "CONFIG", "ROUTES", "EVENTS")}
        return dict(caches, PHPC_STATE_DIR=str(directory), LARAVEL_STORAGE_PATH=str(directory),
                    VIEW_COMPILED_PATH=str(views))


class Laravel(Composer):
    framework = suite = "laravel"
    # The fixture renders this view, so strict embedded packaging needs it precompiled.
    blockers = {"embedded": "resources/views/poster.blade.php: Blade template requires precompilation"}


class Symfony(Composer):
    framework = "symfony"
    suite = "symfony-http"


# The compatibility installer resolves only these direct requirements.
apps.REQUIRE.setdefault("symfony-http", ["symfony/http-kernel", "symfony/routing"])


class WordPress(App):
    framework = "wordpress"
    # WordPress loads core with its own loader, so Composer's class map lists no core classes.
    blockers = {"vm": "phpc: no eligible vendor classes, generate an optimized Composer class map"}

    def stage(self):
        inputs = self.options.wordpress_inputs.resolve(strict=True)
        php = self.options.php
        staged = self.work / "staged"
        staged.mkdir()
        app = wordpress.stage(inputs, staged)
        additional = (APPS / "wordpress/short-tag-assets.txt").read_text().splitlines()
        _, _, blocked = wordpress.inventory(staged / "wordpress", wordpress.ASSETS.union(additional))
        installer = app / "install.php"
        (app / "main.php").rename(installer)
        shutil.copyfile(HERE / "wordpress/main.php", app / "main.php")
        self.env = {"PATH": f"{php.parent}:{os.environ['PATH']}", "HOME": str(self.work),
                    "TMPDIR": str(self.work), "COMPOSER_DISABLE_NETWORK": "1",
                    "SITE_SECRET": secrets.token_hex(32)}
        apps.build([php, "-n", staged / "composer.phar", "--no-plugins", "--no-scripts",
                    "--no-interaction", "update", "--no-dev", "--no-audit"], app, self.env)
        # Install once with stock PHP; every timed process gets a copy of this database.
        self.database = self.work / "site"
        (self.database / "db").mkdir(parents=True)
        result = apps.execute([php, "-n", installer, "install"], self.database, self.env)
        apps.compare("wordpress install", apps.Output(stdout=b"installed\n"), result)
        wordpress.check_database(self.database, False)
        version = (app / "vendor/compat/wordpress/wp-includes/version.php").read_text()
        self.versions = {"wordpress": re.search(r"\$wp_version = '([^']+)'", version)[1],
                         "sqlite-database-integration": "3.2.1"}
        self.blocked = len(blocked)
        self.source = app

    def state(self, directory):
        (directory / "db").mkdir()
        with closing(sqlite3.connect((self.database / "db/site.sqlite").as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(directory / "db/site.sqlite")) as dest:
                src.backup(dest)
        return {}

    def check_stock(self, name, result):
        status, _, body = result.stdout.partition(b"\n")
        headers, _, body = body.partition(b"\n\n")
        require(result.status == 0 and not result.stderr and status == b"200",
                f"wordpress stock {name} failed: {result!r}"[:1400])
        require(b"content-type: text/html; charset=UTF-8" in headers.split(b"\n"),
                f"wordpress stock {name} missing HTML content type: {headers!r}")
        require(body == WORDPRESS_BODY.encode(), f"wordpress stock {name} body differs: {body!r}")


CLASSES = {"laravel": Laravel, "symfony": Symfony, "wordpress": WordPress}


def measure_cold(app, rounds, record):
    for name in REQUESTS[app.framework]:
        for index in range(rounds):
            order = app.variants if index % 2 == 0 else app.variants[::-1]
            for variant in order:
                wall, result = app.run(variant, name)
                key = f"{name}/{variant.name}"
                if result != app.reference[name]:
                    record["errors"].append({"case": key, "phase": "cold", "status": result.status,
                                             "stderr": result.stderr[-400:].decode(errors="replace")})
                    raise ValueError(f"{app.framework} cold {key} changed output")
                record["cold_ns"].setdefault(key, []).append(wall)


def measure_warm(app, processes, requests, warmup, record):
    for name in REQUESTS[app.framework]:
        for index in range(processes):
            order = app.variants if index % 2 == 0 else app.variants[::-1]
            for variant in order:
                key = f"{name}/{variant.name}"
                with tempfile.NamedTemporaryFile(dir=app.work, delete=False) as handle:
                    samples = Path(handle.name)
                wall, result = app.run(variant, name, 1 + warmup + requests, samples)
                values = [int(line) for line in samples.read_text().split()]
                samples.unlink()
                if result != app.reference[name] or len(values) != warmup + requests:
                    record["errors"].append({"case": key, "phase": "warm", "status": result.status,
                                             "stderr": result.stderr[-400:].decode(errors="replace")})
                    raise ValueError(f"{app.framework} warm {key} failed")
                record["warm_ns"].setdefault(key, []).append(values[warmup:])
                record["warm_process_ns"].setdefault(key, []).append(wall)


def benchmark(framework, options, work, report):
    app = CLASSES[framework](options, work)
    record = {"versions": {}, "checks": {}, "notes": app.notes, "host": [host()],
              "cold_ns": {}, "warm_ns": {}, "warm_process_ns": {}, "errors": []}
    report["frameworks"][framework] = record
    app.prepare()
    report["unsupported"].update(app.unsupported)
    record["versions"] = {name: app.versions[name] for name in sorted(app.versions)
                          if name in ("laravel/framework", "symfony/http-kernel", "symfony/routing",
                                      "wordpress", "sqlite-database-integration")}
    record["versions_sha256"] = hashlib.sha256(json.dumps(app.versions, sort_keys=True).encode()).hexdigest()
    if framework == "wordpress":
        record["notes"].append(f"the full core tree is used; {app.blocked} static assets contain <?, "
                               "which strict standalone packaging rejects but phpc build --composer accepts")
    if any(v.name.startswith("vm") for v in app.variants):
        record["notes"].append("vm variants load eligible vendor classes as compiled OPcache modules (file cache, "
                               "JIT off) from the PHP runtime packaged at build time; application files, Composer "
                               "bootstrap and excluded vendor files still compile from source")
        record["notes"].append("vm launches reuse launcher caches primed by the first check; first-launch "
                               "extraction is not timed")
    if any(v.name == "embedded" for v in app.variants):
        record["notes"].append("the embedded variant is one process: the executable links the PHP runtime and "
                               "loads every packaged module from its own payload")
    record["commands"] = {v.name: [str(part) for part in v.cmd] for v in app.variants}
    record["checks"] = app.check()
    app.reference = {}
    for name in REQUESTS[framework]:
        app.reference[name] = app.run(app.variants[0], name)[1]
    if options.check_only:
        return
    record["host"].append(host())
    measure_cold(app, options.cold, record)
    record["host"].append(host())
    if framework != "wordpress" and options.warm_processes:
        measure_warm(app, options.warm_processes, options.requests, options.warmup, record)
        record["host"].append(host())


def print_summary(report):
    for framework, record in report["frameworks"].items():
        for key, values in record.get("cold_ns", {}).items():
            s = summarize(values)
            print(f"{framework} cold {key}: median {s['median'] / 1e6:.2f} ms, "
                  f"p95 {s['p95'] / 1e6:.2f} ms, max {s['max'] / 1e6:.2f} ms (n={s['count']})")
        for key, processes in record.get("warm_ns", {}).items():
            s = summarize([v for values in processes for v in values])
            print(f"{framework} warm {key}: median {s['median'] / 1e3:.1f} us, "
                  f"p95 {s['p95'] / 1e3:.1f} us, max {s['max'] / 1e3:.1f} us (n={s['count']})")


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True,
                        help="new private JSON file for raw samples, outside the repository")
    parser.add_argument("--vendor", type=Path,
                        help="trusted vendor tree from compatibility/applications/laravel-dependencies")
    parser.add_argument("--wordpress-inputs", type=Path,
                        help="directory with the three pinned WordPress inputs")
    parser.add_argument("--frameworks", default=",".join(FRAMEWORKS))
    parser.add_argument("--phpc", type=Path, default=ROOT / "target/release/phpc")
    parser.add_argument("--php", type=Path, help="PHP CLI; default $PHPC_EMBED_RUNTIME/bin/php")
    parser.add_argument("--cold", type=int, default=30, help="fresh processes per variant and request")
    parser.add_argument("--warm-processes", type=int, default=10, help="warm processes per variant and request")
    parser.add_argument("--requests", type=int, default=500, help="timed requests per warm process")
    parser.add_argument("--warmup", type=int, default=100, help="discarded requests after the first")
    parser.add_argument("--check-only", action="store_true", help="verify responses without timing")
    parser.add_argument("--laravel-http", action="store_true",
                        help="also build a Laravel VM executable with the experimental --laravel-http options")
    options = parser.parse_args(argv)
    options.frameworks = [name for name in options.frameworks.split(",") if name]
    if not options.frameworks or set(options.frameworks) - set(FRAMEWORKS):
        parser.error(f"--frameworks takes a comma-separated subset of {','.join(FRAMEWORKS)}")
    if {"laravel", "symfony"} & set(options.frameworks) and not options.vendor:
        parser.error("--vendor is required for laravel and symfony")
    if "wordpress" in options.frameworks and not options.wordpress_inputs:
        parser.error("--wordpress-inputs is required for wordpress")
    if min(options.cold, options.requests) < 1 or min(options.warm_processes, options.warmup) < 0:
        parser.error("--cold and --requests must be positive; --warm-processes and --warmup non-negative")
    if options.output.exists() or inside(options.output, ROOT):
        parser.error("--output must be a new file outside the repository; raw samples stay private")
    if options.php is None:
        runtime = os.environ.get("PHPC_EMBED_RUNTIME")
        if not runtime:
            parser.error("pass --php or set PHPC_EMBED_RUNTIME")
        options.php = Path(runtime) / "bin/php"
    options.php = options.php.resolve(strict=True)
    options.phpc = options.phpc.resolve(strict=True)
    return options


def main(argv=None):
    options = parse(argv)
    commit = output(["git", "-C", str(ROOT), "rev-parse", "HEAD"])
    dirty = bool(output(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"]))
    report = {
        "harness": "benchmarks/app-baseline/run.py",
        "revision": commit + ("-dirty" if dirty else ""),
        "phpc": str(options.phpc),
        "phpc_sha256": hashlib.sha256(options.phpc.read_bytes()).hexdigest(),
        "php": output([str(options.php), "-n", "-v"]).splitlines()[0],
        "php_binary": str(options.php),
        "system": {"platform": platform.platform(), "machine": platform.machine(),
                   "cpus": os.cpu_count(), "python": platform.python_version()},
        "settings": {k: getattr(options, k) for k in ("cold", "warm_processes", "requests", "warmup",
                                                      "check_only", "frameworks", "laravel_http")},
        "unsupported": dict(UNSUPPORTED, **({} if sys.platform == "darwin" else {"vm": VM_PLATFORM})),
        "frameworks": {},
        "failed": [],
    }
    print(report["php"], flush=True)
    for framework in options.frameworks:
        try:
            with tempfile.TemporaryDirectory(prefix=f"phpc-baseline-{framework}-") as root:
                benchmark(framework, options, Path(root).resolve(), report)
        except (ValueError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
            report["failed"].append({"framework": framework, "error": str(error)[:2000]})
            print(f"FAIL {framework}: {error}", file=sys.stderr, flush=True)
    descriptor = os.open(options.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(report, handle, indent=1)
    print_summary(report)
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
