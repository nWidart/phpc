"""Build and test one native web image pair using a trusted SDK directory."""
import argparse
from contextlib import ExitStack
import http.client
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
SECRET = b"phpc-docker-test-secret"
SOURCE = b"phpc-docker-source-canary"
if not __debug__:
    raise SystemExit("Docker checks require Python assertions, unset PYTHONOPTIMIZE")


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def clean(*args):
    subprocess.run(["docker", *args], check=False)


def audit(image, runtime, archive):
    # Inspect the saved config (including history) and every layer. Deleting
    # a leaked file in a later RUN does not remove it from an image.
    docker("save", "-o", archive, image)
    with tarfile.open(archive) as saved:
        manifest, = json.load(saved.extractfile("manifest.json"))
        config = saved.extractfile(manifest["Config"]).read()
        assert SECRET not in config and SOURCE not in config
        meta = json.loads(config)
        assert meta["config"]["Entrypoint"] == ["/app/site"]
        assert meta["config"]["Healthcheck"]["Test"] == ["CMD", "/app/site", "healthcheck"]
        base = json.loads(docker("image", "inspect", runtime))[0]
        assert meta["rootfs"]["diff_ids"][:-1] == base["RootFS"]["Layers"]
        added = []
        for layer in manifest["Layers"]:
            with tarfile.open(fileobj=saved.extractfile(layer), mode="r|*") as files:
                for file in files:
                    path = Path(file.name)
                    if layer == manifest["Layers"][-1] and not file.isdir():
                        added.append(str(path))
                    assert not path.name.endswith((".php", ".phar")), path
                    assert path.name not in {".env", "composer.json", "composer.lock", "node_modules"}, path
                    if "bin" in path.parts:
                        assert not re.fullmatch(
                            r"(php[c0-9.]*|composer|node(js)?|npm|cc|gcc|g\+\+|clang|cargo|rustc)(-[0-9.]+)?",
                            path.name), path
                    if file.isfile():
                        data = files.extractfile(file).read()
                        assert SECRET not in data and SOURCE not in data, path
        assert added == ["app/site"], added


def serve(image, name, volume, options):
    with ExitStack() as cleanup:
        docker("run", "-d", "--name", name, *options, "-v", f"{volume}:/var/lib/phpc",
               "-p", "127.0.0.1::8080", "--health-interval=1s", image)
        cleanup.callback(clean, "rm", "-f", name)
        try:
            assert docker("inspect", "-f", "{{.HostConfig.ReadonlyRootfs}}", name) == "true"
            for _ in range(60):
                status = docker("inspect", "-f", "{{.State.Health.Status}}", name)
                if status == "healthy":
                    break
                time.sleep(0.5)
            assert status == "healthy", status
            docker("exec", name, "/app/site", "healthcheck")
            docker("exec", name, "sh", "-ec", """
                test "$(id -u)" = 10001
                test "$PHPC_STATE_DIR" = /var/lib/phpc
                test "$(stat -c '%u:%g:%a' "$PHPC_STATE_DIR")" = 10001:10001:700
                test -s /etc/ssl/certs/ca-certificates.crt
                touch /tmp/probe
                set -- $(cat /proc/1/task/1/children)
                test "$#" -eq 2
            """)
            libs = docker("exec", name, "ldd", "/app/site")
            print(libs)
            assert "not found" not in libs and "libcurl." in libs and "libsqlite3." in libs
            port = docker("port", name, "8080/tcp").split(":")[-1]
            client = http.client.HTTPConnection("127.0.0.1", int(port), timeout=5)
            client.request("GET", "/visits")
            response = client.getresponse()
            body = response.read()
            assert response.status == 200 and body == b"/visits 1", (response.status, body)
            docker("stop", "--signal", "SIGTERM", "--timeout", "10", name)
            assert docker("wait", name) == "0"
        finally:
            logs = docker("logs", name)
            print(logs)
        assert "Listening on http://0.0.0.0:8080" in logs


def check_shutdown(image, name, options):
    # Keep PID 1 alive so container teardown cannot hide orphaned workers.
    logs = docker("run", "--rm", "--name", name, *options, "--entrypoint", "bash",
                  "-e", "PHPC_HOST=127.0.0.1", "-e", "PORT=8765", "-e", "PHPC_WORKERS=1",
                  "-e", "PHPC_STATE_DIR=/tmp/state", image, "-ec", """
        mkdir -m 700 "$PHPC_STATE_DIR"
        /app/site &
        parent=$!
        for i in $(seq 100); do
            /app/site healthcheck 2>/dev/null && break
            sleep 0.1
        done
        /app/site healthcheck
        set -- $(cat /proc/$parent/task/$parent/children)
        test "$#" -eq 1
        grep -aq -- --phpc-worker /proc/$1/cmdline
        exec 3<>/dev/tcp/127.0.0.1/8765
        printf 'GET /override HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n' >&3
        grep '^HTTP/1.1 200 ' <&3
        test -s "$PHPC_STATE_DIR/app.sqlite"
        kill -TERM "$parent"
        wait "$parent"
        test ! -e /proc/$1
    """)
    assert "Listening on http://127.0.0.1:8765" in logs, logs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--export", type=Path, help="save tested base images for the release job")
    parser.add_argument("--first-page", action="store_true", help="test both starters on a native Linux host")
    parser.add_argument("--operations", action="store_true", help="exercise the deployed worker pool")
    args = parser.parse_args()
    version = "v" + re.search(r'^version = "([^"]+)"', (HERE.parent / "Cargo.toml").read_text(), re.M)[1]
    name = "phpc-web-" + uuid.uuid4().hex[:12]
    builder, runtime, app = [f"{name}:{tag}" for tag in ("builder", "runtime", "app")]
    with ExitStack() as cleanup:
        work = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
        for stage, tag in [("builder", builder), ("runtime", runtime)]:
            docker("build", "--provenance=false", "--target", stage, "-t", tag, "-f",
                   HERE / "Dockerfile", "--build-arg", f"VERSION={version}", args.dist)
            cleanup.callback(clean, "image", "rm", tag)
        context = shutil.copytree(HERE / "fixture", work / "app")
        (context / ".env").write_bytes(SECRET)
        docker("build", "--provenance=false", "-t", app, "--build-arg", f"BUILDER={builder}",
               "--build-arg", f"RUNTIME={runtime}", context)
        cleanup.callback(clean, "image", "rm", app)
        audit(app, runtime, work / "site.tar")
        volume = docker("volume", "create", name)
        cleanup.callback(clean, "volume", "rm", volume)
        options = ["--cpus=1", "--memory=192m", "--pids-limit=32", "--read-only",
                   "--tmpfs", "/tmp:mode=1777,size=64m", "--cap-drop=ALL", "--security-opt=no-new-privileges"]
        serve(app, name, volume, options)
        check_shutdown(app, name, options)
        if args.operations:
            operations = HERE.parent / "tests/web_release/operations.py"
            subprocess.run([sys.executable, "-Bu", operations, builder, runtime], check=True)
        if args.first_page:
            tests = HERE.parent / "tests/web_release"
            dist = work / "starters"
            subprocess.run([sys.executable, "-B", tests / "local.py", args.dist, builder, runtime, dist],
                           check=True)
            for mode in ["compose", "docker"]:
                subprocess.run([sys.executable, "-B", tests / "check.py", mode, dist], check=True)
        if args.export:
            args.export.mkdir(parents=True, exist_ok=True)
            for tag in [builder, runtime]:
                docker("save", "-o", args.export / (tag.split(":")[1] + ".tar"), tag)


if __name__ == "__main__":
    main()
