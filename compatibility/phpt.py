"""Run trusted, self-contained CLI PHPTs against stock PHP, phpc run and VM."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import fcntl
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

if __package__:
    from . import fingerprint
    from .verdicts import totals, verdict
else:
    import fingerprint
    from verdicts import totals, verdict

HERE = Path(__file__).resolve().parent
PHP = ["php", "-n"]
EXPECTATIONS = {"EXPECT", "EXPECTF", "EXPECTREGEX"}
SUPPORTED = {"TEST", "FILE", "FILEEOF", "SKIPIF", "EXTENSIONS", "DESCRIPTION",
             "CREDITS", "INI", "ARGS", "STDIN", "CLEAN", "FILE_EXTERNAL",
             "WHITESPACE_SENSITIVE", "FLAKY", "ENV", "XFAIL"} | EXPECTATIONS
INI_KEYS = {
    "precision", "serialize_precision", "memory_limit", "error_reporting",
    "zend.enable_gc", "zend.assertions", "assert.exception", "short_open_tag",
    "zend.exception_ignore_args", "zend.exception_string_param_max_len",
    "variables_order", "ignore_repeated_errors", "ignore_repeated_source",
    "zend.multibyte", "zend.script_encoding", "internal_encoding", "mbstring.encoding_translation",
    "zend.max_allowed_stack_size", "fiber.stack_size", "disable_functions", "disable_classes",
    "report_memleaks", "session.auto_start", "session.save_handler", "arg_separator.output",
    "allow_url_fopen", "allow_url_include", "date.timezone", "hard_timeout", "max_execution_time",
    "html_errors", "docref_root", "highlight.string", "highlight.keyword", "highlight.comment",
    "highlight.default", "highlight.html", "opcache.optimization_level", "opcache.save_comments",
    "opcache.jit_hot_func", "opcache.jit", "opcache.enable", "opcache.enable_cli",
}
ZEND_TEST_INI_KEYS = {
    "zend_test.replace_zend_execute_ex", "zend_test.quantity_value", "zend_test.rearm_vm_interrupt",
    "zend_test.observer.enabled", "zend_test.observer.show_output", "zend_test.observer.observe_all",
    "zend_test.observer.observe_function_names", "zend_test.observer.set_vm_interrupt_on_end",
}
HEADER = re.compile(rb"^--([A-Za-z0-9_]+)--[ \t]*\r?$", re.M)
STATUSES = ("PASS", "FAIL", "SKIP", "UNSUPPORTED")


class Unsupported(Exception):
    pass


class Failure(Exception):
    pass


class ExpectationMismatch(Failure):
    """The matcher ran successfully and rejected the transcript."""


def parse(data, path=None, *, extra=frozenset()):
    headers = list(HEADER.finditer(data))
    if "POST_RAW" in extra:
        # A multipart closing delimiter has the same shape as a PHPT header.
        for i, header in enumerate(headers):
            if header[1] == b"POST_RAW" and i + 1 < len(headers):
                boundary = re.match(rb"\r?\nContent-type: multipart/form-data, boundary=(\w+)\r?\n",
                                    data[header.end():])
                if boundary and headers[i + 1][1] == boundary[1]:
                    del headers[i + 1]
                break
    if not headers or headers[0].start() or headers[0][1] != b"TEST":
        raise Unsupported("expected --TEST-- first")
    sections = {}
    for i, header in enumerate(headers):
        name = header[1].decode()
        if name in sections:
            raise Unsupported(f"duplicate --{name}--")
        end = headers[i + 1].start() if i + 1 < len(headers) else len(data)
        sections[name] = data[header.end() + 1:end]
    unknown = sections.keys() - SUPPORTED - extra
    if unknown:
        raise Unsupported("sections " + ", ".join(sorted(unknown)))
    if "XFAIL" in sections and not sections["XFAIL"].strip():
        raise Unsupported("XFAIL requires a reason")
    if "FILE_EXTERNAL" in sections:
        if path is None or {"FILE", "FILEEOF"} & sections.keys():
            raise Unsupported("conflicting or unresolved FILE_EXTERNAL")
        name = sections.pop("FILE_EXTERNAL").strip()
        if not re.fullmatch(rb"[A-Za-z0-9_.-]+[.](?:php|inc)", name):
            raise Unsupported("invalid FILE_EXTERNAL path")
        external = path.parent / name.decode()
        if external.is_symlink() or not external.is_file():
            raise Unsupported("missing or symlinked FILE_EXTERNAL")
        sections["FILE"] = external.read_bytes()
    if "FILEEOF" in sections:
        if "FILE" in sections:
            raise Unsupported("conflicting FILE and FILEEOF")
        sections["FILE"] = sections.pop("FILEEOF").rstrip(b"\r\n")
    if "FILE" not in sections or len(EXPECTATIONS & sections.keys()) != 1:
        raise Unsupported("need FILE and exactly one expectation")
    parts = sections.get("EXPECTF", b"").split(b"%r")
    if len(parts) % 2 == 0:
        raise Unsupported("unclosed EXPECTF %r")
    return sections


def ini_flags(data, root=None, allow_unlimited=False, *, zend_test=False, allow_large=False,
              resource_heavy=False, opcache=False):
    flags = []
    keys = INI_KEYS | ZEND_TEST_INI_KEYS if zend_test else INI_KEYS
    for line in data.decode(errors="replace").splitlines():
        if not line.strip() or line.lstrip().startswith((";", "#")):
            continue
        key, sep, value = (s.strip() for s in line.partition("="))
        if not sep:
            raise Unsupported(f"missing INI value for {key}")
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        if key == "open_basedir" and value == "{TMP}" and root:
            value = str(Path(tempfile.gettempdir()).resolve())
        elif key == "include_path" and value == "{PWD}" and root:
            value = str(root)
        elif key == "auto_prepend_file" and root and re.fullmatch(r"(?:[{]PWD[}]/)?[A-Za-z0-9_-]+[.]inc", value):
            value = str(root / Path(value).name)
        elif key == "error_log" and not value:
            pass
        elif opcache and key == "opcache.file_update_protection" and value == "1":
            pass
        elif key not in keys or not re.fullmatch(r"[a-zA-Z0-9_&|~+(),./# -]+", value):
            raise Unsupported(f"INI directive {key}")
        if key in {"opcache.enable", "opcache.enable_cli"} and value != "1":
            raise Unsupported(f"VM requires {key}=1")
        if key == "opcache.jit" and value not in {"disable", "0"}:
            raise Unsupported("JIT conflicts with file cache mode")
        if (key == "memory_limit" and not (allow_unlimited and value == "-1")
                and not (allow_large and value in {"1G", "2G"})
                and not (resource_heavy and allow_large and value == "2100M")):
            limit = re.fullmatch(r"([0-9]{1,9})([Mm]?)", value)
            if not limit or not 0 < int(limit[1]) <= (256 if limit[2] else 256 << 20):
                raise Unsupported("INI memory_limit outside 1 byte to 256 MiB")
        if key == "docref_root":
            flags.extend(["-d", "docref_ext=.html"])
        flags.extend(["-d", f"{key}={value}"])
    return flags


def check_embedded_setting(key, value):
    # Keep unsupported PHP expressions out of the numeric linked CLI profile.
    # ini_flags already bounds numeric memory limits, with explicit opt-ins
    # for larger and unlimited values that the linked runtime cannot use.
    if key == "memory_limit":
        if not re.fullmatch(r"[1-9][0-9]*[mM]?", value):
            raise Unsupported("memory_limit outside embedded runtime profile")
        return
    ranges = {
        "precision": (-1, 100), "serialize_precision": (-1, 100),
        "zend.assertions": (-1, 1), "assert.exception": (0, 1), "zend.enable_gc": (0, 1),
        "zend.exception_ignore_args": (0, 1), "zend.exception_string_param_max_len": (0, 1000000),
        "error_reporting": (-1, 2147483647),
    }
    if key in ranges and re.fullmatch(r"-1|0|[1-9][0-9]{0,9}", value):
        low, high = ranges[key]
        if low <= int(value) <= high:
            return
    raise Unsupported(f"INI directive {key} outside embedded runtime profile")


def case_environment(data):
    # Apply only ordinary test variables. Do not let a fixture replace the
    # compiler, its search path or the runtime configuration.
    env = {}
    for line in data.decode(errors="replace").splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition("=")
        allowed = re.fullmatch(r"(?:ENV[0-9]+|call_user_func|ENSURE_CONSTANT_IS_DEFINED_AT_RUNTIME|PHPT_[A-Z0-9_]+)", key)
        if not sep or not allowed or "\0" in value:
            raise Unsupported(f"ENV variable {key}")
        env[key] = value
    return env


def php_executable():
    binary = shutil.which("php")
    if not binary:
        raise Failure("php not found on PATH")
    return str(Path(binary).resolve())


def opcache_wrapper(flags):
    preamble = ""
    if "zend_extension=opcache" in flags[1::2]:
        # Both VM setup and exec already request this Zend extension.
        index = flags.index("zend_extension=opcache")
        flags = flags[:index - 1] + flags[index + 1:]
        preamble = '''load_opcache=yes
for arg in "$@"; do
    case "$arg" in
        zend_extension=opcache) load_opcache=no ;;
        -r|-f|--) break ;;
    esac
done
if [ "$load_opcache" = yes ]; then set -- -d zend_extension=opcache "$@"; fi
'''
    if "opcache.file_update_protection=1" in flags[1::2]:
        # Packing fresh files needs the loader's 0. For the application,
        # place the PHPT override last, preserving all script arguments.
        preamble += '''options=yes
for arg in "$@"; do
    shift
    if [ "$options" = yes ]; then
        case "$arg" in
            -f) set -- "$@" -d opcache.file_update_protection=1; options=no ;;
            -r|--) options=no ;;
        esac
    fi
    set -- "$@" "$arg"
done
'''
    return preamble, flags


def php_path(base, flags):
    # phpc resolves php via PATH. Scope the same -d arguments to all child
    # interpreters without changing the environment of concurrent cases.
    if not flags:
        return None
    directory = base / "bin"
    directory.mkdir()
    wrapper = directory / "php"
    php = [php_executable(), "-d", f"opcache.lockfile_path={base}"]
    preamble, flags = opcache_wrapper(flags)
    command = shlex.join([*php, *flags])
    # Probes need access to PHP and OPcache. Keep observers registered for
    # the Zend system ID, but keep traces out of machine-readable output.
    setup_flags = [part for i in range(0, len(flags), 2)
                   if not flags[i+1].startswith(("open_basedir=", "zend_test.observer.show_output="))
                   for part in flags[i:i+2]]
    if any(setting.startswith("zend_test.observer.") for setting in flags[1::2]):
        setup_flags.extend(["-d", "zend_test.observer.show_output=0"])
    setup = shlex.join(php + setup_flags)
    # Startup diagnostics belong to the CLI application. Setup probes and
    # compiler processes use -r and must not also print them at pack time.
    wrapper.write_text(f'''#!/bin/sh
{preamble}for arg in "$@"; do
    case "$arg" in
        -r) exec {setup} -d error_reporting=0 "$@" ;;
        -f|--) break ;;
    esac
done
exec {command} "$@"
''')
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
    # Non-code reads, includes via a filename variable, and simple autoloaders.
    # These are data fixtures even when the file contains PHP.
    def stage(name):
        file = path.parent / name
        if ".." in name.parts or name.is_absolute() or file.resolve() != file:
            raise Unsupported(f"unsafe fixture: {name}")
        if file.is_file() and name not in files:
            files[name] = file.read_bytes()
            if name.suffix == ".inc":
                pending.append((name.parent, files[name]))

    include_dir = path.parent / path.stem
    if b"set_include_path" in source and include_dir.is_dir():
        if include_dir.is_symlink():
            raise Unsupported("symlinked include directory")
        for file in include_dir.glob("*.inc"):
            stage(file.relative_to(path.parent))
    while pending:
        parent, data = pending.pop()
        for literal in re.findall(
                rb"""__DIR__\s*\.\s*(?:DIRECTORY_SEPARATOR\s*\.\s*)?['"]/?([A-Za-z0-9_./-]+[.](?:inc|ini|txt))['"]""", data):
            stage(parent / literal.decode())
        if re.search(rb'__DIR__\s*\.\s*"/[{]\$\w+[}][.]inc"', data):
            for file in (path.parent / parent).glob("*.inc"):
                stage(file.relative_to(path.parent))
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
            stage(name)
    return files, sorted(modules)


