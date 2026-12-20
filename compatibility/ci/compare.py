"""Compare two PHPT JSON reports without executing their tests."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verdicts import totals, verdict


STATUSES = ("PASS", "FAIL", "SKIP", "UNSUPPORTED")
MODES = ("run", "vm")
MODULES = ("zend_test", "opcache", "intl")
DIGEST = re.compile("[0-9a-f]{64}")
# The driver reports process failures at stage boundaries. A PHP program
# printing "signal 9" or deliberately returning 137 is not a killed process.
PROCESS_FAILURE = re.compile(
    r"(?:^| \| )(?:(?:run|vm|embedded) )?(stock|SKIPIF|CLEAN|EXPECTF|EXPECTREGEX|run|pack|exec|link|embedded) "
    r"(signal (\d+), stderr|timed out after )"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value)


def validate_runtime(info):
    require(isinstance(info, dict), "missing runtime fingerprint")
    for key in ("version", "os", "machine"):
        require(isinstance(info.get(key), str) and info[key].strip(), f"invalid runtime {key}")
    for key in ("php_sha256", "php_config_sha256", "opcache_sha256"):
        require(digest(info.get(key)), f"invalid runtime {key}")
    require(type(info.get("int_size")) is int and info["int_size"] in (4, 8)
            and all(type(info.get(k)) is bool for k in ("zts", "debug")), "invalid PHP build")
    libraries = info.get("libraries")
    require(isinstance(libraries, dict) and {"pcre", "timezone"} <= libraries.keys()
            and all(isinstance(v, str) and v for v in libraries.values()), "invalid library versions")
    modules = info.get("modules")
    require(isinstance(modules, dict) and "core" in modules
            and all(k and k == k.lower() and (v is None or isinstance(v, str) and v)
                    for k, v in modules.items()), "invalid PHP modules")


def validate_fingerprints(report, embedded):
    revision = report.get("compiler_revision")
    require(revision is None or isinstance(revision, str) and re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", revision),
            "invalid compiler revision")
    # Older reports can still be compared with each other.
    if "runtime" not in report:
        require("sdk" not in report and "baseline" not in report, "missing stock runtime")
        return
    for key in ("auto_extensions", "verdicts", "compiler_revision"):
        require(key in report, f"missing {key}")
    require(report.get("baseline") == "host" or embedded and report.get("baseline") == "sdk",
            "invalid runtime baseline")
    runtime = report["runtime"]
    validate_runtime(runtime)
    require(runtime["version"] == report["version"], "inconsistent stock PHP")
    require(("sdk" in report) == embedded, "inconsistent SDK fingerprint")
    if embedded:
        sdk = report["sdk"]
        require(isinstance(sdk, dict) and isinstance(sdk.get("version"), str)
                and sdk["version"].strip() and digest(sdk.get("libphpc_sha256")), "invalid SDK")
        validate_runtime(sdk.get("runtime"))
        if report["baseline"] == "sdk":
            require(runtime == sdk["runtime"], "inconsistent SDK baseline")
        if sdk["version"] == "phpc-8.4.29-arm64-v1":
            require(not report.get("auto_extensions"), "automatic selection requires v2 SDK")
        else:
            require(digest(sdk.get("registry_sha256")) and digest(sdk.get("producer_sha256")),
                    "invalid SDK registry or producer")


def validate_selection(report, row):
    auto = report.get("auto_extensions") and "sdk" in report
    if "selected_extensions" in row:
        names = row["selected_extensions"]
        require(auto and "embedded" in row and isinstance(names, list) and names
                and all(isinstance(n, str) and n != "core" and n in report["sdk"]["runtime"]["modules"]
                        for n in names)
                and names == sorted(set(names)), f"{row['test']}: invalid extension selection")
    elif auto and (row.get("embedded") == "PASS" or "embedded" in row.get("expectations", {})):
        raise ValueError(f"{row['test']}: missing extension selection")


def validate_verdict(row, modes):
    name = row["test"]
    checks = row.get("expectations", {})
    require(isinstance(checks, dict), f"{name}: invalid expectations")
    for mode, match in checks.items():
        require(mode in modes and row.get(mode) == "FAIL" and match in ("MATCH", "DIFFER")
                and "xfail" not in row and not (mode == "vm" and "pack_diagnostic" in row)
                and not (mode == "embedded" and "link_diagnostic" in row)
                and any(part.startswith(f"{mode} stdout byte ") for part in row["reason"].split(" | ")),
                f"{name}: unexpected {mode} expectation")
    if "xfail" in row or "stock_expectation" in row:
        require("stock_exit" in row and isinstance(row.get("xfail"), str) and row["xfail"].strip()
                and row.get("stock_expectation") in ("MATCH", "DIFFER"),
                f"{name}: invalid XFAIL evidence")
    require(row.get("verdict") == verdict(row), f"{name}: inconsistent verdict")


def validate_transcripts(report, row, modes):
    """Check the shape of optional complete-transcript digests.

    A digest exists for each stage the driver executed. A strict mode pass
    always executed, so it must carry one. A failure before execution, such
    as a timeout or a refused pack, leaves none.
    """
    name = row["test"]
    # The driver records a trace digest beside each transcript digest, only for
    # the reviewed truncated traces. The census binds them to those paths.
    traces = row.get("traces")
    require("traces" not in row or isinstance(traces, dict) and isinstance(row.get("transcripts"), dict)
            and list(traces) == list(row["transcripts"]) and all(map(digest, traces.values())),
            f"{name}: invalid trace digests")
    if not report.get("transcript_digests"):
        require("transcripts" not in row, f"{name}: unexpected transcript digests")
        return
    if "stock_exit" not in row:
        # Stock ran but failed its expectation, so no mode ran after it.
        if "transcripts" in row:
            evidence = row["transcripts"]
            require(isinstance(evidence, dict) and list(evidence) == ["stock"]
                    and digest(evidence["stock"]),
                    f"{name}: transcript digests without a stock comparison")
        return
    digests = row.get("transcripts")
    require(isinstance(digests, dict) and "stock" in digests
            and set(digests) <= {"stock", *modes} and all(map(digest, digests.values()))
            and all(mode in digests for mode in modes if row.get(mode) == "PASS")
            and ("vm" not in digests or "pack_diagnostic" not in row)
            and ("embedded" not in digests or "link_diagnostic" not in row),
            f"{name}: invalid transcript digests")


def validate(report):
    """Check the driver's denominator and case invariants before comparing."""
    require(isinstance(report, dict), "expected a report")
    for key in ("php", "version", "phpc", "root"):
        require(isinstance(report.get(key), str) and report[key], f"invalid {key}")
    require(digest(report.get("phpc_sha256")), "invalid compiler hash")
    for module in MODULES:
        key = module + "_sha256"
        if module in report or key in report:
            require(isinstance(report.get(module), str) and Path(report[module]).is_absolute()
                    and digest(report.get(key)), f"invalid {module} identity")
    require(type(report.get("allow_large_memory", False)) is bool, "invalid large memory policy")
    require(report.get("transcript_digests", True) is True, "invalid transcript digest policy")
    resource_keys = {"RUN_RESOURCE_HEAVY_TESTS", "USE_ZEND_ALLOC"}
    resource_env = report.get("resource_env", {})
    require(isinstance(resource_env, dict) and resource_env.keys() <= resource_keys
            and all(isinstance(value, str) for value in resource_env.values()), "invalid resource environment")
    for key in ("local", "files", "allow_unlimited_memory"):
        require(type(report.get(key)) is bool, f"invalid {key}")
    require(not (report["local"] and report["files"]), "conflicting modes")
    require(isinstance(report.get("modes"), dict), "invalid modes")
    embedded = "embedded" in report["modes"]
    modes = (*MODES, "embedded") if embedded else MODES
    require(type(report.get("auto_extensions", False)) is bool, "invalid extension policy")
    require(embedded or not report.get("auto_extensions"), "automatic extensions require embedded mode")
    if embedded:
        require(not (report["local"] or report["files"] or any(m in report for m in MODULES)),
                "incompatible embedded configuration")
    require(isinstance(report.get("environment", {}), dict), "invalid environment")
    validate_fingerprints(report, embedded)
    if "runtime_includes" in report:
        require(report["runtime_includes"] is True and (report["local"] or report["files"]),
                "runtime includes need a physical tree")
    timeout = report.get("timeout")
    require(type(timeout) in (float, int) and math.isfinite(timeout) and timeout > 0,
            "invalid timeout")
    require(type(report.get("jobs")) is int and report["jobs"] > 0, "invalid jobs")
    if "resource_heavy" in report:
        require(report["resource_heavy"] is True and not embedded and report["jobs"] == 1
                and resource_env == dict.fromkeys(resource_keys, "1"), "invalid resource-heavy profile")
    rows = report.get("results")
    require(isinstance(rows, list) and rows, "empty or missing results")
    cases = {}
    for row in rows:
        require(isinstance(row, dict), "invalid result")
        name = row.get("test")
        require(isinstance(name, str) and name.endswith(".phpt") and name not in cases,
                f"invalid or duplicate test {name}")
        cases[name] = row
        require(digest(row.get("sha256")), f"{name}: invalid test hash")
        fixtures = row.get("fixtures", {})
        require(isinstance(fixtures, dict) and all(map(digest, fixtures.values())),
                f"{name}: invalid fixture hashes")
        if "source_sha256" in row:
            require(digest(row["source_sha256"]), f"{name}: invalid source hash")
        for module in MODULES:
            if module in row:
                require(row[module] is True and module in report,
                        f"{name}: unexpected {module} selection")
        status = row.get("status")
        require(status in STATUSES, f"{name}: invalid status")
        if status != "PASS":
            require(isinstance(row.get("reason"), str) and row["reason"], f"{name}: missing reason")
        require(embedded or "embedded" not in row, f"{name}: unexpected embedded result")
        if any(key in row for key in (*modes, "stock_exit", "pack_diagnostic", "link_diagnostic")):
            require(type(row.get("stock_exit")) is int and 0 <= row["stock_exit"] <= 255
                    and all(row.get(mode) in ("PASS", "FAIL") for mode in modes),
                    f"{name}: incomplete comparison")
            expected = "PASS" if "xfail" not in row and all(row[m] == "PASS" for m in modes) else "FAIL"
            require(status == expected, f"{name}: inconsistent execution status")
            if "pack_diagnostic" in row:
                require(row["vm"] == "FAIL" and row["pack_diagnostic"] in ("MATCH", "DIFFER")
                        and (row["pack_diagnostic"] != "MATCH" or row["stock_exit"] == 255),
                        f"{name}: inconsistent diagnostic")
            if "link_diagnostic" in row:
                # A refused link never executed, so it can only be an embedded failure.
                require(embedded and row["embedded"] == "FAIL" and row["link_diagnostic"] in ("MATCH", "DIFFER")
                        and (row["link_diagnostic"] != "MATCH" or row["stock_exit"] == 255),
                        f"{name}: inconsistent link diagnostic")
        else:
            require(status != "PASS", f"{name}: no execution")
        if "verdicts" in report:
            validate_verdict(row, modes)
        else:
            require(not ({"verdict", "expectations", "xfail", "stock_expectation"} & row.keys()),
                    f"{name}: missing verdict totals")
        validate_selection(report, row)
        validate_transcripts(report, row, modes)
    if "verdicts" in report:
        require(report["verdicts"] == totals(rows), "inconsistent verdict totals")
    counts = Counter(row["status"] for row in rows)
    require(report.get("summary") == dict(selected=len(rows), **{s: counts[s] for s in STATUSES}),
            "inconsistent summary")
    for key, fields, states in (("modes", modes, ("PASS", "FAIL")),
                                ("pack_diagnostics", ("pack_diagnostic",), ("MATCH", "DIFFER"))):
        observed = {field: {s: sum(r.get(field) == s for r in rows) for s in states}
                    for field in fields}
        require(report.get(key) == (observed if key == "modes" else observed["pack_diagnostic"]),
                f"inconsistent {key}")
    return cases


