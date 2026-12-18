"""Compare a full Laravel HTTP build with the same unmodified framework fixture."""
import argparse
import base64
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

PROBES = ("actions", "closures", "request", "history", "cors", "routes", "failures", "pipeline",
          "middleware", "termination", "injected", "factories", "gather", "guards", "wire",
          "cookies", "session", "signature", "flash", "di")


def run(command, key, trace=False, *, vm=False):
    with tempfile.TemporaryDirectory() as state:
        env = dict(PATH="", TMPDIR=state, APP_KEY=key, PHPC_STATE_DIR=state,
                   APP_ENV="probe", APP_DEBUG="false")
        if trace:
            env["PHPC_SESSION_TRACE"] = "1"
            env["PHPC_TRACE"] = "1"
        if vm:
            env["PHPC_VM_TRACE"] = "1"
        return subprocess.run(command, cwd=state, env=env, input=b"", capture_output=True, timeout=60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("build", type=Path)
    parser.add_argument("--framework-exclusions", action="store_true",
                        help="expect the optimized framework to own the exclusion shortcut")
    parser.add_argument("--standalone", type=Path)
    args = parser.parse_args()
    stock, build = args.stock.resolve(), args.build.resolve()
    staged = build / "app"
    php = [shutil.which("php"), "-n"]
    compiled = [*php, "-d", f"extension={build}/native.so"]
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    tree = Path("vendor/laravel/framework/src/Illuminate")
    route = tree / "Routing/Route.php"
    unchanged = (stock / route).read_bytes() == (staged / route).read_bytes()
    if unchanged != args.framework_exclusions:
        raise SystemExit("unexpected controller exclusion rewrite")
    for probe in PROBES:
        path = Path(__file__).resolve().with_name("check.php" if probe == "di" else f"check_{probe}.php")
        reference = run([*php, path, stock], key)
        candidate = run([*compiled, path, staged], key)
        if reference.returncode or reference.stderr or not reference.stdout:
            raise SystemExit(f"{probe}: invalid reference")
        if candidate.returncode or candidate.stderr or candidate.stdout != reference.stdout:
            raise SystemExit(f"{probe}: staged mismatch")
        if probe == "flash":
            traced = run([*compiled, path, staged], key, True)
            if (traced.returncode or traced.stdout != reference.stdout
                    or traced.stderr != b"phpc_session flash\n" * 2):
                raise SystemExit("expected exactly two flash shortcuts")
    for mode in ("json", "blade"):
        reference = run([*php, stock / "request.php", mode, "10"], key)
        if reference.returncode or reference.stderr or not reference.stdout:
            raise SystemExit(f"{mode}: invalid reference")
        targets = [[*compiled, staged / "request.php"]]
        if args.standalone:
            targets.append([args.standalone.resolve()])
        for target in targets:
            candidate = run([*target, mode, "10"], key)
            if candidate.returncode or candidate.stderr or candidate.stdout != reference.stdout:
                raise SystemExit(f"{mode}: response mismatch")
            vm = len(target) == 1
            traced = run([*target, mode, "10"], key, True, vm=vm)
            if (traced.returncode or traced.stdout != reference.stdout
                    or traced.stderr.splitlines().count(b"phpc_session flash") != 10):
                raise SystemExit(f"{mode}: session trace mismatch")
            lines = traced.stderr.splitlines()
            for native in (b"phpc_native_0 native", b"phpc_native_1 native"):
                if lines.count(native) != 10:
                    raise SystemExit(f"{mode}: missing application method dispatch")
            if vm:
                for module in (b"Routing/Router.php", b"Session/Store.php"):
                    if b"phpc_vm " + bytes(tree) + b"/" + module not in lines:
                        raise SystemExit(f"{mode}: missing VM module")
    print(f"{len(PROBES)} probes, controller exclusions, flash coverage, JSON and Blade passed")


if __name__ == "__main__":
    main()
