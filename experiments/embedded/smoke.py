"""Consume a trusted SDK archive, then check only the moved applications."""
import argparse
import hashlib
import http.client
import json
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile

MAC = sys.platform == "darwin"
if not __debug__:
    raise SystemExit("SDK checks require Python assertions, unset PYTHONOPTIMIZE")

ENV = {"PATH": "", "PHPC_TRACE": "1", "PHPC_VM_TRACE": "1"}
FIXTURE = """<?php
declare(strict_types=1);
function add(int $a, int $b): int { return $a + $b; }
$curl = curl_init('file:///etc/hosts');
curl_setopt($curl, CURLOPT_RETURNTRANSFER, true);
if (!curl_exec($curl)) exit('curl failed');
try {
    new PDO('mysql:unix_socket=/__phpc_missing_socket__');
} catch (PDOException $e) {
    if ($e->getCode() != 2002) exit('wrong MySQL driver');
}
echo add(40, 2), ' ', implode(',', PDO::getAvailableDrivers());
try { add(PHP_INT_MAX, 1); } catch (TypeError $e) { echo ' replay'; }
"""


def libraries(binary, curl=False):
    tool = ["otool", "-L"] if MAC else ["ldd"]
    output = subprocess.check_output([*tool, binary], text=True)
    print(output, flush=True)
    if MAC:
        for line in output.splitlines()[1:]:
            assert line.strip().startswith(("/usr/lib/", "/System/Library/")), line
    else:
        assert "not found" not in output and "libphp" not in output
        for path in re.findall(r"=> (/\S+)", output):
            assert path.startswith(("/lib/", "/usr/lib/")), path
    if curl:
        assert "libcurl." in output


def negative_checks(sdk, app, env):
    compiler = sdk / "bin/phpc"
    manifest = sdk / "sdk.json"
    original = manifest.read_bytes()

    def reject(expected, *args, **changes):
        result = subprocess.run([compiler, "build", "--web", *args, "-o", "failed"],
                                cwd=app, env=dict(env, **changes), capture_output=True, text=True)
        assert result.returncode and expected in result.stderr, result
        assert not (app / "failed").exists()

    (app / "index.php").write_text("<?php echo 1;")
    for field, value, message in [
            ("arch", "wrong", "expected web SDK"),
            ("platform", "wrong", "expected web SDK"),
            ("php_abi", "zts", "NTS"),
            ("phpc", "wrong", "compiler"),
            ("sha256", {}, "missing checksum"),
            ("extensions", [], "registry"),
            ("web_library", "old.a", "Rust web library"),
            ("web_library_version", "wrong", "Rust web library"),
            ("site_entry", "phpc_site_wrong", "Rust web library")]:
        manifest.write_text(json.dumps({**json.loads(original), field: value}))
        reject(message)
    manifest.write_bytes(original)
    reject("unset PHPC_SERVER_LIB", PHPC_SERVER_LIB="stale.a")
    for name in ["libphpc_server_v1.a", "libphpc.a", "producer.o", "modules.tsv",
                 "include/php/main/php.h", "lib/php/extensions/no-debug-non-zts-20240924/opcache.so"]:
        file = sdk / name
        before = file.read_bytes()
        file.write_bytes(before + b"x")
        reject("checksum mismatch for " + name)
        file.write_bytes(before)

    # Requiring a missing extension through Composer must fail even without
    # --auto-extensions. Discovery should not execute vendor scripts.
    vendor = app / "vendor"
    (vendor / "composer").mkdir(parents=True)
    for name in ["autoload.php", "composer/ClassLoader.php", "composer/autoload_real.php",
                 "composer/autoload_static.php"]:
        (vendor / name).write_text("<?php")
    composer = app / "composer.json"
    composer.write_text('{"name":"test/web","require":{"ext-unsupported":"*"}}')
    for args in [[], ["--auto-extensions"]]:
        reject("test/web requires unavailable ext-unsupported", *args)
    composer.unlink()
    shutil.rmtree(vendor)
    (app / "index.php").write_text("<?php new PDO('pgsql:host=localhost');")
    for args in [[], ["--auto-extensions"]]:
        reject("unsupported PDO driver pgsql", *args)
    (app / "index.php").write_text("<?php \\PDO::connect('sqlsrv:server=localhost');")
    reject("unsupported PDO driver sqlsrv")


