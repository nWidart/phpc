"""Measure four PHP runtimes on locked Composer applications on Apple Silicon."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import tempfile
import time

from measure import packages, parse_build
from parser_app import APPS, HERE, run, summarize
from zend_dispatch import configuration, verify_vm

ROOT = HERE.parents[1]
TEMPLATES = ROOT / "examples/templates"
VARIANTS = ("stock", "clang", "call", "hybrid")
PAIRS = (("call", "hybrid"), ("clang", "hybrid"), ("stock", "hybrid"))
ENTRIES = {"laravel": "request.php", "artisan": "artisan", "symfony": "main.php",
           "monolog": "main.php", "psr7": "main.php"}
PASSES = {"json": 200, "blade": 200, "symfony": 1000, "monolog": 4000, "psr7": 2000}
CASES = {**{k: 0 for k in (*PASSES, "artisan")}, **{"warm_" + k: v for k, v in PASSES.items()}}
EXPECTED = {
    "json": b'{"currency":"EUR","total":3699}\n',
    "blade": b"<p>Total: 3699 cents (EUR)</p>\n",
    "symfony": b"Subtotal: 3600\n",
    "monolog": b"INFO orders.csv imported=40 rejected=0\nWARNING returns.csv imported=11 rejected=3\n",
    "psr7": b"206 bytes 7-11/12\n42,3\n",
}
VM = {"laravel": "vendor/laravel/framework/src/Illuminate/Foundation/Http/Kernel.php",
      "artisan": "vendor/laravel/framework/src/Illuminate/Foundation/Console/Kernel.php",
      "symfony": "vendor/symfony/console/Application.php",
      "monolog": "vendor/monolog/monolog/src/Monolog/Logger.php",
      "psr7": "vendor/guzzlehttp/psr7/src/Message.php"}
NATIVE = {"laravel": [1, 0], "artisan": [], "symfony": [0], "monolog": [0, 0], "psr7": [0]}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def key():
    return "base64:" + base64.b64encode(os.urandom(32)).decode()


def fixtures(frameworks, dest):
    locks = {}
    for app in ("laravel", "symfony", "monolog", "psr7"):
        project = dest / app
        if app in ("laravel", "symfony"):
            shutil.copytree(frameworks / app, project, symlinks=True)
            if app == "symfony":
                (project / "console.php").unlink()
            lock = ROOT / "examples/frameworks" / app / "composer.lock"
        else:
            project.mkdir()
            for name in ("composer.json", "composer.lock"):
                shutil.copyfile(APPS / name, project / name)
            shutil.copytree(APPS / "vendor", project / "vendor", symlinks=True)
            lock = APPS / "composer.lock"
        if ((project / "composer.lock").read_bytes() != lock.read_bytes()
                or packages(lock) != packages(project / "vendor/composer/installed.json")):
            raise ValueError(f"{app}: install the pinned production dependencies")
        locks[app] = digest(lock.read_bytes())
        if app != "laravel":
            with (project / "main.php").open("xb") as out:
                out.write((HERE / "dispatch" / (app + ".php")).read_bytes())
    # Validate every warm response, including intermediate bodies not printed by request.php.
    request = dest / "laravel/request.php"
    if request.is_symlink() or request.read_bytes() != (ROOT / "examples/frameworks/laravel/request.php").read_bytes():
        raise ValueError("use an unmodified request fixture")
    text = request.read_text()
    guard = "if (!$response->isOk())"
    if text.count(guard) != 1:
        raise ValueError("unexpected Laravel request fixture")
    request.write_text(text.replace(guard, """$expected = $format === 'json'
        ? '{"currency":"EUR","total":3699}' : '<p>Total: 3699 cents (EUR)</p>';
    if (!$response->isOk() || rtrim($response->getContent()) !== $expected)"""))
    return locks


def build(root, compiler, frameworks, sdks):
    report = {"compilers": configuration(sdks), "builds": {}}
    env = {"PATH": os.environ["PATH"]}
    php = Path(shutil.which("php")).resolve()
    modules = run([sdks["call"] / "bin/php", "-n", "-m"]).stdout
    for sdk in sdks.values():
        if run([sdk / "bin/php", "-n", "-m"]).stdout != modules:
            raise ValueError("mismatched PHP module sets")
    stock = root / "stock"
    report["locks"] = fixtures(frameworks, stock)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        app = work / "laravel"
        shutil.copytree(stock, work, dirs_exist_ok=True, symlinks=True)
        audit = work / "audit.json"
        audit.write_bytes(run([compiler, "audit", "--policy", TEMPLATES / "http.json",
                               app / "request.php"], env=env).stdout)
        generated = work / "generated"
        run([php, "-n", TEMPLATES / "prepare.php", app, audit, TEMPLATES / "blade.php", generated],
            env=dict(env, APP_KEY=key(), PHPC_STATE_DIR=str(work / "prepare")))
        for name, file in ENTRIES.items():
            src = app if name == "artisan" else work / name
            policy = []
            if src == app:
                policy = ["--policy", generated / "policy.json"]
            elif name != "symfony":
                policy = ["--policy", HERE / "policy.json"]
            results = {}
            report["builds"][name] = results
            selected = None
            for variant, sdk in sdks.items():
                output = work / "program"
                plan = run([compiler, "standalone", "--embedded", "--composer", *policy,
                            src / file, output], env=dict(env, PHPC_EMBED_RUNTIME=str(sdk)))
                kernels = parse_build(plan.stdout)
                if selected is None:
                    selected = kernels
                if plan.stderr or kernels != selected or not set(NATIVE[name]).issubset(kernels):
                    raise ValueError(f"{name}: unexpected build {plan.stdout!r} {plan.stderr!r}")
                moved = root / variant / name
                moved.parent.mkdir(exist_ok=True)
                output.rename(moved)
                run(["codesign", "--verify", moved])
                deps = run(["otool", "-L", moved]).stdout.decode().splitlines()[1:]
                if not deps or any(not dep.strip().startswith(("/usr/lib/", "/System/Library/"))
                                   for dep in deps):
                    raise ValueError(f"{name}: unexpected linked libraries {deps}")
                results[variant] = {**verify_vm(sdk / "bin/php", moved, variant == "hybrid"),
                                    "bytes": moved.stat().st_size, "sha256": digest(moved.read_bytes()),
                                    "kernels": [k[2] for k in kernels.values()]}
    return report


def order(index):
    # Each runtime occupies each position and follows every other runtime
    # once over four rounds, separately for every case.
    return [VARIANTS[(index + offset) % 4] for offset in (0, 1, -1, 2)]


def validate(stderr, app, case, passes, trace):
    lines = stderr.splitlines(keepends=True)
    elapsed = None
    if passes:
        if not lines or not re.fullmatch(rb"[1-9][0-9]*\n", lines[-1]):
            raise ValueError(f"{case}: invalid warm timing {stderr[-200:]!r}")
        elapsed = int(lines.pop()) / passes
    if trace:
        modules = [line for line in lines if line.startswith(b"phpc_vm ")]
        lines = [line for line in lines if not line.startswith(b"phpc_vm ")]
        calls = (passes + (1 if app == "laravel" else 5)) if passes else 1
        expected = [f"phpc_native_{i} native\n".encode() for i in NATIVE[app]] * calls
        if lines != expected:
            raise ValueError(f"{case}: unexpected native trace {len(lines)} lines {lines[:4]!r}")
        if f"phpc_vm {VM[app]}\n".encode() not in modules:
            raise ValueError(f"{case}: missing VM proof for {app}")
        views = modules.count(b"phpc_vm resources/views/quote.blade.php\n")
        if views != (calls if case.endswith("blade") else 0):
            raise ValueError(f"{case}: unexpected Blade trace count {views}")
    elif lines:
        raise ValueError(f"{case}: unexpected diagnostics {stderr[:300]!r}")
    return elapsed


def measure(root, rounds):
    php = Path(shutil.which("php")).resolve()
    app_key = key()
    outputs = EXPECTED.copy()
    state = root / "state"
    state.mkdir(mode=0o700)
    for variant in VARIANTS:
        for case in CASES:
            (state / f"{variant}-{case}").mkdir(mode=0o700)

    def sample(variant, case, preflight=False):
        name = case.removeprefix("warm_")
        passes = CASES[case]
        app = "laravel" if name in ("json", "blade") else name
        private = state / f"{variant}-{case}"
        env = dict(PATH="", LINES="24", COLUMNS="80", APP_KEY=app_key,
                   PHPC_STATE_DIR=str(private), TMPDIR=str(private))
        trace = variant != "stock" and preflight
        if trace:
            env.update(PHPC_TRACE="1", PHPC_VM_TRACE="1")
        if variant == "stock":
            project = "laravel" if app == "artisan" else app
            cmd = [php, "-n", root / "stock" / project / ENTRIES[app]]
        else:
            cmd = [root / variant / app]
        if app == "laravel":
            cmd.append(name)
            if passes:
                env["PHPC_BENCH"] = "1"
                cmd.append(str(passes + 1))
        elif app == "artisan":
            cmd += ["list", "--no-ansi"]
        elif passes:
            cmd.append(str(passes))
        start = time.perf_counter_ns()
        result = run(cmd, env=env, cwd=private)
        wall = time.perf_counter_ns() - start
        if name == "artisan" and preflight and variant == "stock":
            if b"Laravel Framework 13.46.0" not in result.stdout or b"Available commands:" not in result.stdout:
                raise ValueError("unexpected stock Artisan list")
            outputs[name] = result.stdout
        if result.stdout != outputs.get(name):
            raise ValueError(f"{variant} {case}: unexpected output {result.stdout[:150]!r}")
        elapsed = validate(result.stderr, app, case, passes, trace)
        return elapsed if passes else wall

    for case in CASES:
        for variant in VARIANTS:
            sample(variant, case, True)
    loads, samples = [], {case: [] for case in CASES}
    names = list(CASES)
    for i in range(rounds):
        loads.append(os.getloadavg())
        for j in range(len(names)):
            case = names[(i + j) % len(names)]
            variants = order(i + names.index(case) + i // 4)
            samples[case].append({v: sample(v, case) for v in variants})
    loads.append(os.getloadavg())
    for variant in VARIANTS[1:]:
        for case in ("blade", "warm_blade"):
            if any((state / f"{variant}-{case}/storage/framework/views").rglob("*")):
                raise ValueError(f"{variant}: unexpected runtime Blade compilation")
    return {"outputs_sha256": {k: digest(v) for k, v in outputs.items()},
            "load": loads, "samples_ns": samples, "summary": summarize(samples, VARIANTS, PAIRS)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frameworks", type=Path, help="fresh examples/frameworks/setup.sh output")
    for variant in VARIANTS[1:]:
        parser.add_argument("--" + variant, type=Path, required=True, help="private SDK install directory")
    parser.add_argument("--compiler", type=Path, default=ROOT / "target/release/phpc")
    parser.add_argument("--rounds", type=int, default=24)
    args = parser.parse_args()
    if args.rounds < 4 or args.rounds % 4:
        parser.error("use a positive multiple of four rounds")
    sdks = {name: getattr(args, name).resolve() for name in VARIANTS[1:]}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        report = build(root, args.compiler.resolve(), args.frameworks.resolve(), sdks)
        report.update(system=platform.platform(), cpus=os.cpu_count(), rounds=args.rounds,
                      compiler_sha256=digest(args.compiler.read_bytes()), passes=PASSES,
                      php=run(["php", "-n", "-v"]).stdout.decode().splitlines()[0],
                      started=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        report.update(measure(root, args.rounds))
        report["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