def invoke(stage, command, cwd, timeout, stdin=b"", path_env=None, case_env=None):
    # phpc spawns PHP and the host compiler. Kill the group on a deadline.
    env = os.environ.copy()
    env.update(case_env or {})
    php = php_executable()
    env.update(TEST_PHP_EXECUTABLE=php, TEST_PHP_EXECUTABLE_ESCAPED=shlex.quote(php))
    if path_env:
        env["PATH"] = path_env
    for name in ("PHPC_TRACE", "PHPC_VM_TRACE"):
        env.pop(name, None)
    env.update(LC_ALL="C", TZ="UTC", PWD=str(cwd))
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        # proc_open() can rewind inherited regular files between children.
        # Preserve every write as a pipe would, without buffering in RAM.
        for stream in (out, err):
            flags = fcntl.fcntl(stream, fcntl.F_GETFL)
            fcntl.fcntl(stream, fcntl.F_SETFL, flags | os.O_APPEND)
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


def probe_module(name, path, extensions, timeout):
    path = path.resolve(strict=True)
    if not path.is_file() or not re.fullmatch(r"[/A-Za-z0-9_. @-]+", str(path)):
        raise ValueError(f"invalid {name} module path: {path}")
    if name.encode() in extensions:
        raise ValueError(f"{name} is already loaded by php -n")
    # PHP can report an ABI mismatch as a startup warning with exit code 0.
    probe = f'if (extension_loaded("{name}")) echo "ok";'
    command = PHP + ["-d", "display_errors=stderr", "-d", f"extension={path}", "-r", probe]
    if checked(f"{name} probe", command, HERE, timeout) != b"ok":
        raise Failure(f"module did not load {name} cleanly: {path}")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def probe_zend_test(path, extensions, timeout):
    return probe_module("zend_test", path, extensions, timeout)