def build(dist, output):
    archive, = dist.glob("phpc-web-sdk-*.tar.gz")
    expected = Path(f"{archive}.sha256").read_text().split()
    assert expected == [hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name]
    output.mkdir()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work).resolve()
        subprocess.run(["tar", "-xzf", archive, "-C", root], check=True)
        sdk = (root / archive.name[:-7]).rename(root / "relocated")
        libraries(sdk / "bin/phpc")
        libraries(sdk / "bin/php", curl=True)
        libraries(next(sdk.glob("lib/php/extensions/*/opcache.so")))
        env = {"PHPC_EMBED_RUNTIME": str(sdk), "PATH": "/usr/bin:/bin"}
        app = root / "app"
        app.mkdir()
        negative_checks(sdk, app, env)
        entry = app / "index.php"
        for name, args in [("plain", ["--auto-extensions"]), ("full", []),
                           ("selected", ["--auto-extensions"])]:
            entry.write_text("<?php echo 'zero native';" if name == "plain" else FIXTURE)
            subprocess.run([sdk / "bin/phpc", "build", "--web", *args, "-o", output / name],
                           cwd=app, env=env, check=True)
        entry.write_text("<?php $db = new PDO(getenv('DSN')); echo $db->query('SELECT 42')->fetchColumn();")
        result = subprocess.run([sdk / "bin/phpc", "standalone", "--embedded", "--auto-extensions",
                                 "--extension", "pdo_sqlite", entry, output / "cli"],
                                cwd=app, env=env, check=True, stderr=subprocess.PIPE, text=True)
        assert 'dynamic PDO driver' in result.stderr and 'linking ["sqlite"]' in result.stderr, result


def check(output):
    with tempfile.TemporaryDirectory() as work:
        for name in ["plain", "full", "selected", "cli"]:
            binary = Path(work) / f"moved {name}"
            shutil.copyfile(output / name, binary)
            binary.chmod(0o755)
            libraries(binary, curl=name in ("selected", "full"))
            cmd = [binary]
            if MAC:
                cmd = ["/usr/bin/sandbox-exec", "-p",
                       '(version 1)(allow default)(deny file-read* (subpath "/opt/homebrew") (subpath "/usr/local"))',
                       binary]
            if name == "cli":
                assert subprocess.check_output(cmd, cwd=work, env=dict(ENV, DSN="sqlite::memory:")) == b"42"
                continue
            with subprocess.Popen([*cmd, "--port", "0"], cwd=work, env=ENV,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as server:
                try:
                    assert select.select([server.stdout], [], [], 30)[0], "no readiness"
                    line = server.stdout.readline()
                    match = re.search(rb"http://127\.0\.0\.1:(\d+)", line)
                    assert match, line
                    client = http.client.HTTPConnection("127.0.0.1", int(match[1]), timeout=10)
                    client.request("GET", "/")
                    response = client.getresponse()
                    body = response.read()
                    client.close()
                    expected = {"plain": b"zero native", "full": b"42 mysql,sqlite replay",
                                "selected": b"42 mysql replay"}
                    assert response.status == 200 and body == expected[name], (response.status, body)
                finally:
                    server.terminate()
                    try:
                        _, trace = server.communicate(timeout=10)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        raise
                    print(name, trace.decode())
                assert server.returncode == 0 and b"phpc_vm index.php" in trace
                if name == "plain":
                    assert b"phpc_native" not in trace
                else:
                    assert b"phpc_native_0 native" in trace and b"phpc_native_0 fallback" in trace


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("applications", type=Path)
    parser.add_argument("--build-from", type=Path)
    args = parser.parse_args()
    if args.build_from:
        build(args.build_from.resolve(), args.applications.resolve())
    else:
        check(args.applications.resolve())
