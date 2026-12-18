"""Run trusted, self-contained CLI PHPTs against stock PHP, phpc run and VM."""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PHP = ["php", "-n"]
EXPECTATIONS = {"EXPECT", "EXPECTF", "EXPECTREGEX"}
SUPPORTED = {"TEST", "FILE", "SKIPIF", "EXTENSIONS", "DESCRIPTION", "CREDITS"} | EXPECTATIONS
HEADER = re.compile(rb"^--([A-Za-z0-9_]+)--[ \t]*\r?$", re.M)
STATUSES = ("PASS", "FAIL", "SKIP", "UNSUPPORTED")


class Unsupported(Exception):
    pass


class Failure(Exception):
    pass


def parse(data):
    headers = list(HEADER.finditer(data))
    if not headers or headers[0].start() or headers[0][1] != b"TEST":
        raise Unsupported("expected --TEST-- first")
    sections = {}
    for i, header in enumerate(headers):
        name = header[1].decode()
        if name in sections:
            raise Unsupported(f"duplicate --{name}--")
        end = headers[i + 1].start() if i + 1 < len(headers) else len(data)
        sections[name] = data[header.end() + 1:end]
    unknown = sections.keys() - SUPPORTED
    if unknown:
        raise Unsupported("sections " + ", ".join(sorted(unknown)))
    if "FILE" not in sections or len(EXPECTATIONS & sections.keys()) != 1:
        raise Unsupported("need FILE and exactly one expectation")
    fmt = sections.get("EXPECTF", b"").replace(b"%%", b"")
    if re.search(rb"%(?![eisSdxfcaAw])", fmt):
        raise Unsupported("unknown EXPECTF placeholder or raw regex")
    return sections


def invoke(stage, command, cwd, timeout, stdin=b""):
    # phpc spawns PHP and the host compiler. Kill the group on a deadline.
    env = os.environ.copy()
    for name in ("PHPC_TRACE", "PHPC_VM_TRACE"):
        env.pop(name, None)
    env.update(LC_ALL="C", TZ="UTC", PWD=str(cwd))
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.PIPE,
                                       stdout=out, stderr=err, start_new_session=True)
        except OSError as exc:
            raise Failure(f"{stage} launch failed: {exc}") from exc
        with process as proc:
            try:
                proc.communicate(stdin, timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise Failure(f"{stage} timed out after {timeout:g}s") from None
        streams = []
        for stream in (out, err):
            stream.seek(0)
            limit = 4 * 1024 * 1024
            data = stream.read(limit + 1)
            if len(data) > limit:
                raise Failure(f"{stage} output exceeds {limit} bytes")
            streams.append(data)
        stdout, stderr = streams
    if proc.returncode < 0:
        raise Failure(f"{stage} signal {-proc.returncode}, stderr {stderr[:300]!r}")
    return proc.returncode, stdout, stderr


def checked(stage, command, cwd, timeout, stdin=b""):
    code, out, err = invoke(stage, command, cwd, timeout, stdin)
    if code or err:
        raise Failure(f"{stage} exit {code}, stdout {out[:300]!r}, stderr {err[:300]!r}")
    return out


def check_expectation(sections, stdout, cwd, timeout):
    (kind,) = EXPECTATIONS & sections.keys()
    # PHPT trimming applies only to the oracle. Compare actual streams byte for byte.
    expected, actual = (v.replace(b"\r\n", b"\n").strip(b" \t\n\r\0\v")
                        for v in (sections[kind], stdout))
    if kind == "EXPECT":
        matches = expected == actual
    else:
        result = checked(kind, PHP + [HERE / "match.php", kind, str(len(expected))],
                         cwd, timeout, expected + actual)
        matches = result == b"1"
    if not matches:
        raise Failure(f"stock {kind} mismatch, expected {expected[:300]!r}, got {actual[:300]!r}")


VM_ROOT = re.compile(rb"""(?<![\w./-])/__phpc__(?=$|[/\s:'"\]\)])""")


def compare(stock, candidate, root, vm):
    differences = []
    if stock[0] != candidate[0]:
        differences.append(f"exit {candidate[0]} (stock {stock[0]})")
    for name, want, got in zip(("stdout", "stderr"), stock[1:], candidate[1:]):
        if vm and want != got:
            got = VM_ROOT.sub(lambda _: os.fsencode(root), got)
        if want != got:
            offset = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b),
                          min(len(want), len(got)))
            sample = slice(max(0, offset - 30), offset + 100)
            differences.append(f"{name} byte {offset}, stock {want[sample]!r}, got {got[sample]!r}")
    if differences:
        raise Failure(", ".join(differences))


