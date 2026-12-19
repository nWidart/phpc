"""Measure call coverage on the offline Composer fixtures. No request timings."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
APPS = HERE / "apps"
ENTRIES = ("monolog.php", "php-parser.php", "psr7.php", "targets.php")
TRACE = re.compile(r"phpc_native_(\d+) (native|fallback|replay)")
KERNEL = re.compile(r"phpc_native_(\d+) (\S+) \((.+):(\d+)\)")
CLOSURE = re.compile(r"\{closure\}@([1-9][0-9]*):(0|[1-9][0-9]*)")


def run(argv, **variables):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PHPC_")}
    p = subprocess.run(argv, capture_output=True, timeout=120, env={**env, **variables})
    if p.returncode:
        raise RuntimeError(f"{argv} exited {p.returncode}: {p.stderr[-500:]!r}")
    return p


def check_clean(p):
    if p.stderr:
        raise ValueError(f"unexpected diagnostics: {p.stderr[:500]!r}")
    return p.stdout


def compile_observer(path, source=HERE / "observer.c"):
    flags = shlex.split(check_clean(run(["php-config", "--includes"])).decode())
    link = ["-bundle", "-undefined", "dynamic_lookup"] if sys.platform == "darwin" else ["-shared"]
    check_clean(run(["cc", "-O2", "-fPIC", *flags, *link, source, "-o", path]))


def extensions(*modules):
    return ["php", "-n", "-d", "display_errors=stderr",
            *(arg for module in modules for arg in ("-d", f"extension={module}"))]


def parse_events(data, root):
    calls, traces = Counter(), Counter()
    for line in data.decode().splitlines():
        if line.startswith("coverage\t"):
            _, file, number, name = line.split("\t")
            if not name or not file or not number.isdecimal():
                raise ValueError(f"invalid observer record: {line[:200]}")
            path = Path(file)
            if path.is_relative_to(root) and ".." not in path.parts:
                file = path.relative_to(root).as_posix()
            else:
                # Preserve distinct outside definitions without publishing host paths.
                file = "<unknown>/" + hashlib.sha256(file.encode()).hexdigest()
            calls[file, int(number), name] += 1
        elif match := TRACE.fullmatch(line):
            traces[int(match[1]), match[2]] += 1
        else:
            raise ValueError(f"unexpected diagnostic: {line[:200]}")
    return calls, traces


def parse_build(log):
    kernels = {}
    counts = []
    for line in log.decode().splitlines():
        if match := KERNEL.fullmatch(line):
            index = int(match[1])
            if index != len(kernels):
                raise ValueError("duplicate or missing helper id")
            kernels[index] = (match[3], int(match[4]), match[2])
        elif summary := re.fullmatch(r"\d+ packages, \d+ files, (\d+) native functions", line):
            counts.append(int(summary[1]))
        elif line.startswith("phpc_native_"):
            raise ValueError(f"invalid helper mapping: {line}")
    if counts != [len(kernels)] or len(set(kernels.values())) != len(kernels):
        raise ValueError("incomplete or ambiguous build mapping")
    return kernels


def closure_positions(source):
    # Zend gives us no byte offset. Count every function/fn token, including
    # uncalled and ineligible declarations. Only a keyword followed by '('
    # can itself identify a closure supported by the compiler.
    script = """
    $tokens = PhpToken::tokenize(file_get_contents($argv[1]), TOKEN_PARSE);
    $positions = [];
    foreach ($tokens as $i => $token) {
        if (!$token->is([T_FN, T_FUNCTION])) continue;
        $next = $i + 1;
        while ($tokens[$next]->isIgnorable()) ++$next;
        $positions[$token->line][] = $tokens[$next]->text === '(' ? $token->pos : null;
    }
    echo json_encode((object) $positions, JSON_THROW_ON_ERROR);
    """
    return json.loads(check_clean(run([*extensions(), "-r", script, source])))


def observer_symbols(entry, kernels):
    positions = None
    symbols = {}
    for index, (file, line, name) in kernels.items():
        if "{closure}" in name:
            match = CLOSURE.fullmatch(name)
            if not match or file != entry or int(match[1]) != line:
                raise ValueError(f"{file}:{line} {name}: invalid closure mapping")
            if positions is None:
                positions = closure_positions(APPS / entry)
            if positions.get(str(line)) != [int(match[2])]:
                raise ValueError(f"{file}:{line} {name}: ambiguous closure or wrong offset")
            name = "{closure}"
        key = (file, line, name)
        if key in symbols:
            raise ValueError(f"duplicate observer mapping: {key}")
        symbols[key] = index
    return symbols


def summarize(rows):
    counts = {key: sum(row[key] for row in rows)
              for key in ("calls", "native", "fallback", "replay")}
    attempts = counts["native"] + counts["fallback"]
    return dict(distinct=len(rows), selected=sum(row["kernel"] is not None for row in rows),
                **counts, attempts=attempts,
                native_share=counts["native"] / counts["calls"] if counts["calls"] else None,
                fallback_rate=counts["fallback"] / attempts if attempts else None)


def coverage(entry, stock, kernels, traces):
    if not stock or any(i not in kernels for i, _ in traces):
        raise ValueError("missing observer data or unknown native helper")
    by_symbol = observer_symbols(entry, kernels)
    rows = []
    for (file, line, name), count in sorted(stock.items()):
        group = "app" if file == entry else "vendor" if file.startswith("vendor/") else "unknown"
        if name.endswith("::{closure}") and (file, line, "{closure}") in by_symbol:
            raise ValueError(f"{file}:{line} {name}: unsupported closure scope")
        index = by_symbol.get((file, line, name))
        events = {status: traces[index, status] for status in ("native", "fallback", "replay")}
        # These fixtures have no inlined calls or PHP-side bypasses. Fail
        # closed if that changes.
        if index is not None and sum(events.values()) != count:
            raise ValueError(f"{file}:{line} {name}: dispatch count mismatch")
        rows.append(dict(file=file, line=line, function=name, group=group, calls=count,
                         kernel=index, **events))
    total = summarize(rows)
    if total["attempts"] + total["replay"] != sum(traces.values()):
        raise ValueError("unattributed dispatch")
    groups = {group: summarize([r for r in rows if r["group"] == group])
              for group in ("app", "vendor", "unknown")}
    groups["total"] = total
    return dict(groups=groups, kernels_built=len(kernels), functions=rows)


def checked_output(p, oracle):
    if p.stdout != oracle:
        raise ValueError(f"stdout drift: {p.stdout[:200]!r}")
    return p.stderr


def observe(command, root, entry, oracle):
    p = run([*command, root / entry], PHPC_TRACE="1")
    return parse_events(checked_output(p, oracle), root)


def embedded(compiler, base, entry, oracle, options, kernels, traces):
    src = base / "source"
    shutil.copytree(APPS, src)
    executable = base / "standalone"
    log = check_clean(run([compiler, "standalone", "--embedded", "--auto-extensions",
                           "--composer", "--policy", HERE / "policy.json", src / entry, executable],
                          PHPC_EMBED_RUNTIME=os.environ["PHPC_EMBED_RUNTIME"], **options))
    if parse_build(log) != kernels:
        raise ValueError("embedded helper mapping changed")
    moved = base / "moved"
    moved.mkdir()
    executable.rename(moved / "cli")
    shutil.rmtree(src)
    p = subprocess.run([moved / "cli"], cwd=moved, capture_output=True, timeout=60, check=True,
                       env={"PATH": "", "PHPC_VM_TRACE": "1", "PHPC_TRACE": "1"})
    lines = checked_output(p, oracle).splitlines(keepends=True)
    modules = [line[8:].strip().decode() for line in lines if line.startswith(b"phpc_vm ")]
    calls, actual = parse_events(b"".join(line for line in lines if not line.startswith(b"phpc_vm ")),
                                 moved)
    if calls or actual != traces or entry not in modules or "vendor/autoload.php" not in modules:
        raise ValueError(f"{entry}: embedded module or dispatch mismatch")
    return dict(vm_loads=len(modules), distinct_modules=len(set(modules)))


def measure(compiler, observer, entry, oracle, stock, out, options, check_embedded):
    log = check_clean(run([compiler, "build", "--composer", APPS / entry, out], **options))
    kernels = parse_build(log)
    root = out / "app"
    native = out / "native.so"
    if check_clean(run([*extensions(native), root / entry])) != oracle:
        raise ValueError(f"{entry}: unobserved build output changed")
    calls, traces = observe(extensions(native, observer), root, entry, oracle)
    if calls != stock:
        raise ValueError(f"{entry}: PHP call counts changed: {calls-stock}, {stock-calls}")
    clean_calls, direct = observe(extensions(native), root, entry, oracle)
    if clean_calls or direct != traces:
        raise ValueError("observer changed dispatch")
    result = coverage(entry, stock, kernels, traces)
    if check_embedded:
        result["embedded"] = embedded(compiler, out, entry, oracle, options, kernels, traces)
    return result


def policies(entry, vendor):
    # "default" keeps the measurements from before the cost rule became the default.
    yield "default", {"PHPC_COST_MODEL": "0"}
    yield "cost_model", {"PHPC_COST_MODEL": "1"}
    if vendor and entry in ("targets.php", "psr7.php"):
        yield "guzzle", {"PHPC_COST_MODEL": "0", "PHPC_NATIVE_VENDOR": "guzzlehttp/psr7"}


def compare(compiler, observer, entry, base, check_embedded, vendor=False):
    oracle = check_clean(run([*extensions(), APPS / entry]))
    stock, unexpected = observe(extensions(observer), APPS, entry, oracle)
    if unexpected or not any(f == entry for f, _, _ in stock) or not any(
            f.startswith("vendor/") for f, _, _ in stock):
        raise ValueError(f"{entry}: missing app or vendor coverage or unexpected stock trace")
    result = {"stock": coverage(entry, stock, {}, Counter()),
              "stdout_sha256": hashlib.sha256(oracle).hexdigest(),
              "source_sha256": hashlib.sha256((APPS / entry).read_bytes()).hexdigest()}
    for mode, options in policies(entry, vendor):
        result[mode] = measure(compiler, observer, entry, oracle, stock, base / (mode + entry),
                               options, check_embedded)
    return result


def check_control(result):
    for mode in ("default", "cost_model"):
        app = {r["function"]: (r["calls"], r["native"], r["fallback"], r["replay"])
               for r in result[mode]["functions"] if r["group"] == "app"}
        tiny = 1 if mode == "default" else 0
        if app != {"increment": (1, tiny, 0, 0), "doublePositive": (2, 1, 1, 0)}:
            raise ValueError(f"{mode}: unexpected control dispatch: {app}")


def packages(path):
    return sorted((p["name"], p["version"], p["dist"]["reference"])
                  for p in json.loads(path.read_bytes())["packages"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    parser.add_argument("--embedded", action="store_true", help="also verify moved executables")
    parser.add_argument("--guzzle", action="store_true",
                        help="also measure opt-in vendor dispatch on both PSR-7 entries")
    opt = parser.parse_args()
    if opt.embedded and not os.getenv("PHPC_EMBED_RUNTIME"):
        parser.error("--embedded requires PHPC_EMBED_RUNTIME")
    lock = APPS / "composer.lock"
    installed = APPS / "vendor/composer/installed.json"
    if not installed.is_file() or packages(lock) != packages(installed):
        parser.error("install the locked dependencies first (apps/README.md)")
    compiler = opt.phpc.resolve()
    report = dict(php=check_clean(run(["php", "-n", "-r", "echo PHP_VERSION;"])).decode(),
                  compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest(),
                  lock_sha256=hashlib.sha256(lock.read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        observer = base / "observer.so"
        compile_observer(observer)
        report["control"] = compare(compiler, observer, "control.php", base, opt.embedded)
        check_control(report["control"])
        report["apps"] = {entry: compare(compiler, observer, entry, base, opt.embedded, opt.guzzle)
                          for entry in ENTRIES}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
