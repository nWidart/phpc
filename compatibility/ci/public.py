"""Export a path-free view of a local PHPT report or offline gate."""
import argparse
import json
from pathlib import Path

from compare import validate


def fields(data, keys):
    return {k: data[k] for k in keys.split() if k in data}


def test_name(name):
    if Path(name).is_absolute() or ".." in Path(name).parts or "\\" in name:
        raise ValueError("expected a relative PHPT name")
    return name


def project(report):
    # Raw diagnostics, XFAIL text and process environments can contain arbitrary
    # program data. Do not copy them into the PR artifact, even for controls.
    if "suites" in report:
        gate = fields(report, "status minor checks")
        gate["environment"] = fields(report.get("environment", {}), "version system machine")
        gate["suites"] = {}
        for name, result in report["suites"].items():
            suite = fields(result, "summary verdicts modes pack_diagnostics phpc_sha256")
            suite["regressions"] = [dict(test=test_name(row["test"]), kind=row["kind"])
                                    for row in result["regressions"]]
            gate["suites"][name] = suite
        if "error" in report:
            gate["error"] = "See the compatibility job log for the setup failure."
        return gate

    rows = validate(report)
    public = fields(report, "version compiler_revision phpc_sha256 baseline local files auto_extensions "
                    "runtime_includes jobs timeout allow_unlimited_memory allow_large_memory resource_heavy "
                    "zend_test_sha256 intl_sha256 opcache_sha256 summary modes verdicts pack_diagnostics")
    runtime_keys = ("version machine os int_size debug zts php_sha256 php_config_sha256 "
                    "opcache_sha256 modules libraries")
    if "runtime" in report:
        public["runtime"] = fields(report["runtime"], runtime_keys)
    if "sdk" in report:
        public["sdk"] = fields(report["sdk"], "version libphpc_sha256 registry_sha256 producer_sha256")
        public["sdk"]["runtime"] = fields(report["sdk"]["runtime"], runtime_keys)
    public["results"] = []
    for name, row in rows.items():
        case = fields(row, "sha256 source_sha256 status verdict stock_exit run vm embedded "
                      "expectations stock_expectation pack_diagnostic selected_extensions zend_test intl opcache")
        case["test"] = test_name(name)
        if "fixtures" in row:
            case["fixture_hashes"] = sorted(row["fixtures"].values())
        public["results"].append(case)
    return public


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    try:
        report = json.loads(parser.parse_args().report.read_bytes())
        print(json.dumps(project(report), indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