def run_case(path, options, extensions, result):
    data = path.read_bytes()
    result["sha256"] = hashlib.sha256(data).hexdigest()
    sections = parse(data)
    needed = {line.strip().lower() for line in sections.get("EXTENSIONS", b"").splitlines()
              if line.strip()}
    missing = needed - extensions
    if missing:
        return "SKIP", f"missing extensions {sorted(missing)!r}"

    with tempfile.TemporaryDirectory(prefix="phpt-") as tmp:
        base = Path(tmp).resolve()
        root = base / "work"
        entry = root / path.with_suffix(".php").name
        bundle = base / "test.vm"
        timeout = options.timeout

        def reset():
            # Reuse the same absolute name without carrying writes between modes.
            if root.exists():
                shutil.rmtree(root)
            root.mkdir()
            entry.write_bytes(sections["FILE"])

        if "SKIPIF" in sections:
            reset()
            skip = entry.with_suffix(".skip.php")
            skip.write_bytes(sections["SKIPIF"])
            message = checked("SKIPIF", PHP + [skip], root, timeout).strip()
            if re.match(rb"skip\b", message, re.I):
                return "SKIP", message[:300].decode(errors="replace")
            if message:
                raise Failure(f"unexpected SKIPIF output {message[:300]!r}")

        reset()
        stock = invoke("stock", PHP + ["-f", entry, "--"], root, timeout)
        check_expectation(sections, stock[1], root, timeout)
        result["stock_exit"] = stock[0]
        errors = []
        for mode in ("run", "vm"):
            try:
                reset()
                if mode == "vm":
                    checked("pack", [options.phpc, "pack", entry, bundle], root, timeout)
                    entry.unlink()
                    cmd = [options.phpc, "exec", bundle]
                else:
                    cmd = [options.phpc, "run", entry]
                candidate = invoke(cmd[1], cmd, root, timeout)
                compare(stock, candidate, root, mode == "vm")
                result[mode] = "PASS"
            except (Failure, OSError) as exc:
                result[mode] = "FAIL"
                errors.append(f"{mode} {exc}")
        return ("FAIL", " | ".join(errors)) if errors else ("PASS", "")


def evaluate(path, options, extensions):
    result = {"test": str(path.relative_to(options.root))}
    try:
        status, reason = run_case(path, options, extensions, result)
    except Unsupported as exc:
        status, reason = "UNSUPPORTED", str(exc)
    except (Failure, OSError) as exc:
        status, reason = "FAIL", str(exc)
    result["status"] = status
    if reason:
        result["reason"] = reason
    return result


def select(root, names):
    paths = []
    for name in names:
        path = (root / name).resolve(strict=True)
        if (Path(name).is_absolute() or not path.is_relative_to(root)
                or path.suffix != ".phpt" or not path.is_file()):
            raise ValueError(f"expected a relative .phpt file inside {root}, got {name}")
        if path in paths:
            raise ValueError(f"duplicate selection {name}")
        paths.append(path)
    if not paths:
        raise ValueError("no tests selected")
    return sorted(paths)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parent / "target/release/phpc")
    parser.add_argument("--timeout", type=float, default=15, help="seconds per subprocess")
    parser.add_argument("--json", action="store_true", help="write one JSON report to stdout")
    parser.add_argument("--php-src", type=Path, help="trusted local checkout, explicit files required")
    parser.add_argument("tests", nargs="*", help="relative PHPT paths (default all bundled fixtures)")
    options = parser.parse_args()
    if not math.isfinite(options.timeout) or options.timeout <= 0:
        parser.error("timeout must be positive and finite")
    try:
        options.root = (options.php_src or HERE / "fixtures").resolve(strict=True)
        names = options.tests
        if not names and not options.php_src:
            names = [p.relative_to(options.root) for p in options.root.rglob("*.phpt")]
        paths = select(options.root, names)
        options.phpc = options.phpc.resolve(strict=True)
        if not options.phpc.is_file() or not os.access(options.phpc, os.X_OK):
            raise ValueError(f"not executable: {options.phpc}")
        probe = 'echo json_encode([PHP_BINARY, PHP_VERSION, get_loaded_extensions()]);'
        php, version, modules = json.loads(checked("PHP probe", PHP + ["-r", probe], HERE, options.timeout))
    except (OSError, ValueError, Failure) as exc:
        parser.error(str(exc))

    extensions = {name.lower().encode() for name in modules}
    report = dict(php=php, version=version, phpc=str(options.phpc),
                  phpc_sha256=hashlib.sha256(options.phpc.read_bytes()).hexdigest(),
                  root=str(options.root), timeout=options.timeout, results=[])
    if not options.json:
        print(f"PHP {version} ({php}) | {options.phpc} | {options.root}", flush=True)
    for path in paths:
        row = evaluate(path, options, extensions)
        report["results"].append(row)
        if not options.json:
            modes = " ".join(f"{m}={row[m]}" for m in ("run", "vm") if m in row)
            print(" ".join(filter(None, (row["status"], row["test"], modes, row.get("reason")))),
                  flush=True)

    counts = Counter(row["status"] for row in report["results"])
    report["summary"] = {"selected": len(paths), **{s: counts[s] for s in STATUSES}}
    if options.json:
        print(json.dumps(report, indent=2))
    else:
        print(" ".join(f"{k}={v}" for k, v in report["summary"].items()))
    return int(bool(counts["FAIL"] or not counts["PASS"]))


if __name__ == "__main__":
    sys.exit(main())
