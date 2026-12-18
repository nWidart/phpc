"""Narrow adapters for reviewed PHPTs outside the ordinary CLI profile."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import phpt


def request(parts):
    query = parts.get("GET", b"").strip().decode("ascii")
    env = dict(REDIRECT_STATUS="1", REQUEST_METHOD="GET", QUERY_STRING=query)
    body = b""
    if "POST_RAW" in parts:
        header, sep, body = parts["POST_RAW"].partition(b"\n\n")
        if not sep or query or not header.startswith(b"Content-type: multipart/form-data, boundary="):
            raise phpt.Unsupported("unsupported POST_RAW framing")
        env.update(REQUEST_METHOD="POST", CONTENT_TYPE=header.split(b": ", 1)[1].decode("ascii"),
                   CONTENT_LENGTH=str(len(body)))
    return env, body


def response(output, expected):
    headers, sep, body = output.partition(b"\r\n\r\n")
    if not sep:
        raise phpt.Failure(f"missing CGI headers: {output[:160]!r}")
    for line in expected.splitlines():
        if line.strip() not in headers.splitlines():
            raise phpt.Failure(f"missing response header {line!r} in {headers[:300]!r}")
    return body


def evaluate(path, options, row):
    profile = options.profile
    data = path.read_bytes()
    parts = phpt.parse(data, path, extra={"GET", "POST_RAW", "EXPECTHEADERS", "PHPDBG"})
    with tempfile.TemporaryDirectory(prefix="phpt-sapi-") as tmp:
        base = Path(tmp).resolve()
        root = base / "work"
        entry = root / path.with_suffix(".php").name
        bundle = base / "bundle"
        env, stdin = {}, b""
        flags = []
        timeout = options.timeout
        if profile == "cgi":
            env, stdin = request(parts)
            flags.extend(["-d", "html_errors=0", "-d", "display_errors=1"])
        elif profile == "phpdbg":
            stdin = parts["PHPDBG"]
        else:
            flags.extend(phpt.OPCACHE_FLAGS)
            flags.extend(["-d", f"opcache.lockfile_path={base}"])
        if profile == "opcache":
            # Pinned INI only. Keep the loader's settings intact for packing.
            for line in parts["INI"].decode().splitlines():
                if line not in {"opcache.enable=1", "opcache.enable_cli=1",
                                "opcache.enable_cli=0", "opcache.file_cache_only=0"}:
                    raise phpt.Unsupported(f"unreviewed setting {line}")
                flags.extend(["-d", line])
        else:
            flags.extend(phpt.ini_flags(parts.get("INI", b"")))
        config = [phpt.php_executable(), profile, options.sapi, env, flags]
        (base / "config.json").write_text(json.dumps(config))
        wrapper = base / "php"
        wrapper.write_bytes(f"#!{sys.executable} -B\n".encode() + Path(__file__).with_name("adapter.py").read_bytes())
        wrapper.chmod(0o700)
        search = str(base) + os.pathsep + os.environ["PATH"]
        root.mkdir()
        if "SKIPIF" in parts:
            skip = root / "skip.php"
            skip.write_bytes(parts["SKIPIF"])
            msg = phpt.checked("SKIPIF", phpt.PHP + [skip], root, timeout).strip()
            if msg.lower().startswith(b"skip"):
                return "SKIP", msg.decode(errors="replace")
            if msg:
                raise phpt.Failure(f"SKIPIF output {msg[:150]!r}")
        for stage, cmd in (("stock", phpt.PHP + ["-f", entry, "--"]),
                           ("run", [options.phpc, "run", entry]),
                           ("vm", [options.phpc, "exec", bundle])):
            shutil.rmtree(root)
            root.mkdir()
            entry.write_bytes(parts["FILE"])
            if stage == "vm":
                if "opcache.enable_cli=0" in flags:
                    return "UNSUPPORTED", "VM requires CLI OPcache, stock and run matched"
                phpt.checked("pack", [options.phpc, "pack", "--local", entry, bundle], root, timeout,
                             path_env=search)
                if profile != "phpdbg":
                    entry.unlink()
            result = phpt.invoke(stage, cmd, root, timeout, stdin, search)
            if "CLEAN" in parts:
                clean = root / "clean.php"
                clean.write_bytes(parts["CLEAN"])
                if phpt.checked("CLEAN", phpt.PHP + [clean], root, timeout).strip():
                    raise phpt.Failure("unexpected CLEAN output")
            if stage == "stock":
                code, out, err = stock = result
                if err:
                    raise phpt.Failure(f"stock stderr {err[:250]!r}")
                if profile == "cgi":
                    out = response(out, parts.get("EXPECTHEADERS", b""))
                phpt.check_expectation(parts, out, root, timeout)
                row["stock_exit"] = code
            else:
                row[stage] = "FAIL"
                if profile == "phpdbg" and stage == "vm":
                    # Preserve line numbers for the debugger's listing while
                    # making a silent fallback to compiling the file fail.
                    source = parts["FILE"]
                    if not source.startswith(b"<?php\n"):
                        raise phpt.Failure("expected PHP opening line")
                    entry.write_bytes(b"<?php throw new Error('source executed');" + source[5:])
                    control = phpt.invoke("source control", cmd, root, timeout, stdin, search)
                    phpt.compare(result, control, root, False)
                    row["source_control"] = "PASS"
                try:
                    phpt.compare(stock, result, root, False)
                except phpt.Failure as diff:
                    if profile == "phpdbg" and stage == "vm" and result[::2] == stock[::2]:
                        try:
                            phpt.check_expectation(parts, result[1], root, timeout)
                            row["expectations"] = {"vm": "MATCH"}
                        except phpt.ExpectationMismatch:
                            row["expectations"] = {"vm": "DIFFER"}
                    raise phpt.Failure(f"{stage} {diff}") from diff
                row[stage] = "PASS"
        return "PASS", ""