OPCACHE_FLAGS = ["-d", "zend_extension=opcache", "-d", "opcache.enable_cli=1",
                 "-d", "opcache.file_update_protection=0"]


def probe_opcache(extensions, timeout):
    if {b"zend opcache", b"opcache"} & extensions:
        raise ValueError("Zend OPcache is already loaded by php -n")
    # Match the VM loader and the path used by its runtime fingerprint.
    probe = '''if (extension_loaded("Zend OPcache") && opcache_get_status(false)["opcache_enabled"])
        echo ini_get("extension_dir") . "/opcache.so";'''
    with tempfile.TemporaryDirectory(prefix="phpt-probe-") as tmp:
        command = PHP + ["-d", "display_errors=stderr", "-d", f"opcache.lockfile_path={tmp}",
                         *OPCACHE_FLAGS, "-r", probe]
        output = checked("opcache probe", command, HERE, timeout)
    path = Path(os.fsdecode(output))
    if not path.is_absolute() or path.name != "opcache.so" or not path.is_file():
        raise Failure("failed to enable Zend OPcache for CLI")
    path = path.resolve(strict=True)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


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
        raise ExpectationMismatch(f"stock {kind} mismatch, expected {expected[:300]!r}, got {actual[:300]!r}")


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


def transcript_digest(outcome, base, test_sha256, stage):
    """Hash one complete transcript, binding it to the test file and stage.

    Only the exact bytes of the ephemeral staging directory are replaced:
    each stream is split on them and every piece is framed with its length.
    Nothing else is normalized, so any other byte difference changes the hash.
    """
    code, stdout, stderr = outcome
    marker = os.fsencode(base)
    frame = [b"phpt-transcript-v1", test_sha256.encode(), stage.encode(), b"%d" % code]
    for stream in (stdout, stderr):
        parts = stream.split(marker)
        frame.append(b"%d" % len(parts))
        frame.extend(parts)
    return hashlib.sha256(b"".join(b"%d:" % len(part) + part for part in frame)).hexdigest()


