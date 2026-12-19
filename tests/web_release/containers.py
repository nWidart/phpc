"""Install a downloaded starter, rebuild with a visible change and roll back."""
from contextlib import ExitStack
import os
import shutil
import socket
import subprocess
from time import monotonic
import uuid

from application import edit, record, unpack
from journey import page, register, returning


def check(root, app, view, kind, config, dist, mode):
    compose = mode == "compose"
    project = "inbox-" + uuid.uuid4().hex[:12]
    image = project + "-app:latest"
    old = project + "-app:previous"
    new = project + "-app:updated"
    volume = project + "_state"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    env.update(COMPOSE_DISABLE_ENV_FILE="1", PHPC_PUBLISH_PORT=str(port), PORT="8080")
    stack = ["compose", "-p", project, "-f", "compose.yaml"]

    def docker(*args, check=True):
        return subprocess.run(["docker", *args], cwd=app, env=env, check=check,
                              stdout=subprocess.PIPE, text=True).stdout.strip()

    def build(*flags):
        if compose:
            docker(*stack, "build", *flags)
        else:
            docker("build", *flags, "-t", image, ".")

    def start():
        if compose:
            docker(*stack, "up", "-d", "--no-build", "--force-recreate")
            return docker(*stack, "ps", "-q", "app")
        return docker("run", "-d", "--name", project, "--read-only",
                      "--tmpfs", "/tmp:mode=1777,size=64m", "--cap-drop=ALL",
                      "--security-opt=no-new-privileges", "--env-file", ".env.docker",
                      "-v", volume + ":/var/lib/phpc", "-p", f"127.0.0.1:{port}:8080", image)

    install = monotonic()
    starter = unpack(dist / f"phpc-docker-{kind}.tar.gz", root)
    for name in ["Dockerfile", ".dockerignore", "compose.yaml", ".env.docker.example"]:
        assert not (app / name).exists()
        shutil.copy(starter / name, app)
    config["APP_URL"] = f"http://127.0.0.1:{port}"
    settings = app / ".env.docker"
    settings.touch(mode=0o600)
    settings.write_text("".join(f"{key}={value}\n" for key, value in config.items()))

    with ExitStack() as cleanup:
        cleanup.callback(docker, "image", "rm", image, old, new, check=False)
        if compose:
            cleanup.callback(docker, *stack, "down", "-v")
        else:
            docker("volume", "create", volume)
            cleanup.callback(docker, "volume", "rm", volume)
            cleanup.callback(docker, "rm", "-f", project, check=False)
        before = monotonic()
        build("--no-cache")
        container = start()
        try:
            page(port, {}, "A")
            record("cold", before)
            record("install", install)
            clients = register(port)
            docker("tag", image, old)
            if kind == "laravel":
                # Probe the same image without exposing the key in argv or logs.
                missing = project + "-missing"
                try:
                    failed = subprocess.run([
                        "docker", "run", "--rm", "--name", missing, "--env-file", ".env.docker",
                        "-e", "APP_KEY=", "-v", volume + ":/var/lib/phpc", image,
                    ], cwd=app, env=env, capture_output=True, timeout=40)
                    assert failed.returncode and not failed.stdout, failed
                    assert b"Laravel needs APP_KEY" in failed.stderr, failed
                    print("Missing APP_KEY rejected. Restarting with the original key.")
                except subprocess.TimeoutExpired:
                    docker("rm", "-f", missing, check=False)
                    raise
            before = monotonic()
            if compose:
                docker(*stack, "restart", "app")
            else:
                docker("restart", project)
            page(port, {}, "A")
            record("warm", before)
            returning(port, clients)

            for phase, version in [("edit", "B"), ("rollback", "A")]:
                before = monotonic()
                if phase == "edit":
                    edit(view)
                    build()
                else:
                    docker("tag", image, new)
                    docker("tag", old, image)
                if not compose:
                    docker("stop", project)
                    docker("rm", project)
                previous = container
                container = start()
                assert container and container != previous
                page(port, {}, version)
                record(phase, before)
                returning(port, clients)
                if phase == "edit":
                    updated = register(port, "B")
                else:
                    returning(port, updated)
        except Exception:
            if container:
                print(docker("logs", container, check=False)[-1500:])
            raise
