"""Run from the checkout with a local Docker Engine and a verified Linux web SDK."""
import argparse
from collections import Counter
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import select
import shutil
import subprocess
import sys
import tempfile
from time import monotonic
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/web_release"))
sys.path.insert(0, str(HERE.parent))
from experiments.embedded.build import REV
from operations import LIMITS, NGINX, cleanup, docker
from run import summarize

if not __debug__:
    raise SystemExit("unset PYTHONOPTIMIZE")

PYTHON = "python:3.13-alpine@sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e"
FPM = ["/php-fpm", "-F", "-n", "-y", "/app/pool.conf", "-d", "zend_extension=/opcache.so",
       "-d", "opcache.enable=1", "-d", "opcache.validate_timestamps=0",
       "-d", "opcache.file_update_protection=0", "-d", "memory_limit=128M",
       "-d", "display_errors=0", "-d", "log_errors=1", "-d", "register_argc_argv=0"]
PHPC = ["--port", "9000", "--queue", "16", "--timeout-ms", "5000"]
# Keep the observer alive. Only shell builtins run between the two CPU readings.
METER = """
cd /sys/fs/cgroup
while read -r signal; do
    while read -r key value; do
        case "$key" in
            usage_usec) cpu=$value ;;
            throttled_usec) throttled=$value ;;
        esac
    done < cpu.stat
    read -r current < memory.current
    read -r peak < memory.peak
    echo "$cpu $current $peak $throttled"
done
"""


def build(dist, php, image):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        sdk, = [file for prefix in ("phpc-sdk", "phpc-web-sdk")
                for file in dist.glob(f"{prefix}-*-unknown-linux-gnu.tar.gz")]
        digest = hashlib.sha256(sdk.read_bytes()).hexdigest()
        assert Path(f"{sdk}.sha256").read_text().split() == [digest, sdk.name]
        for path in [sdk, Path(f"{sdk}.sha256"), ROOT / "experiments/embedded/configure.sh",
                     HERE / "index.php", HERE / "pool.conf"]:
            shutil.copy(path, root)
        shutil.copy(HERE.parent / "app/index.php", root / "quote.php")
        subprocess.run(["git", "-C", php, "archive", "-o", root / "php.tar", REV], check=True)
        subprocess.run(["docker", "build", "--provenance=false", "-f", HERE / "Dockerfile",
                        "-t", image, root], check=True, timeout=1200)
        return dict(sdk=sdk.name, sha256=digest, php=REV)