# Release PHPT hashes of the five reviewed Zend traces (#460, #463) whose
# stock and run output cut the staged file argument to 15 bytes, keeping five
# random characters of the staging directory. Only these rows also record
# trace_digest(), and only with --transcript-digests.
TRACE_TESTS = frozenset({
    "0941a4b68043afbab0f1949b6bd4d2db6fa818e6cdd118bbd9e87462ae89572b",  # Zend/tests/bug41209.phpt
    "079b40f6d28a1295c751eed93d18abd024235799f6965f864e402f0aaa405368",  # Zend/tests/bug45805.phpt
    "885caef7cb213e66c8a0cdbe13a836629e0c8be5fbb8a61166009845ba1c2a66",  # Zend/tests/bug51394.phpt
    "7aee92e587aa1dcdf586f033dfc706a44ad0398cdd763d7436d5d5dcb9ee2692",  # Zend/tests/bug72101.phpt
    "8d5be9438404870e9058fad10cea1f161c50976ed7f2ca0cd50aafa0c592e8a7",  # Zend/tests/bug74164.phpt
})


def trace_spans(stream, entry):
    """Byte spans of the staged file argument that PHP cut in verified stack trace frames.

    PHP prints a string argument longer than zend.exception_string_param_max_len
    (15 bytes by default) as its first 15 bytes and `...`. A span counts only
    when the frame's location is the staged entry itself or an internal call,
    and only as the error handler's file argument: the last string argument,
    followed by the integer line. Anything else stays as it is.
    """
    prefix = entry[:15]
    if len(entry) <= 15:
        return []
    frame = re.compile(rb"^#[0-9]+ (?:" + re.escape(entry) + rb"\([0-9]+\)|\[internal function\]): [^\n]*, '("
                       + re.escape(prefix) + rb")\.\.\.', [0-9]+\)$", re.M)
    return [match.span(1) for match in frame.finditer(stream)]


def trace_digest(outcome, base, test_sha256, stage, entry):
    """Hash one complete transcript like transcript_digest, also framing out verified cut arguments.

    Returns the digest and the number of spans. Each stream is cut at the
    verified spans, then every piece is split on the exact staging directory.
    Every piece is framed with its length, so any other byte difference,
    including a changed suffix or a cut argument outside a verified frame,
    changes the hash.
    """
    code, stdout, stderr = outcome
    marker, entry = os.fsencode(base), os.fsencode(entry)
    if not entry.startswith(marker + b"/"):
        raise ValueError("entry outside the staging directory")
    frame = [b"phpt-trace-transcript-v1", test_sha256.encode(), stage.encode(), b"%d" % code]
    spans = 0
    for stream in (stdout, stderr):
        cuts = [0, *[edge for span in trace_spans(stream, entry) for edge in span], len(stream)]
        pieces = [stream[cuts[i]:cuts[i + 1]] for i in range(0, len(cuts), 2)]
        spans += len(pieces) - 1
        frame.append(b"%d" % len(pieces))
        for piece in pieces:
            parts = piece.split(marker)
            frame.append(b"%d" % len(parts))
            frame.extend(parts)
    return hashlib.sha256(b"".join(b"%d:" % len(part) + part for part in frame)).hexdigest(), spans


def raise_error(error):
    raise error


