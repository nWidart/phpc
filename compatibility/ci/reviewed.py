"""Run registered full-SDK selections in isolated containers and publish one census."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "census"))
import evidence
from compare import require
from reviewed_diagnostics import COMPILE_ERRORS

VERSION = "8.4.29"
# Preserve strict failures. Permit only these reviewed exception shapes in CI.
PATH_DUMPS = {
    "tests/classes/constants_basic_001.phpt": 255,
    "ext/reflection/tests/ReflectionFunction_getFileName.002.phpt": 0,
}
# The first differing byte starts a 100-byte window. These dumps include
# a second printed length, sometimes cut immediately after its digits.
CLOSURE_FILES = {
    "Zend/tests/call_user_func_003.phpt",
    "Zend/tests/closure_066.phpt",
}
CLOSURE_SUFFIXES = {
    "Zend/tests/call_user_func_003.phpt": ":3}",
    "Zend/tests/closure_066.phpt": ":2}",
    "Zend/tests/type_declarations/callable_001.phpt": ":10}",
    "Zend/tests/generators/generator_closure_collection.phpt": ":3}",
}
# Virtual byte count and start of the dumped value. A method description
# can extend past the driver's 100-byte window after the first difference.
VALUE_DUMPS = {
    "Zend/tests/call_user_func_003.phpt": (44, "{closure:"),
    "Zend/tests/closure_066.phpt": (37, "{closure:"),
    "ext/json/tests/json_encode_exceptions.phpt": (36, ""),
    "Zend/tests/return_types/011.phpt": (17, ""),
    "Zend/tests/return_types/012.phpt": (17, ""),
    "Zend/tests/type_declarations/callable_001.phpt": (39, "{closure:"),
    "Zend/tests/generators/generator_closure_collection.phpt": (54, "{closure:"),
    "ext/reflection/tests/ReflectionMethod_basic4.phpt": (37, ""),
    "ext/reflection/tests/ReflectionObject_FileInfo_basic.phpt": (45, ""),
    "ext/reflection/tests/ReflectionMethod_basic2.phpt": (
        111, "Method [ <user, inherits TestClass> public method foo ]"),
    "ext/reflection/tests/ReflectionMethod_tentative_return_type.phpt": (
        351, "Method [ <user, overwrites DateTimeZone, prototype DateTimeZone> static public method"),
}
DUMPS = {
    **dict.fromkeys(VALUE_DUMPS, 0),
    "Zend/tests/type_declarations/callable_001.phpt": 255,
    "ext/json/tests/json_decode_exceptions.phpt": 0,
    "ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt": 0,
    "ext/standard/tests/array/bug26458.phpt": 0,
    "Zend/tests/closure_020.phpt": 255,
    "Zend/tests/closure_026.phpt": 0,
    "Zend/tests/closure_034.phpt": 0,
    "Zend/tests/closure_035.phpt": 0,
    "Zend/tests/named_params/backtrace.phpt": 0,
    **PATH_DUMPS,
}
PARSE_ERRORS = {
    "Zend/tests/attributes/019_variable_attribute_name.phpt",
    "Zend/tests/type_declarations/typed_properties_025.phpt",
    "tests/classes/constants_error_006.phpt",
    "tests/classes/constants_error_007.phpt",
} | {path for path, (kind, _, _) in COMPILE_ERRORS.items() if kind == "Parse"}
ZEND_REJECTIONS = {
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
    "Zend/tests/type_declarations/typed_properties_025.phpt",
    # Named arguments, unpacking and variadics.
    "Zend/tests/arg_unpack/positional_arg_after_unpack_error.phpt",
    "Zend/tests/named_params/attributes_duplicate_named_param.phpt",
    "Zend/tests/named_params/attributes_positional_after_named.phpt",
    "Zend/tests/named_params/positional_after_named.phpt",
    "Zend/tests/named_params/unpack_and_named_2.phpt",
    "Zend/tests/variadic/illegal_variadic_override_ref.phpt",
}
# Also check the source location for the class and BCMath diagnostics.
REJECTION_LINES = {
    "tests/classes/abstract_derived.phpt": 6,
    "tests/classes/abstract_final.phpt": 4,
    "tests/classes/abstract_not_declared.phpt": 3,
    "tests/classes/abstract_redeclare.phpt": 9,
    "tests/classes/class_final.phpt": 11,
    "tests/classes/clone_005.phpt": 11,
    "tests/classes/constants_error_001.phpt": 5,
    "tests/classes/constants_error_005.phpt": 4,
    "tests/classes/constants_error_006.phpt": 8,
    "tests/classes/constants_error_007.phpt": 8,
    "tests/classes/constants_visibility_005.phpt": 3,
    "tests/classes/constants_visibility_006.phpt": 3,
    "tests/classes/constants_visibility_error_003.phpt": 7,
    "tests/classes/constants_visibility_error_004.phpt": 7,
    "tests/classes/final_abstract.phpt": 4,
    "tests/classes/final_ctor1.phpt": 16,
    "tests/classes/final_private_ctor.phpt": 11,
    "tests/classes/final_redeclare.phpt": 12,
    "tests/classes/inheritance_003.phpt": 10,
    "tests/classes/inheritance_004.phpt": 10,
    "tests/classes/interface_and_extends.phpt": 8,
    "tests/classes/interface_constant_inheritance_006.phpt": 3,
    "tests/classes/interface_constant_inheritance_007.phpt": 3,
    "tests/classes/interface_member.phpt": 4,
    "tests/classes/interface_method.phpt": 4,
    "tests/classes/interface_method_final.phpt": 4,
    "tests/classes/interface_method_private.phpt": 4,
    "tests/classes/method_override_optional_arg_001.phpt": 16,
    "tests/classes/method_override_optional_arg_002.phpt": 8,
    "tests/classes/visibility_000a.phpt": 22,
    "tests/classes/visibility_000b.phpt": 22,
    "tests/classes/visibility_001a.phpt": 22,
    "tests/classes/visibility_001b.phpt": 22,
    "tests/classes/visibility_002a.phpt": 22,
    "tests/classes/visibility_002b.phpt": 22,
    "tests/classes/visibility_003b.phpt": 22,
    "ext/bcmath/tests/number/class_extends_error.phpt": 3,
}
# These diagnostics fit in both previews on the Linux runner.
DIAGNOSTICS = {
    "ext/xml/tests/bug78563_final.phpt": (
        3, 'Class Dummy cannot extend final class XMLParser'),
    "Zend/tests/attributes/008_wrong_attribution.phpt": (
        4, 'Attribute "Attribute" cannot target function (allowed targets: class)'),
    "Zend/tests/attributes/010_unsupported_const_expression.phpt": (
        4, 'Constant expression contains invalid operations'),
    "Zend/tests/attributes/018_fatal_error_in_argument.phpt": (
        4, 'Dynamic class names are not allowed in compile-time class constant references'),
    "Zend/tests/attributes/019_variable_attribute_name.phpt": (
        3, 'syntax error, unexpected variable "$x"'),
    "Zend/tests/attributes/024_internal_target_validation.phpt": (
        4, 'Attribute "Attribute" cannot target function (allowed targets: class)'),
    "Zend/tests/attributes/025_internal_repeatable_validation.phpt": (
        5, 'Attribute "Attribute" must not be repeated'),
    "Zend/tests/attributes/026_unpack_in_args.phpt": (
        4, 'Cannot use unpacking in attribute argument list'),
    "Zend/tests/enum/backed-int-case-without-value.phpt": (
        4, 'Case Bar of backed enum Foo must have a value'),
    "Zend/tests/enum/backed-int-const-invalid-expr.phpt": (
        4, 'Constant expression contains invalid operations'),
    "Zend/tests/enum/backed-invalid.phpt": (
        3, 'Enum backing type must be int or string, Bar given'),
    "Zend/tests/enum/backed-type-no-union.phpt": (
        3, 'Enum backing type must be int or string, string|int given'),
    "Zend/tests/enum/case-in-class.phpt": (
        4, 'Case can only be used in enums'),
    "Zend/tests/enum/no-name-property.phpt": (
        4, 'Enum Foo cannot include properties'),
    "Zend/tests/enum/no-properties.phpt": (
        4, 'Enum Foo cannot include properties'),
    "Zend/tests/enum/no-static-properties.phpt": (
        4, 'Enum Foo cannot include properties'),
    "Zend/tests/enum/no-unsed-value.phpt": (
        7, 'Cannot use temporary expression in write context'),
    "Zend/tests/enum/no-value-property.phpt": (
        4, 'Enum Foo cannot include properties'),
    "Zend/tests/enum/non-backed-enum-with-expr-value.phpt": (
        4, 'Case Bar of non-backed enum Foo must not have a value'),
    "Zend/tests/enum/non-backed-enum-with-int-value.phpt": (
        4, 'Case Bar of non-backed enum Foo must not have a value'),
    "Zend/tests/enum/non-backed-enum-with-invalid-value.phpt": (
        4, 'Case Bar of non-backed enum Foo must not have a value'),
    "Zend/tests/enum/non-backed-enum-with-string-value.phpt": (
        4, 'Case Bar of non-backed enum Foo must not have a value'),
    "Zend/tests/catch_static.phpt": (
        8, 'Bad class name in the catch statement'),
    "Zend/tests/this_in_catch.phpt": (
        6, 'Cannot re-assign $this'),
    "Zend/tests/try/finally_goto_001.phpt": (
        3, 'jump into a finally block is disallowed'),
    "Zend/tests/try/finally_goto_002.phpt": (
        4, 'jump into a finally block is disallowed'),
    "Zend/tests/try/finally_goto_004.phpt": (
        7, 'jump into a finally block is disallowed'),
    "Zend/tests/try/try_finally_004.phpt": (
        3, 'Cannot use try without catch or finally'),
    "Zend/tests/try/try_finally_005.phpt": (
        5, 'jump out of a finally block is disallowed'),
    "Zend/tests/try/try_finally_007.phpt": (
        8, 'jump out of a finally block is disallowed'),
    "Zend/tests/try/try_finally_008.phpt": (
        7, 'jump out of a finally block is disallowed'),
    "Zend/tests/try/try_finally_009.phpt": (
        11, 'jump out of a finally block is disallowed'),
    "Zend/tests/try/try_finally_011.phpt": (
        4, "'break' not in the 'loop' or 'switch' context"),
    "Zend/tests/generators/errors/generator_extend_error.phpt": (
        3, 'Class ExtendedGenerator cannot extend final class Generator'),
    "Zend/tests/generators/errors/yield_outside_function_error.phpt": (
        3, 'The "yield" expression can only be used inside a function'),
    "Zend/tests/generators/yield_from_by_reference.phpt": (
        4, 'Cannot use "yield from" inside a by-reference generator'),
    **{path: (line, message) for path, (_, line, message) in COMPILE_ERRORS.items()},
}

# A prior declaration or warning includes the same staged filename twice.
MULTI_LOCATION = {
    "Zend/tests/function_redecl.phpt": (
        '\nFatal error: Cannot redeclare function f() (previously declared in <entry>:2) in <entry> on line 3\n'),
    "Zend/tests/magic_methods_008.phpt": (
        '\nWarning: The magic method a::__set() must have public visibility in <entry> on '
        'line 8\n\nFatal error: Access level to a::__set() must be public (as in class b) '
        'in <entry> on line 8\n'),
}
# Stock runs this valid PHP script. Both source-free targets refuse its
# trailing payload by policy. This is a coverage gap, not a PHP diagnostic.
HALT_PAYLOAD = "Zend/tests/ns_080.phpt"
REJECTIONS = (ZEND_REJECTIONS | REJECTION_LINES.keys() | DIAGNOSTICS.keys()
              | MULTI_LOCATION.keys() | {HALT_PAYLOAD})


# tempfile.TemporaryDirectory(prefix="phpt-") in the Linux container.
WORK = r"/tmp/phpt-[a-z0-9_]{8}/work/"


def value_length_difference(reason, path):
    vm, _, embedded = reason.partition(" | ")
    if embedded != vm.replace("vm ", "embedded ", 1):
        return False
    header, _, previews = vm.partition(", stock ")
    stock, _, candidate = previews.partition(", got ")
    if not re.fullmatch(r"vm stdout byte [0-9]+", header):
        return False
    virtual, prefix = VALUE_DUMPS[path]
    entry = Path(path).with_suffix(".php")
    root = f"/tmp/phpt-abcdefgh/work/{entry.parent}"
    physical = virtual + len(root) - len("/__phpc__")
    marker = f'string({physical}) "{prefix}'
    if marker not in stock:
        return False
    if not prefix.startswith("Method "):
        suffix = CLOSURE_SUFFIXES.get(path, "")
        value = re.escape(marker) + WORK + re.escape(f'{entry}{suffix}"')
        if not re.search(value, stock):
            return False
    expected = stock.replace(f"string({physical})", f"string({virtual})", 1)
    if path in CLOSURE_FILES:
        length = len(f"/__phpc__/{entry.name}")
        filename = rf'["file"]=>\n  string({len(root) + 1 + len(entry.name)}'
        if filename not in stock:
            return False
        expected = expected.replace(filename, rf'["file"]=>\n  string({length}', 1)
    return candidate == expected


def path_length_difference(reason, path):
    # Both Linux previews fit the first filename. The driver translates the
    # virtual root but leaves var_dump's printed byte count intact.
    vm, _, embedded = reason.partition(" | ")
    if embedded != vm.replace("vm ", "embedded ", 1):
        return False
    _, _, previews = vm.partition(", stock ")
    stock, _, candidate = previews.partition(", got ")
    match = re.search(r'string\((\d+)\) "(/[^"]+)"', stock)
    entry = Path(path).with_suffix(".php")
    if not match or not match[2].endswith(f"/work/{entry}") or match[1] != str(len(match[2].encode())):
        return False
    length = len(f"/__phpc__/{entry.name}".encode())
    return (match[1] != str(length)
            and candidate == stock.replace(f"string({match[1]})", f"string({length})"))


def accepted(row, outcome):
    if outcome == "pass":
        return True
    if (row.get("run"), row.get("vm"), row.get("embedded")) != ("PASS", "FAIL", "FAIL"):
        return False
    path = row["test"]
    if path in DUMPS:
        return (outcome == "expectation_only"
                and row.get("stock_exit") == DUMPS[path]
                and row.get("expectations") == {"vm": "MATCH", "embedded": "MATCH"}
                and (path not in VALUE_DUMPS or value_length_difference(row["reason"], path))
                and (path not in PATH_DUMPS or path_length_difference(row["reason"], path)))
    if path == HALT_PAYLOAD:
        refusal = r"exit 1, stdout b'', stderr b'phpc: cannot pack __halt_compiler() payloads\n'"
        return (outcome == "harness_error" and row.get("stock_exit") == 0
                and "pack_diagnostic" not in row
                and row["reason"] == f"vm pack {refusal} | embedded link {refusal}")
    if path in REJECTIONS and row.get("pack_diagnostic") == "MATCH":
        # The driver records the pack comparison and only a preview for link.
        # Require matching previews here. Neither target executed.
        kind = "Parse" if path in PARSE_ERRORS else "Fatal"
        if path in MULTI_LOCATION:
            pack, _, link = row["reason"].partition(" | ")
            root = re.search(WORK, pack)
            if not root:
                return False
            entry = root[0] + str(Path(path).with_suffix(".php"))
            output = MULTI_LOCATION[path].replace("<entry>", entry).encode()
            return (outcome == "harness_error" and row.get("stock_exit") == 255
                    and pack == f"vm pack exit 255, stdout {output!r}, stderr b''"
                    and link == pack.replace("vm pack ", "embedded link ", 1))
        if path in DIAGNOSTICS:
            line, message = DIAGNOSTICS[path]
            entry = Path(path).with_suffix(".php")
            # Format the exact bytes like the driver, including double quotes
            # around the diagnostic containing literal apostrophes.
            output = f"\n{kind} error: {message} in ROOT{entry} on line {line}\n".encode()
            expected = re.escape(f"exit 255, stdout {output!r}, stderr b''").replace("ROOT", WORK)
            pack, _, link = row["reason"].partition(" | ")
            return (outcome == "harness_error" and row.get("stock_exit") == 255
                    and re.fullmatch("vm pack " + expected, pack) is not None
                    and link == pack.replace("vm pack ", "embedded link ", 1))
        if path in REJECTION_LINES:
            suffix = rf"/{Path(path).with_suffix('.php')} on line {REJECTION_LINES[path]}\n', stderr b''"
            if not row["reason"].endswith(suffix):
                return False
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


def run_selections(manifests, directory, revision):
    # Start larger selections first so a long tail does not strand a worker.
    # Preserve registration order for evidence and ownership of shared paths.
    order = sorted(manifests, key=lambda name: len(manifests[name]), reverse=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {name: pool.submit(run_selection, name, manifests[name], directory, revision)
                for name in order}
        return {name: jobs[name].result() for name in manifests}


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
        reports = run_selections(manifests, directory, args.revision)
    result = public_census(repo, args.revision, reports)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["counts"], result["verified_coverage"], result["tested_agreement"])
    for row in result["results"]:
        if row["unexpected"]:
            print("Unexpected:", row["test"], row["outcome"], file=sys.stderr)
    return int(result["status"] != "ok")


if __name__ == "__main__":
    sys.exit(main())
