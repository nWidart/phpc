"""Replay a pinned subset of the remaining language PHPTs on a suitable local build."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import phpt
import special


PROFILES = {"int32", "linux", "debug", "stack", "skip", "cgi", "phpdbg", "opcache"}
COUNTS = {"8.3.38": 45, "8.4.29": 49}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(version):
    if version not in COUNTS:
        raise ValueError(f"unreviewed PHP version {version}")
    rows = {}
    for line in (HERE / f"php-{version}.txt").read_text().splitlines():
        profile, sha, name = line.split()
        if profile not in PROFILES or name in rows or len(bytes.fromhex(sha)) != 32:
            raise ValueError(f"bad manifest entry {line}")
        rows[name] = (profile, sha)
    if len(rows) != COUNTS[version]:
        raise ValueError("incomplete manifest")
    return rows


def selection(root, version, profile):
    selected = {name: sha for name, (group, sha) in manifest(version).items() if group == profile}
    if not selected:
        raise ValueError(f"no {profile} cases in {version}")
    paths = phpt.select(root, selected)
    for path in paths:
        name = str(path.relative_to(root))
        if name not in selected or digest(path) != selected[name]:
            raise ValueError(f"unreviewed file {path}")
    return paths


def check_build(profile, info):
    if profile == "int32" and info["int_size"] != 4:
        raise ValueError("int32 requires a genuine 32-bit PHP build")
    if profile == "linux" and (info["os"] != "Linux" or info["int_size"] != 8):
        raise ValueError("linux requires a 64-bit Linux build")
    if profile == "debug" and (not info["debug"] or {"mbstring", "readline"} & set(info["modules"])):
        raise ValueError("debug requires PHP_DEBUG without mbstring or readline")


def setup_sapi(options, base, version):
    cgi = options.profile == "cgi"
    binary = shutil.which("php-cgi" if cgi else "phpdbg")
    if not binary:
        raise ValueError(f"missing {options.profile} executable")
    options.sapi = str(Path(binary).resolve())
    script = base / "probe.php"
    script.write_text("<?php echo PHP_VERSION, '/', PHP_SAPI;")
    identity = phpt.checked("SAPI", [options.sapi, "-n", "-q" if cgi else "-qrr", script],
                            base, options.timeout)
    expected = version + ("/cgi-fcgi" if cgi else "/phpdbg")
    if identity != expected.encode():
        raise ValueError(f"expected {expected}, got {identity!r}")
    if cgi:
        # The request-parsing test starts CGI with a replacement environment.
        wrapper = base / "cgi"
        wrapper.write_text(f"#!/bin/sh\nexport TMPDIR={shlex.quote(str(base))}\n"
                           f'exec {shlex.quote(options.sapi)} "$@"\n')
        wrapper.chmod(0o700)
        os.environ["TEST_PHP_CGI_EXECUTABLE"] = str(wrapper)


def run(options, base):
    probe = """echo json_encode(['version'=>PHP_VERSION,'os'=>PHP_OS_FAMILY,'int_size'=>PHP_INT_SIZE,
        'debug'=>PHP_DEBUG, 'modules'=>get_loaded_extensions(), 'binary'=>PHP_BINARY]);"""
    info = json.loads(phpt.checked("PHP", phpt.PHP + ["-r", probe], HERE, options.timeout))
    profile, version = options.profile, info["version"]
    check_build(profile, info)
    paths = selection(options.root, version, profile)
    info["php_sha256"] = digest(Path(info["binary"]))
    info["phpc_sha256"] = digest(options.phpc)
    extensions = {s.lower().encode() for s in info["modules"]}
    if profile in ("stack", "debug") or (profile == "skip" and version == "8.4.29"):
        if not options.zend_test:
            raise ValueError("this profile requires --zend-test MODULE")
        options.zend_test, info["zend_test_sha256"] = phpt.probe_zend_test(
            options.zend_test, extensions, options.timeout)
        extensions.add(b"zend_test")
    elif options.zend_test:
        raise ValueError("unexpected --zend-test")
    if profile == "stack":
        os.environ["STACK_LIMIT_DEFAULTS_CHECK"] = "1"
    if profile in ("cgi", "phpdbg"):
        setup_sapi(options, base, version)
        info["sapi"] = options.sapi
        info["sapi_sha256"] = digest(Path(options.sapi))
    if profile == "opcache":
        _, info["opcache_sha256"] = phpt.probe_opcache(extensions, options.timeout)
    options.local, options.files, options.runtime_includes = True, False, True
    options.allow_unlimited_memory = profile == "linux"
    options.allow_large_memory = False
    rows = []
    for path in paths:
        if profile not in ("cgi", "phpdbg", "opcache") or path.name == "oom_request_parsing.phpt":
            rows.append(phpt.evaluate(path, options, extensions))
            continue
        row = dict(test=str(path.relative_to(options.root)), sha256=digest(path))
        try:
            status, reason = special.evaluate(path, options, row)
        except phpt.Unsupported as exc:
            status, reason = "UNSUPPORTED", str(exc)
        except (OSError, phpt.Failure) as exc:
            status, reason = "FAIL", str(exc)
        row["status"] = status
        if reason:
            row["reason"] = reason
        row["verdict"] = phpt.verdict(row)
        rows.append(row)
    counts = Counter(r["status"] for r in rows)
    return dict(profile=profile, environment=info, local=True, results=rows,
                summary={"selected": len(rows), **{s: counts[s] for s in phpt.STATUSES}},
                verdicts=phpt.totals(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=sorted(PROFILES))
    parser.add_argument("--php-src", dest="root", required=True, type=Path)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    parser.add_argument("--zend-test", type=Path)
    parser.set_defaults(timeout=90, sapi=None)
    options = parser.parse_args()
    try:
        options.root = options.root.resolve(strict=True)
        options.phpc = options.phpc.resolve(strict=True)
        with tempfile.TemporaryDirectory() as tmp:
            report = run(options, Path(tmp).resolve())
    except (OSError, ValueError, phpt.Failure) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))
    return int(report["summary"]["PASS"] != report["summary"]["selected"])


if __name__ == "__main__":
    sys.exit(main())