def tree(base):
    """Every name below the case directory, without following links.

    Any directory that cannot be read raises OSError instead of being skipped.
    """
    names = set()
    for parent, directories, files in os.walk(base, onerror=raise_error):
        names.update(os.path.join(parent, name) for name in directories + files)
    return names


def snapshot(base):
    """The tree before a step, or None when it cannot be read completely."""
    try:
        return tree(base)
    except OSError:
        return None


def refusal_diagnostic(outcome, stock, output, before, base):
    """Compare a refused pack or link with stock. None when the refusal left any output.

    MATCH needs the complete raw exit status, stdout and stderr, before any
    preview truncation and without path translation. Nothing may remain:
    neither the output nor a new, changed or missing name anywhere below the
    case directory. A tree that cannot be read completely compares nothing.
    """
    code, out, err = outcome
    if code != 255 or not (out or err) or before is None or os.path.lexists(output) or snapshot(base) != before:
        return None
    return "MATCH" if outcome == stock else "DIFFER"


def check_transcript(sections, outcome, root, timeout):
    # PHP's CLI transcript uses stderr only when stdout is empty.
    code, stdout, stderr = outcome
    transcript = stdout or stderr
    if 128 < code < 160:
        transcript += f"\nTermsig={code - 128}\n".encode()
    check_expectation(sections, transcript, root, timeout)