@contextmanager
def channel(*args):
    with subprocess.Popen(["docker", "exec", "-i", *args], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as process:
        try:
            yield process
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        assert process.returncode == 0


def send(process):
    print("go", file=process.stdin, flush=True)


@contextmanager
def servers(image, kind, trace=False, site="/site", workers=2):
    with ExitStack() as stack:
        def launch(*args):
            container = docker("run", "-d", *LIMITS, *args, timeout=120)
            stack.callback(cleanup, "rm", "-f", container)
            return container

        env = ["-e", "PHPC_TRACE=1"] if trace and kind == "phpc" else []
        command = FPM if kind == "fpm" else [site, *PHPC, "--workers", str(workers)]
        app = launch("--network=none", *env, image, *command)
        shared = ["--network=container:" + app, "--user=10001:10001"]
        protocol = "fastcgi_pass " if kind == "fpm" else "proxy_pass http://"
        conf = (HERE / "nginx.conf").read_text().replace("BACKEND_PASS", protocol + "127.0.0.1:9000;")
        proxy = launch(*shared, "--entrypoint=sh", NGINX, "-ec",
                       "cat >/tmp/nginx.conf <<'EOF'\n" + conf + "EOF\nexec nginx -c /tmp/nginx.conf -g 'daemon off;'")
        bench = launch(*shared, "-v", f"{HERE.parent}:/bench:ro", "-e", "PYTHONPATH=/bench",
                       PYTHON, "sleep", "900")
        try:
            # Check both listeners without warming PHP or creating sessions.
            docker("exec", app, "sh", "-ec", """
                for i in $(seq 100); do
                    if grep -q ':2328 .* 0A ' /proc/net/tcp && grep -q ':1F90 .* 0A ' /proc/net/tcp; then
                        exit 0
                    fi
                    sleep .05
                done
                exit 1""")
            yield app, proxy, [bench, "python", "-Bu", "/bench/fpm/client.py"]
        except Exception:
            for container in [app, proxy]:
                subprocess.run(["docker", "logs", "--tail=20", container])
            raise


def verify(image, site="/site", workers=2):
    profiles = {}
    evidence = []
    for kind in ("fpm", "phpc"):
        with (servers(image, kind, trace=True, site=site, workers=workers) as (app, _, client),
              channel(*client, "verify") as process):
            profile = json.loads(process.stdout.readline())
            profiles[kind] = profile
            print(kind, profile, flush=True)
            for stage in ("cart", "quote", "guard", "overflow"):
                if stage != "cart":
                    send(process)
                    assert process.stdout.readline().strip() == stage
                if kind == "phpc":
                    log = subprocess.check_output(["docker", "logs", app], stderr=subprocess.STDOUT, text=True)
                    calls = re.findall(r"^phpc_native_\d+ \w+", log, re.M)
                    print(stage, calls, flush=True)
                    assert [line.split()[1] for line in calls] == ["native", "native", "fallback"][:len(evidence)]
                    evidence.append(calls)
    assert calls[1].split()[0] == calls[2].split()[0], "overflow must hit the same guard"
    validate_profiles(profiles)
    return dict(profiles=profiles, traces=evidence)


def validate_profiles(profiles):
    stock, compiled = profiles["fpm"].copy(), profiles["phpc"].copy()
    assert stock.pop("sapi") == "fpm-fcgi" and compiled.pop("sapi") == "cgi-fcgi"
    assert stock.pop("cached") and not compiled.pop("cached")
    assert stock.pop("file_only") == "0" and compiled.pop("file_only") == "1"
    assert stock["opcache"] == "1" and not stock["jit_buffer"]
    # Each SAPI registers its own module. All application extensions must match.
    left, right = set(stock.pop("extensions")), set(compiled.pop("extensions"))
    assert left - right == {"cgi-fcgi"} and right - left == {"phpc"}
    assert stock == compiled


def sample(process):
    send(process)
    return list(map(int, process.stdout.readline().split()))


def measure(client, meters, base, case, count, cycles, seconds):
    with channel(*client, str(base), case, str(count), str(cycles), str(seconds)) as process:
        assert process.stdout.readline().strip() == "ready"
        loads = [os.getloadavg()]
        readings = [[sample(m) for m in meters]]
        send(process)
        limit = monotonic() + 90
        while not select.select([process.stdout], [], [], .5)[0]:
            if monotonic() > limit:
                raise TimeoutError("load window exceeded 90 seconds")
            readings.append([sample(m) for m in meters])
            loads.append(os.getloadavg())
        assert process.stdout.readline().strip() == "done"
        readings.append([sample(m) for m in meters])
        loads.append(os.getloadavg())
        send(process)
        results = json.load(process.stdout)
    return dict(case=case, clients=count, seconds=seconds, cycles=cycles,
                readings=readings, load=loads, results=results)


def summary(row):
    rows = [sample for _, samples, _ in row["results"] for sample in samples]
    elapsed = (max(r[3] + r[4] for r in rows) - min(r[3] for r in rows)) / 1e9
    counts = Counter(r[2] for r in rows)
    stats = summarize([r[4] for r in rows])
    stats.update(wall=elapsed, rps=counts["ok"] / elapsed, failures=len(rows) - counts["ok"],
                 outcomes=dict(counts), statuses=dict(Counter(r[1] for r in rows)),
                 bad_carts=sum(result != "ok" for _, _, result in row["results"]))
    for index, name in enumerate(("backend", "proxy", "client")):
        readings = [pair[index] for pair in row["readings"]]
        stats[name] = dict(cpu_us=readings[-1][0] - readings[0][0],
                           throttled_us=readings[-1][3] - readings[0][3],
                           current=readings[-1][1], peak=readings[-1][2])
    return stats


def run(image, output, smoke):
    # Reverse both server and sweep order. Each pass gets empty tmpfs and fresh workers.
    sweep = [(case, n, 2 if smoke else 1600 // n, 0)
             for case in ("cart", "quote", "mixed") for n in (1, 2, 4, 8)]
    if smoke:
        sweep = sweep[::3]
    for number, order in enumerate((("fpm", "phpc"), ("phpc", "fpm"))):
        cases = list(reversed(sweep)) if number else sweep.copy()
        cases.append(("mixed", 4, 100000, 1 if smoke else 15))
        for kind in order:
            with servers(image, kind) as (app, proxy, client):
                cold = int(docker("exec", *client, "cold"))
                print(kind, "first login ns", cold, flush=True)
                with ExitStack() as stack:
                    meters = [stack.enter_context(channel(cid, "sh", "-ec", METER))
                              for cid in (app, proxy, client[0])]
                    for i, args in enumerate(cases):
                        row = measure(client, meters, 100 + i * 10, *args)
                        row.update(server=kind, block=number, first_login_ns=cold)
                        stats = summary(row)
                        print(kind, args, stats, flush=True)
                        output.write(json.dumps(row, separators=(",", ":")) + "\n")
                        output.flush()
                        if stats["failures"] or stats["bad_carts"]:
                            raise RuntimeError("invalid responses, see raw window")
                docker("exec", app, "grep", "-qx", "oom_kill 0", "/sys/fs/cgroup/memory.events")
        if smoke:
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("php_src", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    image = "phpc-fpm-" + uuid.uuid4().hex[:12]
    with gzip.open(args.output, "xt", compresslevel=5) as output, ExitStack() as stack:
        meta = build(args.dist, args.php_src, image)
        stack.callback(cleanup, "image", "rm", image)
        meta.update(verify(image))
        meta.update(start=datetime.now(timezone.utc).isoformat(), host=platform.platform(),
                    engine=docker("version", "--format", "{{.Server.Version}}"),
                    revision=subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip())
        output.write(json.dumps(meta) + "\n")
        if not args.verify_only:
            run(image, output, args.smoke)


if __name__ == "__main__":
    main()
