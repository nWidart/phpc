"""Audit the 20 pinned tests that open their own script in source-free targets.

The checks are static and offline. They read the tagged PHPT files and,
optionally, a private driver report. They never run PHP or phpc, never award
credit and print no source bytes or host paths.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import phpt  # noqa: E402

MANIFEST = HERE / "php-8.4.29.sha256"


class Case(NamedTuple):
    # value: the stream is an opaque value. type: the output names the resource
    # type. id: the output prints the resource number.
    output: str
    # Exit status of both relocated targets in the frozen run. Stock exited 0.
    target_exit: int = 0
    closes: bool = False
    directory: bool = False
    # Expectation lines that carry the resource type or number.
    lines: tuple = ()


TYPE = "resource(%d) of type (stream)"
OFFSET = "Warning: Resource ID#%d used as offset, casting to integer (%d) in %s on line %d"
CASES = {
    "Zend/tests/008.phpt": Case("value"),
    "Zend/tests/017.phpt": Case("type", 255, closes=True, lines=('string(6) "stream"', 'string(7) "Unknown"')),
    "Zend/tests/019.phpt": Case("id", directory=True, lines=(TYPE,)),
    "Zend/tests/gc_034.phpt": Case("value"),
    "Zend/tests/get_resource_id.phpt": Case("value", 255, closes=True),
    "Zend/tests/isset_str_offset.phpt": Case("value"),
    "Zend/tests/offset_array.phpt": Case("id", lines=(OFFSET, "int(%d)")),
    "Zend/tests/offset_bool.phpt": Case("value"),
    "Zend/tests/offset_long.phpt": Case("value"),
    "Zend/tests/offset_null.phpt": Case("value"),
    "Zend/tests/offset_string.phpt": Case("value"),
    "Zend/tests/resource_key.phpt": Case("id", lines=(OFFSET,)),
    "Zend/tests/settype_array.phpt": Case("id", lines=(TYPE,)),
    "Zend/tests/settype_bool.phpt": Case("value"),
    "Zend/tests/settype_double.phpt": Case("id", lines=("float(%f)",)),
    "Zend/tests/settype_int.phpt": Case("id", lines=("int(%d)",)),
    "Zend/tests/settype_null.phpt": Case("value"),
    "Zend/tests/settype_object.phpt": Case("id", lines=(TYPE,)),
    "Zend/tests/settype_resource.phpt": Case("id", lines=(TYPE,)),
    "Zend/tests/settype_string.phpt": Case("id", lines=('string(%d) "Resource id #%d"',)),
}
# Stock resource numbers visible in the frozen 300-byte stock excerpts.
STOCK_IDS = {
    "Zend/tests/019.phpt": 5,
    "Zend/tests/offset_array.phpt": 5,
    "Zend/tests/resource_key.phpt": 5,
    "Zend/tests/settype_int.phpt": 5,
}

OPEN = re.compile(rb"""\bfopen\(\s*__FILE__\s*,\s*(['"])r\1\s*\)""", re.I)
DIRECTORY = re.compile(rb"\bopendir\(\s*__DIR__\s*\)", re.I)
CLOSE = re.compile(rb"\bfclose\s*\(", re.I)
# Calls and classes that read bytes, move the position or observe metadata of
# a file or stream. PHP names are case-insensitive. Mentions in comments count.
BYTES = ("fread", "fgets", "fgetc", "fgetcsv", "fscanf", "fpassthru", "stream_get_contents",
         "stream_get_line", "stream_copy_to_stream", "stream_select", "file", "file_get_contents",
         "readfile", "highlight_file", "show_source", "php_strip_whitespace", "parse_ini_file",
         "md5_file", "sha1_file", "hash_file", "readdir", "scandir", "glob", "dir",
         "fwrite", "fputs", "fputcsv", "fprintf", "vfprintf", "ftruncate", "fflush", "flock",
         "stream_filter_append", "stream_filter_prepend", "mime_content_type", "finfo_file",
         "curl_setopt", "curl_setopt_array", "proc_open")
SEEKS = ("fseek", "rewind", "ftell", "feof", "rewinddir")
METADATA = ("fstat", "stat", "lstat", "filesize", "filemtime", "fileatime", "filectime",
            "fileinode", "fileperms", "fileowner", "filegroup", "filetype", "is_file", "is_dir",
            "is_link", "is_readable", "is_writable", "is_writeable", "is_executable",
            "file_exists", "realpath", "stream_get_meta_data", "stream_is_local",
            "stream_set_blocking", "stream_set_timeout", "stream_set_read_buffer",
            "stream_set_write_buffer", "stream_set_chunk_size", "stream_supports_lock",
            "stream_isatty", "posix_isatty", "posix_ttyname", "get_included_files", "get_required_files")
CLASSES = ("SplFileObject", "SplFileInfo", "SplTempFileObject", "DirectoryIterator",
           "FilesystemIterator", "RecursiveDirectoryIterator", "GlobIterator")


def calls(names):
    return re.compile(rb"(?<![\w$>:\\])(?:" + b"|".join(n.encode() for n in names) + rb")\s*\(", re.I)


USES = {
    "bytes": calls(BYTES),
    "seek": calls(SEEKS),
    "metadata": calls(METADATA),
    "class": re.compile(rb"\b(?:" + b"|".join(n.encode() for n in CLASSES) + rb")\b", re.I),
    "dynamic": re.compile(rb"\$\w+\s*\(|\)\s*\(|\b(?:call_user_func|eval)\b", re.I),
    "path": re.compile(rb"\$_SERVER|\bSCRIPT_FILENAME\b|\$argv|\bPHP_SELF\b|\binclude|\brequire", re.I),
}


# The denylist names likely reasons. The proof is this allowlist: every call
# or construct written as name( in the 20 files, plus the file's own
# functions and classes. "bool" appears only in 019's comments.
ALLOWED = {"array", "array_keys", "bool", "catch", "constant", "count", "define", "empty", "fclose",
           "fopen", "foreach", "get_class_methods", "get_declared_interfaces", "get_defined_constants",
           "get_defined_functions", "get_extension_funcs", "get_loaded_extensions", "get_resource_id",
           "get_resource_type", "gettype", "isset", "opendir", "settype", "stdclass", "unset", "var_dump"}
CALL = re.compile(rb"(?<![\w$>:\\])([A-Za-z_]\w*)\s*\(")
DECLARED = re.compile(rb"\b(?:function\s+&?|class\s+)([A-Za-z_]\w*)", re.I)


def classify(source):
    """Return what a FILE section does with its own script."""
    opens = len(OPEN.findall(source))
    directories = len(DIRECTORY.findall(source))
    uses = sorted(kind for kind, pattern in USES.items() if pattern.search(source))
    declared = {name.lower() for name in DECLARED.findall(source)}
    unknown = sorted({name.lower().decode() for name in CALL.findall(source)}
                     - ALLOWED - {name.decode() for name in declared} - {"function"})
    # Every magic file constant must belong to the one pinned open.
    extra = source.count(b"__FILE__") - opens + source.count(b"__DIR__") - directories
    kind = "handle" if opens == 1 and not uses and not unknown and not extra else "unproven"
    return dict(kind=kind, opens=opens, directory=bool(directories), closes=bool(CLOSE.search(source)),
                uses=uses, unknown=unknown, extra=extra)


def expectation(sections):
    for name in ("EXPECT", "EXPECTF"):
        if name in sections:
            return [line.strip() for line in sections[name].decode().splitlines()]
    raise ValueError("missing expectation")


def manifest():
    rows = (line.split("  ", 1) for line in MANIFEST.read_text().splitlines())
    return {name: digest for digest, name in rows}


def audit_sources(root):
    """Check each pinned PHPT file against its static classification."""
    pins = manifest()
    findings = {}
    for name, case in CASES.items():
        data = (root / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != pins.get(name):
            raise ValueError(f"{name}: hash differs from the manifest")
        sections = phpt.parse(data, root / name)
        found = classify(sections["FILE"])
        if found["kind"] != "handle":
            raise ValueError(f"{name}: unproven script access {found}")
        if (found["closes"], found["directory"]) != (case.closes, case.directory):
            raise ValueError(f"{name}: close or directory use differs from the pin")
        lines = expectation(sections)
        missing = [line for line in case.lines if line not in lines]
        if missing or (case.output == "value") != (not case.lines):
            raise ValueError(f"{name}: resource output differs from the pin {missing}")
        if case.output == "value" and any("resource(" in line or "Resource id" in line or
                                          "Resource ID" in line or '"stream"' in line
                                          for line in lines):
            raise ValueError(f"{name}: value case prints a resource")
        findings[name] = found
    return findings


WARNING = re.compile(r"Warning: fopen\((/[^)']*?)/work/([^)']*)(\))?")
EXCERPT = re.compile(r"^(vm|embedded) (exit 255 \(stock 0\), )?stdout byte [0-9]+, stock (b'.*'), got (b'.*')$",
                     re.S)
STOCK_ID = re.compile(r"resource\((\d+)\) of type|Resource ID#(\d+) used|Resource id #(\d+)")
# settype_int prints the converted resource as the 12th of 13 values.
ID_LINES = {"Zend/tests/settype_int.phpt": 11}


def check_row(row, case):
    """Check one private driver row without returning its paths or bytes."""
    name = row["test"]
    entry = str(Path(name).with_suffix(".php"))
    if (row.get("stock_exit"), row.get("run"), row.get("vm"), row.get("embedded"),
            row.get("status"), row.get("verdict")) != (0, "PASS", "FAIL", "FAIL", "FAIL", "FAIL"):
        raise ValueError(f"{name}: unexpected modes or verdict")
    if "pack_diagnostic" in row:
        raise ValueError(f"{name}: pack refused the source")
    expected = None if case.target_exit else {"vm": "DIFFER", "embedded": "DIFFER"}
    if row.get("expectations") != expected:
        raise ValueError(f"{name}: unexpected expectation result")
    vm, _, embedded = row["reason"].partition(" | ")
    if embedded != vm.replace("vm ", "embedded ", 1):
        raise ValueError(f"{name}: targets differ")
    match = EXCERPT.match(vm)
    if not match or bool(match[2]) != bool(case.target_exit):
        raise ValueError(f"{name}: unexpected failure shape")
    stock, got = (ast.literal_eval(text) for text in match.group(3, 4))
    warning = WARNING.search(got.decode(errors="replace"))
    if not warning or not entry.startswith(warning[2]) or (warning[3] and warning[2] != entry):
        raise ValueError(f"{name}: no fopen warning for its own entry")
    if b"Warning: fopen(" in stock:
        raise ValueError(f"{name}: stock also warned")
    text = stock.decode(errors="replace")
    ids = {int(next(filter(None, m.groups()))) for m in STOCK_ID.finditer(text)}
    if name in ID_LINES:
        lines = text.split("\n")
        value = re.fullmatch(r"int\((\d+)\)", lines[ID_LINES[name]]) if len(lines) > ID_LINES[name] else None
        ids |= {int(value[1])} if value else set()
    if ids != ({STOCK_IDS[name]} if name in STOCK_IDS else set()):
        raise ValueError(f"{name}: stock resource number differs from the pin {sorted(ids)}")
    return dict(target_exit=case.target_exit, stock_id=STOCK_IDS.get(name))


def audit_report(report):
    rows = {row["test"]: row for row in report["results"]}
    if report.get("local") or report.get("files") or report.get("baseline") != "sdk":
        raise ValueError("not a relocatable SDK run")
    if not set(CASES) <= set(manifest()) or set(rows) != set(manifest()):
        raise ValueError("report does not cover the manifest")
    readers = {name for name, row in rows.items() if "fopen(" in row.get("reason", "")}
    if readers != set(CASES):
        raise ValueError(f"fopen failures differ from the pins: {sorted(readers ^ set(CASES))}")
    return {name: check_row(rows[name], case) for name, case in CASES.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--php-src", type=Path, help="tagged php-8.4.29 checkout")
    parser.add_argument("--report", type=Path, help="private relocatable driver report")
    options = parser.parse_args()
    if not options.php_src and not options.report:
        parser.error("give --php-src, --report or both")
    sources = audit_sources(options.php_src) if options.php_src else {}
    rows = audit_report(json.loads(options.report.read_bytes())) if options.report else {}
    for name, case in CASES.items():
        found, row = sources.get(name, {}), rows.get(name, {})
        print(name, case.output, "closes" if case.closes else "-", "dir" if case.directory else "-",
              found.get("kind", "?"), row.get("target_exit", "?"), row.get("stock_id") or "-")
    counts = {kind: sum(c.output == kind for c in CASES.values()) for kind in ("value", "type", "id")}
    print("cases", len(CASES), counts)


if __name__ == "__main__":
    main()
