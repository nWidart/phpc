"""Measure standalone builds on macOS with the same SDK and fresh output paths."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

SDK = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve()
FIXTURES = Path(__file__).resolve().parents[1] / "compatibility/fixtures"
TOOLS = [Path(arg).resolve() for arg in sys.argv[1:]]
if len(TOOLS) != 2 or sys.platform != "darwin":
    sys.exit("Usage on macOS: python3 embedded-link.py PARENT CANDIDATE")


def timed(command, **kwargs):
    start = time.perf_counter_ns()
    run = subprocess.run(command, capture_output=True, check=True, **kwargs)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if run.stderr:
        raise RuntimeError(run.stderr)
    return elapsed, run.stdout


def sample(tool, fixture, profile):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        source = root / "main.php"
        body = (FIXTURES / (fixture + ".phpt")).read_bytes()
        source.write_bytes(body.split(b"--FILE--\n")[1].split(b"--EXPECT")[0])
        _, expected = timed([SDK / "bin/php", "-n", source])
        env = os.environ.copy()
        log = root / "phases"
        if profile:
            env.update(PATH=f"{root}:{env['PATH']}", PHASES=str(log))
            for name in ("cc", "ld"):
                script = root / name
                script.write_text("""#!/bin/zsh -f
zmodload zsh/datetime
tool=${0:t}
if [[ $tool == cc && " $* " != *" -c "* ]]; then
    set -- "--ld-path=${0:h}/ld" "$@"
fi
start=$EPOCHREALTIME
/usr/bin/$tool "$@" || exit $?
echo "$tool $(( (EPOCHREALTIME - start) * 1000 ))" >> "$PHASES"
""")
                script.chmod(0o700)
        output = root / "app"
        build, _ = timed(
            [tool, "standalone", "--embedded", "--auto-extensions", source, output], env=env
        )
        source.unlink()
        moved = root / "empty"
        moved.mkdir()
        binary = output.rename(moved / "tool")
        run, actual = timed([binary], cwd=moved, env={})
        if actual != expected:
            raise RuntimeError((fixture, actual, expected))
        phases = log.read_text().splitlines() if profile else []
        if profile and sum(x.startswith("ld ") for x in phases) != 3:
            raise RuntimeError(f"Expected producer, extension and executable links: {phases}")
        return dict(build=build, run=run, size=binary.stat().st_size, phases=phases)


for profile, repeats in [(False, 6), (True, 3)]:
    for i in range(repeats + 1):
        for fixture in ("integer-foreach", "generators", "json"):
            for index in (i % 2, 1 - i % 2):
                result = sample(TOOLS[index], fixture, profile)
                result.update(
                    profile=profile, iteration=i, fixture=fixture, auto=True,
                    candidate=bool(index), load=os.getloadavg(),
                )
                print(json.dumps(result), flush=True)
