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
from reviewed_diagnostics import COMPILE_ERRORS, THIRTY_PERCENT_ERRORS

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
# Expectation-only cases in the 30% selections. Each prints the staged path or
# a value containing it, such as a closure name, with its byte count or a
# truncated trace argument. Stock and both targets meet the EXPECTF pattern
# but print different lengths. VM and embedded must report the same preview.
PATH_LENGTH_DUMPS = {
    "Zend/tests/ErrorException_construct.phpt": 0,
    "Zend/tests/bug29896.phpt": 0,
    "Zend/tests/bug60738.phpt": 0,
    "Zend/tests/bug60738_variation.phpt": 255,
    "Zend/tests/bug61767.phpt": 255,
    "Zend/tests/bug64960.phpt": 255,
    "Zend/tests/call_user_func_005.phpt": 0,
    "Zend/tests/closure_065.phpt": 0,
    "Zend/tests/function_arguments/sensitive_parameter.phpt": 0,
    "Zend/tests/function_arguments/sensitive_parameter_arrow_function.phpt": 0,
    "Zend/tests/function_arguments/sensitive_parameter_closure.phpt": 0,
    "Zend/tests/function_arguments/sensitive_parameter_extra_arguments.phpt": 0,
    "Zend/tests/function_arguments/sensitive_parameter_multiple_arguments.phpt": 0,
    "Zend/tests/function_arguments/sensitive_parameter_named_arguments.phpt": 0,
    "Zend/tests/function_arguments/sensitive_parameter_nested_calls.phpt": 0,
    "Zend/tests/function_arguments/sensitive_parameter_variadic_arguments.phpt": 0,
    "Zend/tests/gh15907.phpt": 255,
    "Zend/tests/gh16293_002.phpt": 0,
    "Zend/tests/gh16799.phpt": 255,
    "Zend/tests/gh_21699.phpt": 255,
    "Zend/tests/gh_21699_parent.phpt": 255,
    "Zend/tests/gh_21699_static.phpt": 255,
    "Zend/tests/match/029.phpt": 255,
    "Zend/tests/match/030.phpt": 255,
    "Zend/tests/match/037.phpt": 0,
    "ext/spl/tests/bug71236.phpt": 0,
    "ext/spl/tests/gh8318.phpt": 0,
    "ext/spl/tests/spl_autoload_013.phpt": 0,
    "ext/standard/tests/general_functions/error_clear_last.phpt": 0,
    "ext/standard/tests/general_functions/error_get_last.phpt": 0,
    "ext/standard/tests/strings/sprintf_rope_optimization_001.phpt": 0,
    "tests/output/bug46897.phpt": 0,
    "tests/output/ob_start_basic_unerasable_005.phpt": 0,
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
    **PATH_LENGTH_DUMPS,
}
PARSE_ERRORS = {
    "Zend/tests/attributes/019_variable_attribute_name.phpt",
    "Zend/tests/type_declarations/typed_properties_025.phpt",
    "tests/classes/constants_error_006.phpt",
    "tests/classes/constants_error_007.phpt",
} | {path for errors in (COMPILE_ERRORS, THIRTY_PERCENT_ERRORS)
     for path, (kind, _, _) in errors.items() if kind == "Parse"}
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
    **{path: (line, message) for errors in (COMPILE_ERRORS, THIRTY_PERCENT_ERRORS)
       for path, (_, line, message) in errors.items()},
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
# The heredoc scanner reports this before Zend records the compiled file.
NO_FILE = {
    "Zend/tests/flexible-heredoc-error10.phpt": (
        "Parse", 'Invalid body indentation level (expecting an indentation level of at least 1)'),
}
# Stock runs these valid PHP scripts. Source-free builds compile UTF-8 only
# and refuse each file at the byte index of its first invalid sequence.
INVALID_UTF8 = {
    "ext/mbstring/tests/bug26639.phpt": 12,
    "ext/mbstring/tests/mb_ereg_search_pos.phpt": 53,
    "ext/mbstring/tests/mb_ereg_search_setpos.phpt": 53,
    "ext/standard/tests/serialize/006.phpt": 11,
    "ext/standard/tests/strings/utf8.phpt": 38,
}
# Stock runs this valid PHP script. Source-free builds omit the bytes after
# __halt_compiler() and refuse code that might read them (#340). The pair is
# the first unproven token and its line. Zend/tests/ns_080.phpt only echoes a
# literal before the halt, so it must now pass in every mode.
HALT_REFUSALS = {
    "ext/simplexml/tests/012.phpt": ("$xml", 3),
}
# These reviewed cases never reach a comparison and earn no credit. The
# driver refuses INI outside the runtime profile. A SKIPIF result can depend
# on the platform's libraries, so a case that runs instead must strictly pass.
INI_ERROR_REPORTING = 'INI directive error_reporting outside embedded runtime profile'
INI_REPORT_MEMLEAKS = 'INI directive report_memleaks outside embedded runtime profile'
INI_SHORT_OPEN_TAG = 'INI directive short_open_tag outside embedded runtime profile'
INI_VARIABLES_ORDER = 'INI directive variables_order outside embedded runtime profile'
UNEXECUTED = {
    "ext/ctype/tests/001.phpt": ("unsupported", INI_ERROR_REPORTING),
    "ext/ctype/tests/bug25745.phpt": ("unsupported", INI_ERROR_REPORTING),
    "ext/libxml/tests/bug54138_2.phpt": (
        "skip", 'skip this test is for LIBXML_BIGLINES being undefined'),
    "ext/mbstring/tests/mb_ereg_search_named_subpatterns_1.phpt": (
        "skip", 'skip requires oniguruma < 6.9.4'),
    "ext/standard/tests/serialize/bug31402.phpt": ("unsupported", INI_ERROR_REPORTING),
    "ext/standard/tests/serialize/unserialize_mem_leak.phpt": ("unsupported", INI_REPORT_MEMLEAKS),
    "ext/tokenizer/tests/no_inline_html_split.phpt": ("unsupported", INI_SHORT_OPEN_TAG),
    "ext/tokenizer/tests/php_tag_only.phpt": ("unsupported", INI_SHORT_OPEN_TAG),
    "ext/tokenizer/tests/php_tag_only_2.phpt": ("unsupported", INI_SHORT_OPEN_TAG),
    "ext/xml/tests/bug32001b.phpt": (
        "skip", 'skip libxml2 does not support EUC-JP encoding'),
    "ext/xml/tests/xml007.phpt": (
        "skip", 'skip strtoupper on non-ascii not supported on this platform'),
}
# Reviewed unexecuted second-batch cases (#460), accepted only on the Linux SDK
# that reported them. The Linux probe in #453 publishes no reason text, so
# each reason was rebuilt from the release PHPT and the driver, then
# confirmed against that run's row_sha256, which hashes the complete driver
# row. The macOS review in #450 printed the same text. Without the SDK
# binding, as in the #453 probe and the macOS preflight, they stay unexpected.
LINUX_UNEXECUTED = {
    "Zend/tests/traits/constant_016.phpt": ("unsupported", INI_VARIABLES_ORDER),
    "ext/dom/tests/gh17145.phpt": (
        "skip", 'skip Upstream libxml bug causes incorrect output, fixed in GNOME/libxml2@b8597f4'),
    "ext/standard/tests/password/password_get_info_argon2.phpt": (
        "skip", 'skip password_get_info not built with Argon2'),
    "ext/standard/tests/password/password_hash_error_argon2.phpt": (
        "skip", 'skip password_hash not built with Argon2'),
}
UNEXECUTED.update(LINUX_UNEXECUTED)
REJECTIONS = (ZEND_REJECTIONS | REJECTION_LINES.keys() | DIAGNOSTICS.keys()
              | MULTI_LOCATION.keys() | NO_FILE.keys() | INVALID_UTF8.keys() | HALT_REFUSALS.keys())