def hazards(row):
    if row["status"] != "FAIL":
        return
    for match in PROCESS_FAILURE.finditer(row["reason"]):
        stage, _, number = match.groups()
        if number:
            yield {"kind": "signal", "stage": stage, "signal": int(number)}
        else:
            yield {"kind": "timeout", "stage": stage}
    # phpc run can outlive a signalled PHP child. php_exit then writes a
    # diagnostic and returns 128 + signal, which alone is ambiguous.
    for part in row["reason"].split(" | "):
        if part.startswith(("run ", "vm ")) and "stderr byte " in part:
            marker = re.search(r"phpc: PHP terminated by signal (\d+)", part.rsplit(", got ", 1)[-1])
            if marker:
                yield {"kind": "signal", "stage": part.split()[0], "signal": int(marker[1])}


def fingerprint_changes(before, after, prefix):
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            field = f"{prefix}.{key}"
            if key not in before or key not in after:
                yield field
            else:
                yield from fingerprint_changes(before[key], after[key], field)
    elif before != after:
        yield prefix


def compare(before, after):
    old, new = validate(before), validate(after)
    changed = [key for key in ("version", "local", "files", "timeout", "jobs",
                               "allow_unlimited_memory", "allow_large_memory",
                               "zend_test_sha256", "opcache_sha256", "intl_sha256",
                               "runtime_includes", "baseline",
                               "resource_env", "resource_heavy")
               if before.get(key) != after.get(key)]
    if "runtime" in before and "runtime" in after:
        # Relocation alone does not affect a fingerprinted PHP installation.
        def environment(report):
            if "environment" in report:
                return {k: v for k, v in report["environment"].items() if k not in ("php", "php_config")}
        if environment(before) != environment(after):
            changed.append("environment")
    else:
        changed.extend(k for k in ("php", "environment") if before.get(k) != after.get(k))
    for key in ("runtime", "sdk"):
        changed.extend(fingerprint_changes(before.get(key), after.get(key), key))
    if before["modes"].keys() != after["modes"].keys():
        changed.append("modes")
    if before.get("auto_extensions", False) != after.get("auto_extensions", False):
        changed.append("auto_extensions")
    for name in sorted(old.keys() & new.keys()):
        # A failed link has no registry. Preserve the loss of an execution
        # as a regression rather than discarding it as a different profile.
        if ("selected_extensions" in old[name] and "selected_extensions" in new[name]
                and old[name]["selected_extensions"] != new[name]["selected_extensions"]):
            changed.append(f"{name}: selected_extensions")
        for key in ("sha256", "fixtures", "source_sha256", *MODULES):
            if old[name].get(key) != new[name].get(key):
                changed.append(f"{name}: {key}")
    if changed:
        return {"status": "incomparable", "changed": changed}

    regressions = []
    for name in sorted(old.keys() | new.keys()):
        previous, current = old.get(name, {}), new.get(name, {})
        issues = []
        if not current:
            issues.append({"kind": "dropped"})
        else:
            issues.extend(hazards(current))
            if current["status"] != previous.get("status") and current["status"] != "PASS":
                issues.append({"kind": current["status"].lower()})
            if "stock_exit" in previous and previous["stock_exit"] != current.get("stock_exit"):
                issues.append({"kind": "stock_exit"})
            for mode in before["modes"]:
                if previous.get(mode) == "PASS" and current.get(mode) != "PASS":
                    issues.append({"kind": mode})
            if (previous.get("pack_diagnostic") == "MATCH" and current.get("vm") != "PASS"
                    and current.get("pack_diagnostic") != "MATCH"):
                issues.append({"kind": "diagnostic"})
            for mode, check in previous.get("expectations", {}).items():
                if (check == "MATCH" and current.get(mode) != "PASS"
                        and current.get("expectations", {}).get(mode) != "MATCH"):
                    issues.append({"kind": "expectation", "mode": mode})
            if previous.get("verdict") == "XFAIL" and current.get("verdict") != "XFAIL":
                issues.append({"kind": "xfail"})
        if issues:
            regressions.append({"test": name, "issues": issues, "before": previous, "after": current})
    return {"status": "regression" if regressions else "ok", "regressions": regressions,
            "added": sorted(new.keys() - old.keys()),
            "before": before["summary"], "after": after["summary"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        result = compare(json.loads(args.baseline.read_text()), json.loads(args.candidate.read_text()))
    except (OSError, ValueError, OverflowError) as exc:
        result = {"status": "invalid", "error": str(exc)}
    print(json.dumps(result, indent=2))
    return {"ok": 0, "regression": 1}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