def run_case(path, options, extensions, result, observations=None):
    data = path.read_bytes()
    result["sha256"] = hashlib.sha256(data).hexdigest()
    sections = parse(data, path)
    env = case_environment(sections.get("ENV", b""))
    if any(match[1] == b"FILE_EXTERNAL" for match in HEADER.finditer(data)):
        result["source_sha256"] = hashlib.sha256(sections["FILE"]).hexdigest()
    embedded = getattr(options, "embedded", False)
    try:
        args = shlex.split(sections.get("ARGS", b"").decode())
    except ValueError as exc:
        raise Unsupported(f"invalid ARGS: {exc}") from exc
    if any("\0" in arg for arg in args):
        raise Unsupported("NUL in ARGS")
    files, modules = fixtures(path, sections["FILE"])
    if options.runtime_includes:
        # Preserve PHP's compilation point for includes inside try/finally.
        # In --files mode the original bytes travel as verified assets.
        modules = []
    if files:
        result["fixtures"] = {str(k): hashlib.sha256(v).hexdigest() for k, v in files.items()}
    needed = {line.strip().lower() for line in sections.get("EXTENSIONS", b"").splitlines()
              if line.strip()}
    missing = needed - extensions
    if missing:
        return "SKIP", f"missing extensions {sorted(missing)!r}"
    module_flags = []
    opcache = getattr(options, "opcache", False)
    if opcache and b"opcache" in needed:
        module_flags.extend(OPCACHE_FLAGS)
        result["opcache"] = True
    if getattr(options, "intl", None) and b"intl" in needed:
        module_flags.extend(["-d", f"extension={options.intl}"])
        result["intl"] = True
    if options.zend_test and b"zend_test" in needed:
        module_flags.extend(["-d", f"extension={options.zend_test}"])
        result["zend_test"] = True

    with tempfile.TemporaryDirectory(prefix="phpt-") as tmp:
        base = Path(tmp).resolve()
        helper_flags = module_flags
        if result.get("opcache"):
            helper_flags = module_flags + ["-d", f"opcache.lockfile_path={base}"]
        moved = base / "moved"
        root = moved / "files" if options.files else base / "work" / path.parent.relative_to(options.root)
        entry = root / path.with_suffix(".php").name
        bundle = base / "test.vm"
        timeout = options.timeout
        path_env = None

        def reset():
            # Reuse the same absolute name without carrying writes between modes.
            if root.exists():
                shutil.rmtree(root)
            root.mkdir(parents=True)
            entry.write_bytes(sections["FILE"])
            for name, contents in files.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(contents)

        def execute(stage, cmd, reference=None):
            # Validate before CLEAN so a second failure cannot hide the first.
            failed = None
            match = None
            try:
                outcome = invoke(stage, cmd + args, root, timeout, sections.get("STDIN", b""), path_env, env)
                # Optional in-process evidence for the pinned runtime audit.
                # Do not publish raw streams or use the audit to change PASS.
                if observations is not None:
                    observations[stage] = outcome
                if getattr(options, "transcript_digests", False):
                    # Record before comparison so a failure keeps its evidence.
                    mode = "vm" if stage == "exec" else stage
                    result.setdefault("transcripts", {})[mode] = transcript_digest(
                        outcome, base, result["sha256"], mode)
                    if result["sha256"] in TRACE_TESTS:
                        result.setdefault("traces", {})[mode] = trace_digest(
                            outcome, base, result["sha256"], mode, entry)[0]
                if reference is None:
                    try:
                        check_transcript(sections, outcome, root, timeout)
                        match = "MATCH"
                    except ExpectationMismatch:
                        if "XFAIL" not in sections:
                            raise
                        match = "DIFFER"
                else:
                    virtual = stage in ("exec", "embedded") and not (options.local or options.files)
                    try:
                        compare(reference, outcome, root, virtual)
                    except Failure as difference:
                        failed = difference
                        # Do not let a permissive EXPECTF hide an exit, stderr,
                        # cleanup or infrastructure failure. Preserve the diff.
                        if (outcome[0] == reference[0] and outcome[2] == reference[2]
                                and "XFAIL" not in sections):
                            try:
                                check_transcript(sections, outcome, root, timeout)
                                match = "MATCH"
                            except ExpectationMismatch:
                                match = "DIFFER"
                            except (Failure, OSError) as exc:
                                raise Failure(f"{difference} | {exc}") from exc
            except (Failure, OSError) as exc:
                failed = exc
            if sections.get("CLEAN"):
                try:
                    clean = entry.with_suffix(".clean.php")
                    clean.write_bytes(sections["CLEAN"])
                    output = checked("CLEAN", PHP + helper_flags + [clean], root, timeout)
                    if output.strip():
                        raise Failure(f"CLEAN output {output[:300]!r}")
                except (Failure, OSError) as exc:
                    if failed:
                        raise Failure(f"{failed} | {exc}") from exc
                    raise
            if reference is None and match and "XFAIL" in sections:
                result["xfail"] = sections["XFAIL"].strip().decode(errors="replace")[:300]
                result["stock_expectation"] = match
            if reference is not None and match:
                mode = "vm" if stage == "exec" else stage
                result.setdefault("expectations", {})[mode] = match
            if failed:
                raise failed
            return outcome

        if "SKIPIF" in sections:
            reset()
            skip = entry.with_suffix(".skip.php")
            skip.write_bytes(sections["SKIPIF"])
            message = checked("SKIPIF", PHP + helper_flags + [skip], root, timeout).strip()
            if re.match(rb"skip\b", message, re.I):
                return "SKIP", message[:300].decode(errors="replace")
            if message:
                raise Failure(f"unexpected SKIPIF output {message[:300]!r}")

        flags = ini_flags(sections.get("INI", b""), root, options.allow_unlimited_memory,
                          zend_test=result.get("zend_test", False), allow_large=options.allow_large_memory,
                          resource_heavy=getattr(options, "resource_heavy", False), opcache=opcache)
        for setting in flags[1::2]:
            key, _, value = setting.partition("=")
            if embedded:
                check_embedded_setting(key, value)
            if key == "auto_prepend_file":
                name = Path(value).name
                target = path.parent / name
                if target.is_symlink() or not target.is_file():
                    raise Unsupported("missing or symlinked auto_prepend_file")
                files[Path(name)] = target.read_bytes()
                result.setdefault("fixtures", {})[name] = hashlib.sha256(files[Path(name)]).hexdigest()
        path_env = php_path(base, module_flags + flags)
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
                    before = snapshot(base)
                    linked = invoke("link", command, root, timeout)
                    code, out, err = linked
                    if code or err:
                        # Keep a matching refusal separate from an executed embedded pass.
                        diagnostic = refusal_diagnostic(linked, stock, binary, before, base)
                        if diagnostic:
                            result["link_diagnostic"] = diagnostic
                        raise Failure(f"link exit {code}, stdout {out[:300]!r}, stderr {err[:300]!r}")
                    if getattr(options, "auto_extensions", False):
                        # phpc prints the producer's verified module set before linking.
                        selected = re.findall(rb"^Selected PHP extensions: (.*)$", out, re.M)
                        if len(selected) != 1 or not re.fullmatch(rb"[a-z0-9_]+(?:, [a-z0-9_]+)*", selected[0]):
                            raise Failure("missing or invalid embedded extension selection")
                        names = selected[0].decode().split(", ")
                        if names != sorted(set(names)) or not set(names) <= options.sdk_modules:
                            raise Failure("unexpected embedded extension selection")
                        result["selected_extensions"] = names
                    entry.unlink()
                    for name in modules:
                        (root / name).unlink()
                    cmd = [binary]
                elif mode == "vm":
                    pack_flags = ["--local"] if options.local else ["--files"] if options.files else []
                    inputs = list(modules)
                    if options.files:
                        for name in sorted(files):
                            if str(name) not in modules:
                                inputs.extend(["--asset", name])
                    # Complete evidence also proves the refused pack left nothing behind.
                    complete = getattr(options, "transcript_digests", False)
                    before = snapshot(base) if complete else None
                    packed = invoke("pack", [options.phpc, "pack", *pack_flags, entry, bundle, *inputs],
                                    root, timeout, path_env=path_env, case_env=env)
                    code, out, err = packed
                    if code or err:
                        # Keep a matching rejection separate from an executed VM pass.
                        if complete:
                            diagnostic = refusal_diagnostic(packed, stock, bundle, before, base)
                        elif code == 255 and (out or err) and not os.path.lexists(bundle):
                            diagnostic = "MATCH" if packed == stock else "DIFFER"
                        else:
                            diagnostic = None
                        if diagnostic:
                            result["pack_diagnostic"] = diagnostic
                        raise Failure(f"pack exit {code}, stdout {out[:300]!r}, stderr {err[:300]!r}")
                    if options.files:
                        # Only bundled bytes survive. Place the new tree at the
                        # exact location used for the stock comparison.
                        shutil.rmtree(moved)
                        bundle.rename(moved)
                        bundle = moved
                    elif not options.local:
                        entry.unlink()
                    cmd = [options.phpc, "exec", bundle]
                else:
                    cmd = [options.phpc, "run", entry]
                execute("embedded" if mode == "embedded" else cmd[1], cmd, stock)
                result[mode] = "PASS"
            except (Failure, OSError) as exc:
                result[mode] = "FAIL"
                errors.append(f"{mode} {exc}")
        if not errors and "xfail" in result:
            kind = "XFAIL" if result["stock_expectation"] == "DIFFER" else "XPASS"
            return "FAIL", f"{kind} {result['xfail']}"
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
    result["verdict"] = verdict(result)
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local", action="store_true",
                      help="pack against real paths and keep input files")
    mode.add_argument("--files", action="store_true",
                      help="bundle sources and assets, delete the inputs and relocate before exec")
    parser.add_argument("--runtime-includes", action="store_true",
                        help="leave staged includes to Zend at runtime with --local or --files")
    parser.add_argument("--language", action="store_true",
                        help="explicitly select Zend/tests and tests/lang in a trusted --php-src")
    parser.add_argument("--allow-unlimited-memory", action="store_true",
                        help="honor memory_limit=-1 in reviewed tests")
    parser.add_argument("--allow-large-memory", action="store_true",
                        help="honor memory_limit=1G or 2G in reviewed tests")
    parser.add_argument("--resource-heavy", action="store_true",
                        help="enable upstream resource-heavy tests and Zend MM for a serial CLI run")
    parser.add_argument("--zend-test", type=Path, metavar="MODULE",
                        help="load a trusted zend_test shared module for tests declaring it")
    parser.add_argument("--intl", type=Path, metavar="PATH",
                        help="load a trusted intl shared module for tests declaring it")
    parser.add_argument("--opcache", action="store_true",
                        help="enable CLI OPcache for declaring tests and allow file_update_protection=1")
    mode.add_argument("--embedded", action="store_true",
                      help="also link and run an application using PHPC_EMBED_RUNTIME")
    parser.add_argument("--baseline", choices=("host", "sdk"), default="host",
                        help="use PATH or the embedded SDK for stock PHP, run and VM")
    parser.add_argument("--auto-extensions", action="store_true",
                        help="select the embedded extension set and include PHPT EXTENSIONS")
    parser.add_argument("--jobs", type=int, default=1, help="concurrent tests (default 1)")
    parser.add_argument("--timeout", type=float, default=15, help="seconds per subprocess")
    parser.add_argument("--transcript-digests", action="store_true",
                        help="record a SHA-256 of each complete stock and mode transcript")
    parser.add_argument("--progress", action="store_true", help="print progress every 250 cases to stderr")
    parser.add_argument("--json", action="store_true", help="write one JSON report to stdout")
    parser.add_argument("--php-src", type=Path, help="trusted local checkout, select files or use --language")
    parser.add_argument("tests", nargs="*", help="relative PHPT paths (default all bundled fixtures)")
    options = parser.parse_args()
    if options.runtime_includes and not (options.local or options.files):
        parser.error("--runtime-includes requires --local or --files")
    if options.zend_test and options.embedded:
        parser.error("--zend-test cannot load a shared module into the statically linked runtime")
    if options.embedded and (options.intl or options.opcache):
        parser.error("--intl and --opcache cannot load shared modules into the statically linked runtime")
    if options.auto_extensions and not options.embedded:
        parser.error("--auto-extensions requires --embedded")
    if options.embedded and os.environ.get("PHPC_EMBED_RUNTIME"):
        os.environ["PHPC_EMBED_RUNTIME"] = str(Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve())
    if options.baseline == "sdk":
        if not (options.embedded and os.environ.get("PHPC_EMBED_RUNTIME")):
            parser.error("--baseline sdk requires --embedded and PHPC_EMBED_RUNTIME")
        os.environ["PATH"] = os.environ["PHPC_EMBED_RUNTIME"] + "/bin" + os.pathsep + os.environ["PATH"]
    revision = os.environ.get("PHPC_COMPILER_REVISION")
    if revision is not None and not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", revision):
        parser.error("PHPC_COMPILER_REVISION must be a full Git commit hash")
    if options.jobs < 1:
        parser.error("jobs must be positive")
    if options.resource_heavy:
        if options.embedded or options.jobs != 1:
            parser.error("--resource-heavy requires one worker and a non-embedded run")
        os.environ.update(RUN_RESOURCE_HEAVY_TESTS="1", USE_ZEND_ALLOC="1")
    if not math.isfinite(options.timeout) or options.timeout <= 0:
        parser.error("timeout must be positive and finite")
    try:
        options.root = (options.php_src or HERE / "fixtures").resolve(strict=True)
        names = options.tests
        if options.language:
            if not options.php_src or names:
                parser.error("--language requires --php-src and no individual test names")
            for directory in ("Zend/tests", "tests/lang"):
                folder = options.root / directory
                if folder.resolve() != folder or not folder.is_dir():
                    parser.error(f"missing or symlinked language directory: {directory}")
                names.extend(p.relative_to(options.root) for p in folder.rglob("*.phpt"))
        if not names and not options.php_src:
            names = [p.relative_to(options.root) for p in options.root.rglob("*.phpt")]
        paths = select(options.root, names)
        options.phpc = options.phpc.resolve(strict=True)
        if not options.phpc.is_file() or not os.access(options.phpc, os.X_OK):
            raise ValueError(f"not executable: {options.phpc}")
        runtime = fingerprint.runtime(checked, HERE, options.timeout)
        php, version = runtime.pop("php"), runtime["version"]
        extensions = {name.encode() for name in runtime["modules"]}
        if options.embedded:
            sdk = fingerprint.embedded(checked, HERE, options.timeout,
                                       os.environ.get("PHPC_EMBED_RUNTIME"), options.auto_extensions)
            if options.baseline == "sdk" and runtime != sdk["runtime"]:
                raise ValueError("stock PHP does not match SDK baseline")
            options.sdk_modules = set(sdk["runtime"]["modules"]) - {"core"}
        if options.opcache:
            opcache_path, opcache_hash = probe_opcache(extensions, options.timeout)
            extensions.add(b"opcache")
        if options.intl:
            options.intl, intl_hash = probe_module("intl", options.intl, extensions, options.timeout)
            extensions.add(b"intl")
        if options.zend_test:
            options.zend_test, module_hash = probe_zend_test(options.zend_test, extensions, options.timeout)
            extensions.add(b"zend_test")
    except (OSError, ValueError, Failure) as exc:
        parser.error(str(exc))

    report = dict(local=options.local, files=options.files, auto_extensions=options.auto_extensions,
                  php=php, version=version, runtime=runtime, baseline=options.baseline,
                  phpc=str(options.phpc), compiler_revision=revision,
                  phpc_sha256=hashlib.sha256(options.phpc.read_bytes()).hexdigest(),
                  root=str(options.root), timeout=options.timeout, results=[])
    if options.embedded:
        report["sdk"] = sdk
    if options.zend_test:
        report["zend_test"] = str(options.zend_test)
        report["zend_test_sha256"] = module_hash
    if options.intl:
        report["intl"] = str(options.intl)
        report["intl_sha256"] = intl_hash
    if options.opcache:
        report["opcache"] = str(opcache_path)
        report["opcache_sha256"] = opcache_hash
    if options.allow_large_memory:
        report["allow_large_memory"] = True
    for key in ("RUN_RESOURCE_HEAVY_TESTS", "USE_ZEND_ALLOC"):
        if key in os.environ:
            report.setdefault("resource_env", {})[key] = os.environ[key]
    if options.resource_heavy:
        report["resource_heavy"] = True
    if options.runtime_includes:
        report["runtime_includes"] = True
    if options.transcript_digests:
        report["transcript_digests"] = True
    if not options.json:
        mode = "local" if options.local else "files" if options.files else "relocatable"
        print(f"PHP {version} ({php}) | {options.phpc} | {options.root} | VM {mode}", flush=True)
    task = partial(evaluate, options=options, extensions=extensions)
    with ThreadPoolExecutor(max_workers=options.jobs) as pool:
        for row in pool.map(task, paths):
            report["results"].append(row)
            done = len(report["results"])
            if options.progress and (done % 250 == 0 or done == len(paths)):
                counts = Counter(item["status"] for item in report["results"])
                print(f"{version} {done}/{len(paths)} {dict(counts)}", file=sys.stderr, flush=True)
            if not options.json:
                outcomes = " ".join(f"{m}={row[m]}" for m in modes(options.embedded) if m in row)
                detail = row["verdict"] if row["verdict"] != row["status"] else ""
                fields = (row["status"], detail, row["test"], outcomes, row.get("reason"))
                print(" ".join(filter(None, fields)), flush=True)

    counts = Counter(row["status"] for row in report["results"])
    report["summary"] = {"selected": len(paths), **{s: counts[s] for s in STATUSES}}
    report["verdicts"] = totals(report["results"])
    report["jobs"] = options.jobs
    report["allow_unlimited_memory"] = options.allow_unlimited_memory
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
        print("Verdicts", " ".join(f"{k}={v}" for k, v in report["verdicts"].items()))
    return int(bool(counts["FAIL"] or not counts["PASS"]))


if __name__ == "__main__":
    sys.exit(main())