# tempfile.TemporaryDirectory(prefix="phpt-") in the Linux container.
WORK = r"/tmp/phpt-[a-z0-9_]{8}/work/"
# The driver keeps this many bytes of each stream in a failure reason.
PREVIEW = 300


def diagnostic(kind, path, line, message):
    """Match one staged pack preview, truncated like the driver's."""
    # A placeholder of the same length as the staged root keeps the cut exact.
    root = "\0" * len("/tmp/phpt-abcdefgh/work/")
    entry = Path(path).with_suffix(".php")
    output = f"\n{kind} error: {message} in {root}{entry} on line {line}\n".encode()[:PREVIEW]
    require(root.encode() in output, f"preview ends inside the staged root: {path}")
    pattern = re.escape(f"exit 255, stdout {output!r}, stderr b''")
    return pattern.replace(re.escape(repr(root.encode())[2:-1]), WORK, 1)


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


def same_target_reason(reason, pack):
    """Both targets refused the same source with the same output."""
    return reason == f"{pack} | {pack.replace('vm pack ', 'embedded link ', 1)}"


def accepted(row, outcome, sdk=None):
    """Whether the gate accepts a classified row.

    Pass the report's SDK version only for a full Linux SDK report. A reviewed
    known failure is accepted only when its row also carries complete
    transcript digests.
    """
    path = row["test"]
    if path in evidence.KNOWN_FAILURES:
        if outcome == "comparison_failure":
            # The row stays a failure in the tested denominator. Only the
            # exact reviewed Linux transcripts stop it being unexpected.
            return evidence.known_failure(row, outcome, sdk)
        if (outcome == "pass" and sdk is not None
                and not evidence.fixed_transcripts(path, evidence.stage_digests(row.get("transcripts")))):
            # A genuine fix keeps its strict pass, but needs complete new evidence.
            return False
    if path in evidence.EXPECTATION_ONLY:
        if outcome == "expectation_only":
            # The row stays a failed comparison and earns no credit. Only the
            # exact reviewed Linux transcripts stop it being unexpected.
            return evidence.pattern_only(row, outcome, sdk)
        if (outcome == "pass" and sdk is not None
                and not evidence.fixed_transcripts(path, evidence.stage_digests(row.get("transcripts")),
                                                   evidence.row_traces(row))):
            # A genuine fix keeps its strict pass, but needs complete new evidence.
            return False
    if path in evidence.REFUSALS:
        if outcome == "harness_error":
            # No target ran and the row earns no credit. Only the exact
            # reviewed refusal, with complete stock, pack and link equality,
            # stops it being unexpected.
            return evidence.refusal(row, outcome, sdk)
        if (outcome == "pass" and sdk is not None
                and not evidence.executed_transcripts(path, evidence.stage_digests(row.get("transcripts")))):
            # A pass must show that every target executed, never a stale refusal.
            return False
    if outcome in ("pass", "xfail"):
        # The census accepts only a reviewed upstream XFAIL with every mode matching stock.
        # Never accept a reviewed XFAIL path as a strict pass.
        return (outcome == "xfail") == (path in evidence.XFAILS) and path not in evidence.UNSEEDED
    if outcome == "diagnostic_only":
        # The census accepts only a reviewed unseeded transcript that met every expectation.
        return path in evidence.UNSEEDED
    if outcome in ("skip", "unsupported"):
        return (UNEXECUTED.get(path) == (outcome, row["reason"])
                and (path not in LINUX_UNEXECUTED or sdk == evidence.EXPECTATION_SDK)
                and all(row.get(mode) is None for mode in evidence.MODES))
    if (row.get("run"), row.get("vm"), row.get("embedded")) != ("PASS", "FAIL", "FAIL"):
        return False
    if path in DUMPS:
        vm, _, embedded = row["reason"].partition(" | ")
        return (outcome == "expectation_only"
                and row.get("stock_exit") == DUMPS[path]
                and row.get("expectations") == {"vm": "MATCH", "embedded": "MATCH"}
                and (path not in PATH_LENGTH_DUMPS or embedded == vm.replace("vm ", "embedded ", 1))
                and (path not in VALUE_DUMPS or value_length_difference(row["reason"], path))
                and (path not in PATH_DUMPS or path_length_difference(row["reason"], path)))
    if path in INVALID_UTF8 or path in HALT_REFUSALS:
        if path in INVALID_UTF8:
            message = re.escape(f"invalid utf-8 sequence of 1 bytes from index {INVALID_UTF8[path]}")
        else:
            token, line = HALT_REFUSALS[path]
            message = (re.escape("cannot pack __halt_compiler() payload in ") + WORK
                       + re.escape(f"{Path(path).with_suffix('.php')}: unproven `{token}` on line "
                                   f"{line} may read it, source-free builds omit the payload"))
        pack = row["reason"].partition(" | ")[0]
        return (outcome == "harness_error" and row.get("stock_exit") == 0
                and "pack_diagnostic" not in row
                and re.fullmatch(re.escape("vm pack exit 1, stdout b'', stderr b'phpc: ") + message
                                 + re.escape("\\n'"), pack) is not None
                and same_target_reason(row["reason"], pack))
    if path in REJECTIONS and row.get("pack_diagnostic") == "MATCH":
        # These registered rejections predate the driver's link comparison.
        # Require matching previews here, as reviewed. Neither target executed.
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
        if path in NO_FILE:
            kind, message = NO_FILE[path]
            output = f"\n{kind} error: {message} in [no active file] on line 0\n".encode()
            pack = f"vm pack exit 255, stdout {output!r}, stderr b''"
            return (outcome == "harness_error" and row.get("stock_exit") == 255
                    and same_target_reason(row["reason"], pack))
        if path in DIAGNOSTICS:
            # Format the exact bytes like the driver, including double quotes
            # around the diagnostic containing literal apostrophes.
            pack, _, link = row["reason"].partition(" | ")
            return (outcome == "harness_error" and row.get("stock_exit") == 255
                    and re.fullmatch("vm pack " + diagnostic(kind, path, *DIAGNOSTICS[path]),
                                     pack) is not None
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


def known_evidence(row):
    """The public evidence of a COMPLETE_EVIDENCE path, so later checks can repeat the gate.

    A refusal path also carries the driver's raw pack and link comparisons,
    a truncated trace its trace digests.
    """
    if row["test"] not in evidence.COMPLETE_EVIDENCE:
        return {}
    transcripts = dict(transcripts=evidence.stage_digests(row.get("transcripts")))
    if row["test"] in evidence.TRACE_EXPECTATIONS:
        transcripts["traces"] = evidence.stage_digests(row.get("traces"))
    if row["test"] not in evidence.REFUSALS:
        return transcripts
    return dict(transcripts, diagnostics=dict(pack=row.get("pack_diagnostic"), link=row.get("link_diagnostic")))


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
                                 unexpected=not accepted(row, outcome, summary["sdk"]),
                                 **{mode: row.get(mode) for mode in evidence.MODES},
                                 **known_evidence(row))
    failed = any(row["unexpected"] for row in results.values())
    return dict(summary, results=list(results.values()), status="regression" if failed else "ok")


