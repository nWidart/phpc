"""Package test starters for an isolated local image pair before publication."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from application import unpack


def package(compiler, builder, runtime, dist):
    dist.mkdir()
    with tempfile.TemporaryDirectory() as work:
        for kind in ["composer", "laravel"]:
            name = "phpc-docker-" + kind
            directory = Path(work) / name
            directory.mkdir()
            flags = ["--trust-laravel"] if kind == "laravel" else []
            subprocess.run([compiler, "init", "--docker", *flags, "--local"],
                           cwd=directory, check=True)
            file = directory / "Dockerfile"
            file.write_text(file.read_text().replace("phpc-builder:local", builder)
                            .replace("phpc-runtime:local", runtime))
            archive = dist / (name + ".tar.gz")
            subprocess.run(["tar", "-czf", archive, "-C", work, name], check=True)
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            Path(f"{archive}.sha256").write_text(f"{digest}  {archive.name}\n")


if __name__ == "__main__":
    sdk_dist, builder, runtime, dest = sys.argv[1:]
    archive, = Path(sdk_dist).glob("phpc-web-sdk-*.tar.gz")
    with tempfile.TemporaryDirectory() as root:
        sdk = unpack(archive, Path(root).resolve())
        package(sdk / "bin/phpc", builder, runtime, Path(dest))
