"""Check the private session directory guard on warmed Laravel auth workers."""
import argparse
import base64
from contextlib import contextmanager, nullcontext
import http.client
import os
import pwd
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from auth import request, worker
from memory_owner import owner


@contextmanager
def changed(directory, change):
    if change == "acl":
        # macOS ACLs can deny writes without changing the owner or mode.
        rule = f"user:{pwd.getpwuid(os.getuid()).pw_name} deny add_file"
        subprocess.run(["chmod", "+a", rule, directory], check=True)
        try:
            if directory.stat().st_mode & 0o777 != 0o700 or os.access(directory, os.W_OK):
                raise RuntimeError("ACL control did not deny writes at mode 0700")
            yield
        finally:
            subprocess.run(["chmod", "-a", rule, directory], check=True)
        return
    if isinstance(change, int):
        try:
            directory.chmod(change)
            yield
        finally:
            directory.chmod(0o700)
        return

    # Keep the original inode alive even for removal. The owner needs its
    # original paths back at shutdown, including when a broken worker writes.
    retired = directory.with_name("retired")
    directory.rename(retired)
    try:
        if change == "symlink":
            directory.symlink_to(retired, target_is_directory=True)
        elif change == "replacement":
            directory.mkdir(mode=0o700)
        yield
        if change == "replacement" and any(directory.iterdir()):
            raise RuntimeError("worker wrote to replacement directory")
        if change == "removed" and os.path.lexists(directory):
            raise RuntimeError("worker recreated missing directory")
    finally:
        if os.path.lexists(directory):
            directory.rename(directory.with_name(f"discard-{change}"))
        retired.rename(directory)


def visit(client, jar, count):
    return request(client, "/who", jar, 200, dict(before=None, after=None, visit=count, rotated=False))


def expect_refusal(client, directory, change):
    jar = visit(client, {}, 1)
    jar = visit(client, jar, 2)
    with changed(directory, change):
        try:
            visit(client, jar, 3)
        except http.client.RemoteDisconnected:
            return jar
        raise RuntimeError("worker served a request")


def check(label, command, memory):
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as cache:
        directory = Path(root) / "sessions"
        directory.mkdir(mode=0o700)
        cmd = [shutil.which("env"), f"PHPC_SESSION_DIR={directory}"]
        if memory:
            cmd.append("PHPC_SESSION_MEMORY=1")
        cmd.extend(command)

        # auth.worker expects a clean exit. Translate only the fixture's
        # explicit failure into success, so a crash cannot pass as a refusal.
        reject = ["/bin/sh", "-c", '''
            "$@" 2>failure
            [ "$?" -eq 1 ] && /usr/bin/grep -Eqx 'Worker failed at line [0-9]+' failure
        ''', "check-directory", *cmd]

        store = owner(command, directory, key, cache=cache) if memory else nullcontext()
        with store:
            with worker(label, cmd, cache, key) as client:
                jar = visit(client, {}, 1)
                jar = visit(client, jar, 2)
                (Path(root) / "sibling").touch()
                unrelated = directory / "unrelated"
                unrelated.touch()
                jar = visit(client, jar, 3)
                unrelated.unlink()
                visit(client, jar, 4)

            changes = ("symlink", "replacement", "removed", 0o300, 0o500, 0o600, 0o710, 0o701, 0o755)
            if sys.platform == "darwin":
                changes += ("acl",)
            for change in changes:
                case = f"{change:04o}" if isinstance(change, int) else change
                try:
                    with worker(label, reject, cache, key) as client:
                        jar = expect_refusal(client, directory, change)
                    # An EOF after saving the visit would also be a failure.
                    with worker(label, cmd, cache, key) as client:
                        visit(client, jar, 3)
                except Exception as error:
                    raise SystemExit(f"{label} {case} failed ({type(error).__name__})") from None
        if memory and any(directory.iterdir()):
            raise RuntimeError("memory owner left files behind")
    print(f"{label}: directory checks passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_auth_php", type=Path, metavar="STOCK_AUTH_PHP")
    parser.add_argument("standalone", type=Path, metavar="STANDALONE")
    parser.add_argument("--file-only", action="store_true", help="skip the SysV memory store")
    args = parser.parse_args()
    stock = [shutil.which("php"), "-n", args.stock_auth_php.resolve(strict=True)]
    standalone = [args.standalone.resolve(strict=True)]
    for runtime, command in (("stock", stock), ("standalone", standalone)):
        for backend in (("file",) if args.file_only else ("file", "memory")):
            label = f"{runtime} {backend}"
            try:
                check(label, command, backend == "memory")
            except Exception as error:
                # Protocol errors can contain private response data.
                raise SystemExit(f"{label} failed ({type(error).__name__})") from None


if __name__ == "__main__":
    main()