def stage_cases(repo, dest):
    pins = evidence.inventory(repo, VERSION)
    manifests = evidence.reviewed_manifests(VERSION, pins, evidence.SELECTIONS)
    # Copy only registered PHPTs and their reviewed external sources. Never
    # expose the checkout, credentials or a writable host directory to the test process.
    cases = {k: v for group in manifests.values() for k, v in group.items()}
    files = dict(cases)
    for name in cases.keys() & evidence.EXTERNAL_SOURCES.keys():
        external = evidence.external_source(name)
        require(cases[name] == external.phpt_sha256
                and evidence.release_digest(repo, VERSION, external.path) == external.sha256,
                f"external source differs from release: {external.path}")
        files[external.path] = external.sha256
    for name, digest in files.items():
        source = repo / name
        require(source.resolve(strict=True) == source and source.is_file(), f"unsafe path: {name}")
        data = source.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"changed PHPT or source: {name}")
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o644)
    # A restrictive host umask must not block the unprivileged container.
    for path in dest.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
    return manifests


def run_selection(name, names, directory, revision, policy=None, extra=(), stderr=None,
                  driver=("compatibility/phpt.py",)):
    """Run one selection under its scheduling policy.

    Pass `policy` only for a reviewed batch before registration. `extra` adds
    driver flags and `stderr` can discard driver output that may quote paths.
    `driver` replaces the driver's Python arguments, only for the second-batch
    probe's trace evidence, in the same isolated container.
    """
    policy = policy or evidence.SELECTIONS[name]
    if evidence.COMPLETE_EVIDENCE & set(names) and "--transcript-digests" not in extra:
        # A COMPLETE_EVIDENCE path is accepted only with complete transcript evidence.
        extra = ("--transcript-digests", *extra)
    print(f"{name}: {len(names)} reviewed paths", flush=True)
    command = [
        "docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--user", "65534:65534",
        "--tmpfs", "/tmp:exec,size=1g,mode=1777",
        "--mount", f"type=bind,source={directory},target=/cases,readonly",
        "-e", f"PHPC_COMPILER_REVISION={revision}", "phpc-census",
        "python3", "-B", *driver, "--php-src", "/cases",
        "--phpc", "/work/target/release/phpc", "--baseline", "sdk", "--embedded",
        "--jobs", str(policy.jobs[0]), "--timeout", str(policy.timeout), "--json", *extra, *names,
    ]
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=stderr)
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
