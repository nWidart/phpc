#!/usr/bin/env python3
"""Package a fresh build.py export with this checkout's compiler and server."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SERVER = "libphpc_server_v1.a"
OPCACHE = "lib/php/extensions/no-debug-non-zts-20240924/opcache.so"
TARGETS = {
    ("Darwin", "arm64"): "aarch64-apple-darwin",
    ("Linux", "aarch64"): "aarch64-unknown-linux-gnu",
    ("Linux", "x86_64"): "x86_64-unknown-linux-gnu",
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(source, dest)


def drop_rpaths(file):
    # Homebrew rewrites Cellar search paths in each Mach-O file it installs and
    # signs the result again. That changes bytes the SDK manifest has hashed.
    # OPcache links to libSystem alone, so the build host's paths serve no purpose.
    commands = subprocess.check_output(["otool", "-l", file], text=True)
    paths = re.findall(r"cmd LC_RPATH\n\s+cmdsize \d+\n\s+path (.+) \(offset \d+\)", commands)
    if not paths:
        return
    for path in paths:
        subprocess.run(["install_name_tool", "-delete_rpath", path, file], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", file], check=True)


def rust_build(project, target, notices):
    subprocess.run(["cargo", "build", "--release", "--locked"], cwd=project, check=True)
    metadata = json.loads(subprocess.check_output([
        "cargo", "metadata", "--locked", "--format-version=1", "--filter-platform", target
    ], cwd=project))
    for package in metadata["packages"]:
        if package["id"] == metadata["resolve"]["root"]:
            version = package["version"]
        if not package["source"]:
            continue
        dest = notices / "crates" / f"{package['name']}-{package['version']}"
        for file in Path(package["manifest_path"]).parent.iterdir():
            if file.is_file() and file.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")):
                copy(file, dest / file.name)
        if not dest.exists():
            raise ValueError(f"missing license for {package['name']}")
    return Path(metadata["target_directory"]) / "release", version


def licenses(export, notes):
    copy(ROOT / "LICENSE", notes / "phpc/LICENSE")
    rust = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
    docs = rust / "share/doc/rust"
    copy(docs / "COPYRIGHT-library.html", notes / "rust/COPYRIGHT-library.html")
    shutil.copytree(docs / "licenses", notes / "rust/licenses")
    for pattern in ["README.REDIST.BINS", "LICENSE", "Zend/LICENSE", "Zend/asm/LICENSE",
                    "TSRM/LICENSE", "ext/**/LICENSE*", "ext/**/NOTICE"]:
        for file in export.glob(pattern):
            copy(file, notes / "php" / file.relative_to(export))
    for name in ["hash_sha_ni.c", "hash_sha_sse2.c"]:
        header = (export / "ext/hash" / name).read_text().split("*/", 1)[0]
        (notes / "php" / f"{name}.txt").write_text(header + "*/\n")
    if platform.system() == "Darwin":
        copy("/opt/homebrew/opt/openssl@3/LICENSE.txt", notes / "openssl/LICENSE.txt")
        copy("/opt/homebrew/opt/oniguruma/COPYING", notes / "oniguruma/COPYING")
    (notes / "ACKNOWLEDGMENTS").write_text("""This product includes PHP software, freely available from <http://www.php.net/software/>.
This product includes the Zend Engine, freely available at http://www.zend.com
The Zend Engine is freely available at http://www.zend.com
This product includes software developed by the University of California, Berkeley and its contributors.
This product includes software developed by the Apache Group for use in the Apache HTTP server project (http://www.apache.org/).
""")


def stage(export, sdk, target):
    install = export / "install"
    system = platform.system().lower()
    arch = target.split("-")[0]
    prefix = f"phpc-8.4.29-{system}-{arch}"
    if (install / "embedded.version").read_text().strip() != f"{prefix}-v2":
        raise ValueError(f"expected a fresh {prefix}-v2 build.py export")
    for name in ["modules.tsv", "libphpc.a", "producer.o", OPCACHE]:
        copy(install / name, sdk / name)
    shutil.copytree(install / "include", sdk / "include")
    extensions = [row.split("\t")[0] for row in (sdk / "modules.tsv").read_text().splitlines()]
    if not {"curl", "pdo_mysql", "mysqlnd", "pdo_sqlite"} <= set(extensions):
        raise ValueError("rebuild PHP with curl, PDO MySQL (mysqlnd) and PDO SQLite")
    (sdk / "embedded.version").write_text(f"{prefix}-v3\n")
    notes = sdk / "licenses"
    licenses(export, notes)
    compiler, version = rust_build(ROOT, target, notes)
    server, server_version = rust_build(ROOT / "server", target, notes)
    copy(compiler / "phpc", sdk / "bin/phpc")
    copy(server / SERVER, sdk / SERVER)
    # The private site ABI may change independently of the public supervisor.
    adapter = (ROOT / "src/embedded/web/site.c").read_text()
    entry, = re.findall(r"extern\s+int\s+(phpc_site_\w+)\s*\(", adapter)

    if system == "darwin":
        drop_rpaths(sdk / OPCACHE)
        # Use the same static OpenSSL and Oniguruma as the application.
        subprocess.run(["cc", "producer.o", "libphpc.a", "-lresolv", "-liconv", "-lxml2",
                        "-lsqlite3", "-lz", "-lcurl", "-o", "bin/php"], cwd=sdk, check=True)
    else:
        copy(install / "bin/php", sdk / "bin/php")
    copy(Path(__file__).with_name("php-config"), sdk / "bin/php-config")
    manifest = dict(format=3, phpc=version, platform=system, arch=arch,
                    php_abi="8.4.29-20240924-nts-no-debug", web_library=SERVER,
                    web_library_version=server_version, site_entry=entry, extensions=extensions,
                    sha256={str(file.relative_to(sdk)): sha256(file)
                            for file in sdk.rglob("*") if file.is_file()})
    (sdk / "sdk.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return f"phpc-sdk-v{version}-{target}"


def package(sdk, name, output):
    # Normalize order, timestamps, modes and ownership for the same payload.
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"{name}.tar.gz"
    with archive.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w") as tar:
            for file in sorted(sdk.rglob("*")):
                if file.is_file():
                    relative = file.relative_to(sdk)
                    info = tarfile.TarInfo(f"{name}/{relative}")
                    info.size = file.stat().st_size
                    info.mode = 0o755 if relative.parts[0] == "bin" else 0o644
                    with file.open("rb") as src:
                        tar.addfile(info, src)
    (output / f"{archive.name}.sha256").write_text(f"{sha256(archive)}  {archive.name}\n")
    print(archive)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="output directory of build.py")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    target = TARGETS[platform.system(), platform.machine()]
    with tempfile.TemporaryDirectory() as work:
        sdk = Path(work)
        name = stage(args.export.resolve(), sdk, target)
        package(sdk, name, args.output)


if __name__ == "__main__":
    main()
