"""Run registered full-SDK selections in isolated containers and publish one census."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "census"))
import evidence
from compare import require

VERSION = "8.4.29"
# Preserve strict failures. Permit only these reviewed exception shapes in CI.
DUMPS = {
    "ext/json/tests/json_decode_exceptions.phpt",
    "ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt",
    "ext/standard/tests/array/bug26458.phpt",
    "Zend/tests/closure_020.phpt",
    "Zend/tests/closure_026.phpt",
    "Zend/tests/closure_034.phpt",
    "Zend/tests/closure_035.phpt",
    "Zend/tests/named_params/backtrace.phpt",
}
PARSE_ERROR = "Zend/tests/type_declarations/typed_properties_025.phpt"
REJECTIONS = {
    # Zend objects and properties, reviewed in the zend-objects shard.
    "Zend/tests/ctor_promotion_abstract.phpt",
    "Zend/tests/ctor_promotion_additional_modifiers.phpt",
    "Zend/tests/ctor_promotion_callable_type.phpt",
    "Zend/tests/ctor_promotion_free_function.phpt",
    "Zend/tests/ctor_promotion_interface.phpt",
    "Zend/tests/ctor_promotion_not_a_ctor.phpt",
    "Zend/tests/ctor_promotion_null_default.phpt",
    "Zend/tests/ctor_promotion_repeated_prop.phpt",
    "Zend/tests/ctor_promotion_variadic.phpt",
    "Zend/tests/property_hooks/backed_invariant.phpt",
    "Zend/tests/property_hooks/get_by_ref_backed.phpt",
    "Zend/tests/property_hooks/set_by_ref.phpt",
    "Zend/tests/property_hooks/set_value_parameter_type_variance_001.phpt",
    "Zend/tests/property_hooks/set_value_parameter_type_variance_002.phpt",
    "Zend/tests/property_hooks/set_value_parameter_type_variance_005.phpt",
    "Zend/tests/property_hooks/set_variadic.phpt",
    "Zend/tests/readonly_classes/readonly_class_property3.phpt",
    "Zend/tests/readonly_props/promotion_error1.phpt",
    "Zend/tests/type_declarations/typed_properties_006.phpt",
    "Zend/tests/type_declarations/typed_properties_007.phpt",
    "Zend/tests/type_declarations/typed_properties_008.phpt",
    "Zend/tests/type_declarations/typed_properties_013.phpt",
    "Zend/tests/type_declarations/typed_properties_014.phpt",
    "Zend/tests/type_declarations/typed_properties_015.phpt",
    "Zend/tests/type_declarations/typed_properties_017.phpt",
    PARSE_ERROR,
    # Named arguments, unpacking and variadics.
    "Zend/tests/arg_unpack/positional_arg_after_unpack_error.phpt",
    "Zend/tests/named_params/attributes_duplicate_named_param.phpt",
    "Zend/tests/named_params/attributes_positional_after_named.phpt",
    "Zend/tests/named_params/positional_after_named.phpt",
    "Zend/tests/named_params/unpack_and_named_2.phpt",
    "Zend/tests/variadic/illegal_variadic_override_ref.phpt",
}


def accepted(row, outcome):
    if outcome == "pass":
        return True
    if (row.get("run"), row.get("vm"), row.get("embedded")) != ("PASS", "FAIL", "FAIL"):
        return False
    if row["test"] in DUMPS:
        return (outcome == "expectation_only"
                and row.get("stock_exit") == (255 if row["test"] == "Zend/tests/closure_020.phpt" else 0)
                and row.get("expectations") == {"vm": "MATCH", "embedded": "MATCH"})
    if row["test"] in REJECTIONS and row.get("pack_diagnostic") == "MATCH":
        # The driver records the pack comparison and only a preview for link.
        # Require matching previews here. Neither target executed.
        kind = "Parse" if row["test"] == PARSE_ERROR else "Fatal"
        pack, _, link = row["reason"].partition(" | ")
        return (outcome == "harness_error" and row.get("stock_exit") == 255
                and pack.startswith(rf"vm pack exit 255, stdout b'\n{kind} error: ")
                and pack.endswith(r"\n', stderr b''")
                and link == pack.replace("vm pack ", "embedded link ", 1))
    return False


def public_census(repo, revision, reports):
    require(reports.keys() == evidence.SELECTIONS.keys(), "missing or unknown selection")
    summary = evidence.census(VERSION, repo, revision, reports)
    require(summary["sdk"] == "phpc-8.4.29-linux-aarch64-v2", "wrong SDK target")
    # The importer already rejected conflicting rows. Attribute overlaps once
    # in registration order, independent of which container finished first.
    results = {}
    for name in evidence.SELECTIONS:
        for row in evidence.decode(reports[name])["results"]:
            path = row["test"]
            if path in results:
                continue
            outcome = evidence.classify(row)
            results[path] = dict(test=path, selection=name, outcome=outcome,
                                 unexpected=not accepted(row, outcome),
                                 **{mode: row.get(mode) for mode in evidence.MODES})
    failed = any(row["unexpected"] for row in results.values())
    return dict(summary, results=list(results.values()), status="regression" if failed else "ok")


def stage_cases(repo, dest):
    pins = evidence.inventory(repo, VERSION)
    manifests = evidence.reviewed_manifests(VERSION, pins, evidence.SELECTIONS)
    # Copy only registered, self-contained files. Never expose the checkout,
    # credentials or a writable host directory to the test process.
    for name, digest in {k: v for group in manifests.values() for k, v in group.items()}.items():
        source = repo / name
        require(source.resolve(strict=True) == source and source.is_file(), f"unsafe path: {name}")
        data = source.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"changed PHPT: {name}")
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o644)
    # A restrictive host umask must not block the unprivileged container.
    for path in dest.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
    return manifests


def run_selection(name, names, directory, revision):
    policy = evidence.SELECTIONS[name]
    print(f"{name}: {len(names)} reviewed paths", flush=True)
    command = [
        "docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--user", "65534:65534",
        "--tmpfs", "/tmp:exec,size=1g,mode=1777",
        "--mount", f"type=bind,source={directory},target=/cases,readonly",
        "-e", f"PHPC_COMPILER_REVISION={revision}", "phpc-census",
        "python3", "-B", "compatibility/phpt.py", "--php-src", "/cases",
        "--phpc", "/work/target/release/phpc", "--baseline", "sdk", "--embedded",
        "--jobs", str(policy.jobs[0]), "--timeout", str(policy.timeout), "--json", *names,
    ]
    proc = subprocess.run(command, stdout=subprocess.PIPE)
    require(proc.returncode in (0, 1), f"{name}: driver exit {proc.returncode}")
    counts = evidence.decode(proc.stdout)["summary"]
    require(proc.returncode == int(bool(counts["FAIL"] or not counts["PASS"])),
            f"{name}: inconsistent driver exit")
    print(name, counts, flush=True)
    return proc.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("php_src", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.unlink(missing_ok=True)
    repo = args.php_src.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp).resolve()
        manifests = stage_cases(repo, directory)
        directory.chmod(0o755)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {k: pool.submit(run_selection, k, names, directory, args.revision)
                    for k, names in manifests.items()}
            reports = {k: job.result() for k, job in jobs.items()}
    result = public_census(repo, args.revision, reports)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["counts"], result["verified_coverage"], result["tested_agreement"])
    for row in result["results"]:
        if row["unexpected"]:
            print("Unexpected:", row["test"], row["outcome"], file=sys.stderr)
    return int(result["status"] != "ok")


if __name__ == "__main__":
    sys.exit(main())
