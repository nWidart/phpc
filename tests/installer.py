"""Exercise SDK installation in a private prefix without a network or PHP."""
import hashlib
import io
import os
from pathlib import Path
import platform
import subprocess
import tarfile
import tempfile
import unittest

INSTALLER = Path(__file__).resolve().parents[1] / "install-sdk.sh"
TARGET = {
    ("Darwin", "arm64"): "aarch64-apple-darwin",
    ("Linux", "aarch64"): "aarch64-unknown-linux-gnu",
    ("Linux", "x86_64"): "x86_64-unknown-linux-gnu",
}[platform.system(), platform.machine()]


def script(path, body):
    path.write_text("#!/bin/sh\nset -eu\n" + body)
    path.chmod(0o755)


def archive(root, version, reported=None):
    dist = root / ("release " + version)
    dist.mkdir()
    name = f"phpc-sdk-v{version}-{TARGET}"
    path = dist / (name + ".tar.gz")
    with tarfile.open(path, "w:gz") as tar:
        for file in ("bin/phpc", "bin/php", "bin/php-config", "sdk.json", "embedded.version", "libphpc.a"):
            data = f"#!/bin/sh\necho phpc {reported or version}\n".encode() if file == "bin/phpc" else b"fixture"
            info = tarfile.TarInfo(f"{name}/{file}")
            info.mode = 0o755 if file.startswith("bin/") else 0o644
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    Path(str(path) + ".sha256").write_text(f"{digest}  {path.name}\n")
    return path


class Installer(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.prefix = self.root / "install"
        self.store = self.prefix / "share/phpc"
        self.cli = self.prefix / "bin/phpc"
        self.first = archive(self.root, "0.1.0")
        self.next = archive(self.root, "0.2.0")
        self.env = {"PATH": f"{self.root}:/usr/bin:/bin", "PHPC_PREFIX": str(self.prefix)}
        for tool in ("curl", "gh"):
            script(self.root / tool, 'exit 88\n')

    def install(self, *args, error=None):
        result = subprocess.run(["sh", INSTALLER, *args], env=self.env, capture_output=True, text=True)
        if error is None:
            self.assertEqual(result.returncode, 0, result)
        else:
            self.assertNotEqual(result.returncode, 0, result)
            self.assertIn(error, result.stderr)
        self.assertFalse((self.store / ".lock").exists())
        self.assertFalse(list(self.store.glob(".install.*")))

    def test_public_download_and_offline_rollback(self):
        self.env["DIST"] = str(self.first.parent)
        script(self.root / "curl", """
test "$1 $2 $3 $4 $5 $6" = '-q --proto =https --proto-redir =https -fsSL'
test "$7" = "https://github.com/nWidart/phpc/releases/download/v0.1.0/${7##*/}"
test "$8" = -o
cp "$DIST/${7##*/}" "$9"
""")
        self.install("--tag", "v0.1.0")
        original = self.cli.resolve(strict=True)
        self.assertEqual(list(self.cli.parent.iterdir()), [self.cli])
        script(self.root / "curl", "exit 88")
        self.install("--from", self.next.parent, error="already exists")
        self.install("--switch", "--from", self.next.parent)
        self.assertNotEqual(self.cli.resolve(strict=True), original)
        self.assertEqual(subprocess.check_output([self.cli, "--version"]), b"phpc 0.2.0\n")
        self.first.unlink()
        self.install("--use", "v0.1.0")
        self.assertEqual(self.cli.resolve(strict=True), original)
        self.install("--use", "v0.2.0")
        original.write_text("changed")
        self.install("--use", "v0.1.0", error="existing SDK differs")
        self.assertEqual(subprocess.check_output([self.cli, "--version"]), b"phpc 0.2.0\n")

    def test_corruption_and_wrong_version_leave_active_sdk_unchanged(self):
        self.install("--from", self.first.parent)
        original = self.cli.resolve(strict=True)
        self.next.write_bytes(b"damaged")
        self.install("--switch", "--from", self.next.parent, error="checksum mismatch")
        wrong = archive(self.root, "0.3.0", reported="0.1.0")
        self.install("--switch", "--from", wrong.parent, error="version mismatch")
        self.install("--switch", "--tag", "v1/../bad", error="usage:")
        self.assertEqual(self.cli.resolve(strict=True), original)

    def test_cached_archive_damage_does_not_replace_active_command(self):
        self.install("--from", self.first.parent)
        cached, = self.store.glob("*/archive/*.tar.gz")
        self.install("--switch", "--from", self.next.parent)
        cached.write_bytes(b"damaged")
        self.install("--use", "v0.1.0", error="checksum mismatch")
        self.assertEqual(subprocess.check_output([self.cli, "--version"]), b"phpc 0.2.0\n")

    def test_ci_download_only_uses_gh(self):
        self.env["DIST"] = str(self.first.parent)
        script(self.root / "gh", """
test "$1 $2 $3 $4 $5 $6" = 'run download 123 -R nWidart/phpc -n'
test "$8" = -D
cp "$DIST"/* "$9/"
""")
        self.install("--run", "123")
        self.assertEqual(subprocess.check_output([self.cli, "--version"]), b"phpc 0.1.0\n")

    def test_interruption_before_atomic_switch(self):
        self.install("--from", self.first.parent)
        original = self.cli.resolve(strict=True)
        script(self.root / "mv", """
case "$1" in
    -fh|-fT) echo "interrupting activation" >&2; kill -TERM "$PPID"; exit 1 ;;
esac
exec /bin/mv "$@"
""")
        self.install("--switch", "--from", self.next.parent, error="interrupting activation")
        self.assertEqual(self.cli.resolve(strict=True), original)
        (self.root / "mv").unlink()
        self.install("--switch", "--from", self.next.parent)
        self.assertNotEqual(self.cli.resolve(strict=True), original)

    def test_switch_never_replaces_unrelated_commands(self):
        self.cli.parent.mkdir(parents=True)
        self.cli.write_text("mine")
        self.install("--switch", "--from", self.first.parent, error="not managed")
        self.assertEqual(self.cli.read_text(), "mine")
        self.cli.unlink()
        self.cli.symlink_to("missing")
        self.install("--switch", "--from", self.first.parent, error="not managed")
        self.assertEqual(os.readlink(self.cli), "missing")


if __name__ == "__main__":
    unittest.main()
