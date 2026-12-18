"""Run trusted, self-contained CLI PHPTs against stock PHP, phpc run and VM."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PHP = ["php", "-n"]
EXPECTATIONS = {"EXPECT", "EXPECTF", "EXPECTREGEX"}
SUPPORTED = {"TEST", "FILE", "FILEEOF", "SKIPIF", "EXTENSIONS", "DESCRIPTION",
             "CREDITS", "INI", "ARGS", "STDIN", "CLEAN"} | EXPECTATIONS
INI_KEYS = {
    "precision", "serialize_precision", "memory_limit", "error_reporting",
    "zend.enable_gc", "zend.assertions", "assert.exception", "short_open_tag",
    "zend.exception_ignore_args", "zend.exception_string_param_max_len",
    "variables_order", "ignore_repeated_errors", "ignore_repeated_source",
}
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
    if "FILEEOF" in sections:
        if "FILE" in sections:
            raise Unsupported("conflicting FILE and FILEEOF")
        sections["FILE"] = sections.pop("FILEEOF").rstrip(b"\r\n")
    if "FILE" not in sections or len(EXPECTATIONS & sections.keys()) != 1:
        raise Unsupported("need FILE and exactly one expectation")
    parts = sections.get("EXPECTF", b"").split(b"%r")
    if len(parts) % 2 == 0:
        raise Unsupported("unclosed EXPECTF %r")
    if any(re.search(rb"%(?![eisSdxfcaAw0])", part.replace(b"%%", b"")) for part in parts[::2]):
        raise Unsupported("unknown EXPECTF placeholder")
    return sections


def ini_flags(data):
    flags = []
    for line in data.decode(errors="replace").splitlines():
        if not line.strip() or line.lstrip().startswith(";"):
            continue
        key, _, value = (s.strip() for s in line.partition("="))
        if key not in INI_KEYS or not re.fullmatch(r"[a-zA-Z0-9_&|~+()-]+", value):
            raise Unsupported(f"INI directive {key}")
        if key == "memory_limit":
            limit = re.fullmatch(r"([0-9]{1,9})([Mm]?)", value)
            if not limit or not 0 < int(limit[1]) <= (256 if limit[2] else 256 << 20):
                raise Unsupported("INI memory_limit outside 1 byte to 256 MiB")
        flags.extend(["-d", f"{key}={value}"])
    return flags


def php_executable():
    binary = shutil.which("php")
    if not binary:
        raise Failure("php not found on PATH")
    return str(Path(binary).resolve())


def php_path(base, flags):
    # phpc resolves php via PATH. Scope the same -d arguments to all child
    # interpreters without changing the environment of concurrent cases.
    if not flags:
        return None
    directory = base / "bin"
    directory.mkdir()
    wrapper = directory / "php"
    command = shlex.join([php_executable(), *flags])
    wrapper.write_text(f'#!/bin/sh\nexec {command} "$@"\n')
    wrapper.chmod(0o700)
    return str(directory) + os.pathsep + os.environ["PATH"]


# Only follow literal .inc dependencies under the test directory. Bare
# includes use cwd and __DIR__ references need an explicit VM module.
INCLUDE = re.compile(
    rb"""\b(?:require|include)(?:_once)?\s*\(?\s*"""
    rb"""(__DIR__\s*\.\s*(?:DIRECTORY_SEPARATOR\s*\.\s*)?)?"""
    rb"""(['"])(/?[A-Za-z0-9_./-]+\.inc)\2""", re.I)


def fixtures(path, source):
    files, modules = {}, set()
    pending = [(Path("."), source)]
    while pending:
        parent, data = pending.pop()
        for match in INCLUDE.finditer(data):
            anchored, _, literal = match.groups()
            if not anchored and literal.startswith(b"/"):
                continue
            name = (parent if anchored else Path(".")) / literal.decode().lstrip("/")
            if ".." in name.parts:
                raise Unsupported(f"fixture outside test directory: {name}")
            file = path.parent / name
            # PHP also searches the including script's directory after cwd.
            if not anchored and not file.exists():
                name = parent / name
                file = path.parent / name
            if file.resolve() != file:
                raise Unsupported(f"symlinked fixture: {name}")
            if not file.is_file():
                continue  # Some tests deliberately open nonexistent files.
            if anchored:
                modules.add(str(name))
            if name not in files:
                files[name] = file.read_bytes()
                pending.append((name.parent, files[name]))
    return files, sorted(modules)


def invoke(stage, command, cwd, timeout, stdin=b"", path_env=None):
    # phpc spawns PHP and the host compiler. Kill the group on a deadline.
    env = os.environ.copy()
    php = php_executable()
    env.update(TEST_PHP_EXECUTABLE=php, TEST_PHP_EXECUTABLE_ESCAPED=shlex.quote(php))
    if path_env:
        env["PATH"] = path_env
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


def checked(stage, command, cwd, timeout, stdin=b"", path_env=None):
    code, out, err = invoke(stage, command, cwd, timeout, stdin, path_env)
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
    flags = ini_flags(sections.get("INI", b""))
    embedded = getattr(options, "embedded", False)
    if embedded and any(pair.partition("=")[0] not in
                        {"precision", "serialize_precision", "zend.assertions"} for pair in flags[1::2]):
        raise Unsupported("INI directive outside embedded runtime profile")
    try:
        args = shlex.split(sections.get("ARGS", b"").decode())
    except ValueError as exc:
        raise Unsupported(f"invalid ARGS: {exc}") from exc
    if any("\0" in arg for arg in args):
        raise Unsupported("NUL in ARGS")
    files, modules = fixtures(path, sections["FILE"])
    if files:
        result["fixtures"] = {str(k): hashlib.sha256(v).hexdigest() for k, v in files.items()}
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
        path_env = php_path(base, flags)

        def reset():
            # Reuse the same absolute name without carrying writes between modes.
            if root.exists():
                shutil.rmtree(root)
            root.mkdir()
            entry.write_bytes(sections["FILE"])
            for name, contents in files.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(contents)

        def execute(stage, cmd, reference=None):
            # Validate before CLEAN so a second failure cannot hide the first.
            failed = None
            try:
                outcome = invoke(stage, cmd + args, root, timeout, sections.get("STDIN", b""), path_env)
                if reference is None:
                    check_expectation(sections, outcome[1], root, timeout)
                else:
                    compare(reference, outcome, root, stage in ("exec", "embedded") and not options.local)
            except (Failure, OSError) as exc:
                failed = exc
            if sections.get("CLEAN"):
                try:
                    clean = entry.with_suffix(".clean.php")
                    clean.write_bytes(sections["CLEAN"])
                    output = checked("CLEAN", PHP + [clean], root, timeout)
                    if output.strip():
                        raise Failure(f"CLEAN output {output[:300]!r}")
                except (Failure, OSError) as exc:
                    if failed:
                        raise Failure(f"{failed} | {exc}") from exc
                    raise
            if failed:
                raise failed
            return outcome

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
        stock = execute("stock", PHP + ["-f", entry, "--"])
        result["stock_exit"] = stock[0]
        errors = []
        for mode in modes(embedded):
            try:
                reset()
                if mode == "embedded":
                    binary = base / "application"
                    extensions_args = []
                    if getattr(options, "auto_extensions", False):
                        extensions_args.append("--auto-extensions")
                        for name in sorted(needed):
                            extensions_args.extend(["--extension", name.decode()])
                    command = [options.phpc, "standalone", "--embedded", *extensions_args,
                               *flags, entry, binary, *modules]
                    code, out, err = invoke("link", command, root, timeout)
                    if code or err:
                        raise Failure(f"link exit {code}, stdout {out[:300]!r}, stderr {err[:300]!r}")
                    entry.unlink()
                    for name in modules:
                        (root / name).unlink()
                    cmd = [binary]
                elif mode == "vm":
                    local = options.local
                    pack_flags = ["--local"] if local else []
                    packed = invoke("pack", [options.phpc, "pack", *pack_flags, entry, bundle, *modules],
                                    root, timeout, path_env=path_env)
                    code, out, err = packed
                    if code or err:
                        # Keep a matching rejection separate from an executed VM pass.
                        if code == 255 and (out or err) and not bundle.exists():
                            result["pack_diagnostic"] = "MATCH" if packed == stock else "DIFFER"
                        raise Failure(f"pack exit {code}, stdout {out[:300]!r}, stderr {err[:300]!r}")
                    if not local:
                        entry.unlink()
                    cmd = [options.phpc, "exec", bundle]
                else:
                    cmd = [options.phpc, "run", entry]
                execute("embedded" if mode == "embedded" else cmd[1], cmd, stock)
                result[mode] = "PASS"
            except (Failure, OSError) as exc:
                result[mode] = "FAIL"
                errors.append(f"{mode} {exc}")
        return ("FAIL", " | ".join(errors)) if errors else ("PASS", "")


def modes(embedded):
    return ("run", "vm", "embedded") if embedded else ("run", "vm")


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
    paths = set()
    for name in names:
        path = (root / name).resolve(strict=True)
        if (Path(name).is_absolute() or not path.is_relative_to(root)
                or path.suffix != ".phpt" or not path.is_file()):
            raise ValueError(f"expected a relative .phpt file inside {root}, got {name}")
        if path in paths:
            raise ValueError(f"duplicate selection {name}")
        paths.add(path)
    if not paths:
        raise ValueError("no tests selected")
    return sorted(paths)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parent / "target/release/phpc")
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument("--embedded", action="store_true",
                         help="also link and run an application using PHPC_EMBED_RUNTIME")
    targets.add_argument("--local", action="store_true",
                        help="pack against real paths, retain input files and compare without path translation")
    parser.add_argument("--auto-extensions", action="store_true",
                        help="select the embedded extension set and include PHPT EXTENSIONS")
    parser.add_argument("--jobs", type=int, default=1, help="concurrent tests (default 1)")
    parser.add_argument("--timeout", type=float, default=15, help="seconds per subprocess")
    parser.add_argument("--json", action="store_true", help="write one JSON report to stdout")
    parser.add_argument("--php-src", type=Path, help="trusted local checkout, explicit files required")
    parser.add_argument("tests", nargs="*", help="relative PHPT paths (default all bundled fixtures)")
    options = parser.parse_args()
    if options.auto_extensions and not options.embedded:
        parser.error("--auto-extensions requires --embedded")
    if options.embedded and os.environ.get("PHPC_EMBED_RUNTIME"):
        os.environ["PHPC_EMBED_RUNTIME"] = str(Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve())
    if options.jobs < 1:
        parser.error("jobs must be positive")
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
    report = dict(local=options.local, auto_extensions=options.auto_extensions, php=php, version=version, phpc=str(options.phpc),
                  phpc_sha256=hashlib.sha256(options.phpc.read_bytes()).hexdigest(),
                  root=str(options.root), timeout=options.timeout, results=[])
    if not options.json:
        mode = "local" if options.local else "relocatable"
        print(f"PHP {version} ({php}) | {options.phpc} | {options.root} | VM {mode}", flush=True)
    task = partial(evaluate, options=options, extensions=extensions)
    with ThreadPoolExecutor(max_workers=options.jobs) as pool:
        for row in pool.map(task, paths):
            report["results"].append(row)
            if not options.json:
                outcomes = " ".join(f"{m}={row[m]}" for m in modes(options.embedded) if m in row)
                fields = (row["status"], row["test"], outcomes, row.get("reason"))
                print(" ".join(filter(None, fields)), flush=True)

    counts = Counter(row["status"] for row in report["results"])
    report["summary"] = {"selected": len(paths), **{s: counts[s] for s in STATUSES}}
    report["jobs"] = options.jobs
    report["pack_diagnostics"] = {
        key: sum(row.get("pack_diagnostic") == key for row in report["results"])
        for key in ("MATCH", "DIFFER")
    }
    report["modes"] = {
        mode: {status: sum(row.get(mode) == status for row in report["results"])
               for status in ("PASS", "FAIL")}
        for mode in modes(options.embedded)
    }
    if options.json:
        print(json.dumps(report, indent=2))
    else:
        print(" ".join(f"{k}={v}" for k, v in report["summary"].items()))
    return int(bool(counts["FAIL"] or not counts["PASS"]))


if __name__ == "__main__":
    sys.exit(main())
