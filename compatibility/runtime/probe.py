"""Controlled CLI experiments for four pinned local VM discrepancies."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

from audit import HERE, phpt, require, verify


PEAK = "memory_get_peak_usage"
LOWER = "oom_unserialize_007"
UPPER = "oom_unserialize_008"
OPCACHE = "Zend OPcache"
INVENTORY = b"""<?php
echo json_encode([get_loaded_extensions(), get_loaded_extensions(true)]);
"""
ALLOCATION = b"""<?php
memory_reset_peak_usage();
$start = memory_get_usage();
$peak = memory_get_peak_usage();
$array = range(1, 1024*1024);
$end = memory_get_usage();
$high = memory_get_peak_usage();
unset($array);
$held = memory_get_peak_usage();
memory_reset_peak_usage();
$reset = memory_get_peak_usage();
echo json_encode([$end-$start, $high-$peak, $held-$peak, $reset-$peak]);
"""
# Avoid emitting the environment or even the path values.
SERVER = b"""<?php
foreach (['PHP_SELF','SCRIPT_NAME','SCRIPT_FILENAME','PATH_TRANSLATED'] as $key) {
    $value = $_SERVER[$key] ?? null;
    $fields[$key] = $value === null ? 'absent' : ($value === __FILE__ ? 'entry' :
        (basename($value) === 'entry' ? 'launcher' : 'other'));
}
echo json_encode($fields);
"""


def measure(phpc, name, source, flags, *, cache=False):
    """Use one physical entry name, one fresh cache and a new process per reading."""
    with tempfile.TemporaryDirectory(prefix="phpt-") as tmp:
        base = Path(tmp).resolve()
        root = base / "work/Zend/tests"
        root.mkdir(parents=True)
        entry = root / f"{name}.php"
        entry.write_bytes(source)
        bundle = base / "test.vm"
        path = phpt.php_path(base, flags)
        phpt.checked("pack", [phpc, "pack", "--local", entry, bundle], root, 60, path_env=path)
        cli = ["-f", entry, "--"]

        def launch(stage, cmd, env=path):
            code, out, err = phpt.invoke(stage, cmd, root, 60, path_env=env)
            require(code == (255 if name.startswith("oom_") else 0) and not err,
                    f"{name} {stage} exit {code}, stderr {err[:250]!r}")
            return out

        rows = {"stock": launch("stock", phpt.PHP + cli),
                "vm": launch("vm", [phpc, "exec", bundle])}
        if cache:
            loaded = phpt.PHP + ["-d", f"opcache.lockfile_path={base}", "-d", "zend_extension=opcache"]
            rows["loaded"] = launch("loaded", loaded + ["-d", "opcache.enable_cli=0"] + cli)
            cached = loaded + ["-d", "opcache.enable_cli=1", "-d", "opcache.file_cache_only=1",
                               "-d", "opcache.validate_timestamps=0", "-d", "opcache.file_update_protection=0",
                               "-d", "opcache.file_cache_consistency_checks=1", "-d", f"opcache.file_cache={base}"]
            rows["cold"] = launch("cold", cached + cli)
            # A fallback to source must fail, even if the cached program itself exits 255.
            entry.write_bytes(b"<?php exit(42);")
            rows["warm"] = launch("warm", cached + cli)
            if name != "017":
                # Replace only our private wrapper, keeping the PATH length constant.
                (base / "bin/php").unlink()
                (base / "bin").rmdir()
                env = phpt.php_path(base, flags + ["-d", "variables_order=GPC"])
                rows["warm_gpc"] = launch("warm_gpc", cached + cli, env)
                rows["vm_gpc"] = launch("vm_gpc", [phpc, "exec", bundle], env)
        return rows


def inventory(rows):
    names = {stage: [sorted(group) for group in json.loads(out)] for stage, out in rows.items()}
    normal, zend = names["stock"]
    for stage, pair in names.items():
        additions = [] if stage == "stock" else [OPCACHE]
        extra = ["phpc"] if stage == "vm" else []
        require(pair == [sorted(normal + additions + extra), sorted(zend + additions)],
                f"unexpected module names in {stage}")
    return {stage: list(map(len, pair)) for stage, pair in names.items()}


def readings(name, rows):
    # Check every byte besides the measured numbers, including the OOM path and line.
    stock = rows["stock"]
    result = {}
    for stage, out in rows.items():
        if name == PEAK:
            result[stage] = verify(name, (0, stock, b""), (0, out, b""))["peak_bytes"][1]
        else:
            limit = verify(name, (255, stock, b""), (255, out, b""))["limit_bytes"][1]
            allocation, line = re.search(rb"allocate (\d+) bytes\) in .+ on line (\d+)", out).groups()
            result[stage] = [limit, int(allocation), int(line)]
    return result


def check_growth(rows):
    values = {k: json.loads(v) for k, v in rows.items()}
    for stage, (used, high, held, reset) in values.items():
        require(used == high == held > 0 and reset == 0, f"peak tracking changed in {stage}")
        require(values[stage] == values["stock"], f"range allocation differs in {stage}")
    return values["stock"]


def investigate(phpc, cases):
    report = {}
    for name, sections in cases.items():
        flags = phpt.ini_flags(sections.get("INI", b""), allow_unlimited=True)
        source = sections["FILE"]
        rows = measure(phpc, name, source, flags, cache=True)
        for out in rows.values():
            phpt.check_expectation(sections, out, Path.cwd(), 60)
        if name == "017":
            counts = inventory(measure(phpc, name, INVENTORY, flags, cache=True))
            verify(name, (0, rows["stock"], b""), (0, rows["vm"], b""))
            for stage, out in rows.items():
                require(list(map(int, re.findall(rb"int\((\d+)\)", out)[:2])) == counts[stage],
                        f"inventory disagrees with 017 in {stage}")
            report["017_module_counts"] = counts
            continue
        report[name] = readings(name, rows)
        require(rows["stock"] == rows["loaded"], f"loading OPcache changed {name}")
        if name == PEAK:
            growth = measure(phpc, name, ALLOCATION, flags, cache=True)
            report["range_growth"] = check_growth(growth)
            continue
        # Keep the source length and diagnostic line unchanged while fixing the limit.
        headroom = 20 if name == LOWER else 40
        expr = f"memory_get_usage() + {headroom}*1024*1024".encode()
        fixed = (65 + headroom) << 20
        require(source.count(expr) == 1, "missing dynamic limit")
        control = source.replace(expr, str(fixed).encode().ljust(len(expr)))
        pair = measure(phpc, name, control, flags)
        observed = readings(name, pair)
        require(pair["stock"] == pair["vm"] and observed["stock"] == [fixed, *report[name]["stock"][1:]],
                f"fixed limit changed {name} diagnostic")
        report[name + "_fixed"] = observed["stock"]
        if name == LOWER:
            padding = len(cases[UPPER]["FILE"]) - len(source)
            padded = source.replace(b"<?php\n", b"<?php\n" + b" " * padding)
            report["padded_lower"] = readings(name, measure(phpc, name, padded, flags))
    for stage in ("stock", "vm"):
        expected = 128 if stage == "stock" else 0
        require(report["padded_lower"][stage][0] - report[LOWER][stage][0] == expected,
                f"unexpected source buffer cost in {stage}")
        require(report["padded_lower"][stage][0] + (20 << 20) == report[UPPER][stage][0],
                f"source padding did not account for the difference in {stage}")
    for mode, flags in (("default", []), ("gpc", ["-d", "variables_order=GPC"])):
        fields = measure(phpc, "identity", SERVER, flags)
        report["server_" + mode] = {k: json.loads(v) for k, v in fields.items()}
        require(fields["stock"] == fields["vm"], f"server entry fields differ in {mode} mode")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--php-src", type=Path, required=True)
    parser.add_argument("--phpc", type=Path, required=True)
    args = parser.parse_args()
    version = phpt.checked("version", phpt.PHP + ["-r", "echo PHP_VERSION;"], Path.cwd(), 10).decode()
    require(version in ("8.3.38", "8.4.29"), "expected PHP 8.3.38 or 8.4.29")
    binary = args.phpc.resolve(strict=True)
    root = args.php_src.resolve(strict=True)
    cases = {}
    for line in (HERE / "upstream.sha256").read_text().splitlines():
        digest, relative = line.split()
        path = root / relative
        if path.stem not in ("017", PEAK, LOWER, UPPER):
            continue
        require(path.resolve(strict=True) == path and path.is_relative_to(root), f"unexpected path {path}")
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"unreviewed test {path}")
        cases[path.stem] = phpt.parse(data, path)
    require(len(cases) == 4, "incomplete selection")
    print(json.dumps(dict(version=version, phpc_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                          results=investigate(binary, cases)), indent=2))


if __name__ == "__main__":
    main()
