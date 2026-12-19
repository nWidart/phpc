"""Compare literal diagnostics and writes without changing the PHPT verdict."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import phpt

UPSTREAM = "ext/standard/tests/array/bug26458.phpt"
SHA256 = "ab94fcd3318a98040d829718ceccb4bc223a68d19235c294b0aecff5c045b07f"
TIMEOUT = 30


def reviewed_case():
    root = Path(os.environ["PHP_SRC"]).resolve(strict=True)
    path = root / UPSTREAM
    data = path.read_bytes()
    if path.resolve() != path or hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("unexpected PHP 8.4.29 input")
    return phpt.parse(data)


def requests(site, expected):
    with subprocess.Popen([site, "--port", "0", "--workers", "1"], cwd=site.parent,
                          env={"PATH": ""}, stdout=subprocess.PIPE, start_new_session=True) as server:
        try:
            if not select.select([server.stdout], [], [], TIMEOUT)[0]:
                raise TimeoutError("no readiness message")
            line = server.stdout.readline()
            match = re.fullmatch(rb"Listening on http://127\.0\.0\.1:(\d+)\n", line)
            if not match:
                raise ValueError(f"server startup failed: {line!r}")
            worker = None
            for number in range(1, 4):
                client = http.client.HTTPConnection("127.0.0.1", int(match[1]), timeout=TIMEOUT)
                try:
                    client.request("GET", "/")
                    response = client.getresponse()
                    pid = response.getheader("X-Worker")
                    body = response.read()
                    if not pid or not pid.isdecimal() or (worker and pid != worker):
                        raise ValueError("missing or changed worker PID")
                    worker = pid
                    if response.status != 200 or body != expected:
                        raise ValueError(f"request {number}: HTTP {response.status}, {body!r}")
                    print(f"request {number}: worker {pid}, exact stock body")
                finally:
                    client.close()
        finally:
            server.terminate()
            try:
                server.wait(5)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                raise
    if server.returncode:
        raise ValueError(f"server exit {server.returncode}")


def compare(phpc, base, name, source, sections=None):
    work, moved = base / "work", base / "moved"
    work.mkdir()
    moved.mkdir()
    entry = work / "index.php"
    entry.write_bytes(source)
    print(name)
    stock = phpt.checked("stock", [*phpt.PHP, entry], work, TIMEOUT)
    print(f"  stock: {stock!r}")
    if not stock:
        raise ValueError("empty reference")
    if sections:
        phpt.check_expectation(sections, stock, work, TIMEOUT)

    differences = []
    def check(mode, command, cwd=work):
        output = phpt.checked(mode, command, cwd, TIMEOUT)
        if output != stock:
            differences.append(mode)
            print(f"  {mode}: DIFFER {output!r}")
        else:
            print(f"  {mode}: exact")
        if sections:
            phpt.check_expectation(sections, output, cwd, TIMEOUT)

    opcache = [*phpt.PHP, "-d", "zend_extension=opcache", "-d", f"opcache.lockfile_path={base}",
               "-d", "opcache.file_update_protection=0", "-d", "opcache.validate_timestamps=0"]
    check("disabled", [*opcache, "-d", "opcache.enable_cli=0", entry])
    opcache += ["-d", "opcache.enable_cli=1"]
    check("shared", [*opcache, entry])
    for label, flags in [("file", []), ("no-opt", ["-d", "opcache.optimization_level=0"])]:
        cache = base / label
        cache.mkdir()
        command = [*opcache, *flags, "-d", "opcache.file_cache_only=1",
                   "-d", f"opcache.file_cache={cache}", entry]
        check(label + "-cold", command)
        # A cache miss on the second invocation must fail, even for equal outputs.
        entry.write_bytes(b"<?php exit(88);")
        check(label + "-warm", command)
        entry.write_bytes(source)

    check("run", [phpc, "run", entry])
    bundle, app = base / "test.vm", base / "app"
    phpt.checked("pack", [phpc, "pack", entry, bundle], work, TIMEOUT)
    phpt.checked("link", [phpc, "standalone", "--embedded", entry, app], work, TIMEOUT)
    if name == "writes":
        phpt.checked("web", [phpc, "build", "--web", "index.php", "-o", "../site"], work, TIMEOUT)
        (base / "site").rename(moved / "site")
    shutil.rmtree(work)
    bundle.rename(moved / "test.vm")
    app.rename(moved / "app")
    check("vm", [phpc, "exec", moved / "test.vm"], moved)
    check("embedded", [moved / "app"], moved)
    if name == "writes":
        requests(moved / "site", stock)
    return differences


def main():
    sections = reviewed_case()
    phpc = Path(os.environ["PHPC"]).resolve(strict=True)
    sdk = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve(strict=True)
    os.environ["PATH"] = str(sdk / "bin") + os.pathsep + os.environ["PATH"]
    if Path(phpt.php_executable()) != (sdk / "bin/php").resolve(strict=True):
        raise ValueError("SDK PHP missing")
    if phpt.checked("version", [*phpt.PHP, "-r", "echo PHP_VERSION;"], HERE, TIMEOUT) != b"8.4.29":
        raise ValueError("requires PHP 8.4.29")

    cases = {
        "bug26458": sections["FILE"],
        "array": b"<?php debug_zval_dump([1]);",
        "append": b"<?php $a = []; $a[] = 1; debug_zval_dump($a);",
        "string": b'<?php debug_zval_dump("Hello world");',
        "element": b'<?php $a = ["Hello world"]; debug_zval_dump($a[0]);',
        "concat": b'<?php $s = ""; $s .= "Hello"; $s .= " world"; debug_zval_dump($s);',
        "writes": (HERE / "writes.php").read_bytes(),
    }
    failures = {}
    for name, source in cases.items():
        with tempfile.TemporaryDirectory() as tmp:
            diff = compare(phpc, Path(tmp).resolve(), name, source,
                           sections if name == "bug26458" else None)
            if diff:
                failures[name] = diff
    print("Strict differences from stock:", json.dumps(failures))
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, phpt.Failure, phpt.Unsupported) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
