#!/usr/bin/env python3
"""Build and relocate two offline probes using a trusted phpc SDK v3."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
OPCACHE = "lib/php/extensions/no-debug-non-zts-20240924/opcache.so"
INSPECTOR = {"darwin": "otool", "linux": "readelf"}
NAME = r"[A-Za-z0-9_+.-]+"
INTRINSIC = {"core", "phpc", "zend opcache"}


class CheckError(Exception):
    """Only fixed diagnostics and known component names may leave the probe."""


def require(condition, message):
    if not condition:
        raise CheckError(message)


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def host():
    arch = platform.machine()
    if arch == "arm64":
        arch = "aarch64"
    require((sys.platform, arch) in {("darwin", "aarch64"), ("linux", "aarch64"),
                                    ("linux", "x86_64")}, "unsupported host target")
    return sys.platform, arch


def check_arch(path, system, arch, executable=False):
    # SDK v3 produces thin Mach-O or little-endian 64-bit ELF.
    with path.open("rb") as f:
        header = f.read(20)
    if system == "darwin":
        matches = header.startswith(b"\xcf\xfa\xed\xfe\x0c\x00\x00\x01")
        program = header[12:16] == b"\x02\x00\x00\x00"  # MH_EXECUTE
    else:
        machine = {"aarch64": 183, "x86_64": 62}[arch]
        matches = (len(header) == 20 and header.startswith(b"\x7fELF\x02\x01")
                   and int.from_bytes(header[18:20], "little") == machine)
        program = int.from_bytes(header[16:18], "little") in (2, 3)  # ET_EXEC or PIE
    require(matches, "wrong architecture or binary format")
    require(not executable or program, "expected executable")


def identity(sdk, system, arch):
    manifest = sdk / "sdk.json"
    require(manifest.is_file(), "missing sdk.json")
    data = json.loads(manifest.read_bytes())
    require(data["format"] == 3, "expected SDK v3")
    require((data["platform"], data["arch"]) == (system, arch),
            "wrong SDK platform or architecture")
    require(data["php_abi"] == "8.4.29-20240924-nts-no-debug", "unsupported PHP ABI")
    require(re.fullmatch(r"\d+\.\d+\.\d+", data["phpc"], re.ASCII), "invalid compiler version")
    modules = data["extensions"]
    require(isinstance(modules, list) and modules and len(set(modules)) == len(modules)
            and all(re.fullmatch(r"[a-z0-9_]+", name) for name in modules),
            "invalid SDK registry")
    # phpc verifies the whole manifest, ABI and ordered registry on each build.
    # Check critical inputs before invoking any of the copied SDK programs.
    hashes = data["sha256"]
    for name in ("bin/phpc", "bin/php", "bin/php-config", "include/php/main/php.h",
                 "embedded.version", "modules.tsv", "producer.o", "libphpc.a", OPCACHE):
        path = sdk / name
        require(path.is_file(), f"missing SDK input {path.name}")
        require(digest(path) == hashes.get(name), f"SDK digest mismatch for {path.name}")
        if name.startswith("bin/"):
            require(os.access(path, os.X_OK), f"SDK tool is not executable: {path.name}")
    check_arch(sdk / "producer.o", system, arch)
    return dict(format=3, platform=system, arch=arch, manifest_sha256=digest(manifest),
                phpc=data["phpc"], phpc_sha256=hashes["bin/phpc"], php_abi=data["php_abi"],
                php_sha256=hashes["bin/php"], runtime_sha256=hashes["libphpc.a"],
                opcache_sha256=hashes[OPCACHE], extensions=modules)


def run(command, cwd, env, failure):
    try:
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        raise CheckError(failure) from None
    if result.returncode:
        # Never forward tool output, which can include paths, flags or source code.
        for marker, reason in [
            (b"Library not loaded:", "missing shared library"),
            (b"error while loading shared libraries", "missing shared library"),
            (b"cannot find -l", "missing link library"),
            (b"library not found", "missing link library"),
            (b"ld: library '", "missing link library"),
            (b"cannot find 'ld'", "missing linker"),
            (b"fatal error:", "check compiler and headers"),
            (b"invalid phpc SDK", "SDK validation failed"),
        ]:
            if marker in result.stderr:
                raise CheckError(f"{failure} ({reason})")
        raise CheckError(failure)
    return result.stdout.decode("utf-8")


def library_names(output, system):
    minimum = loader = None
    if system == "darwin":
        paths = []
        for block in output.split("Load command ")[1:]:
            command = re.search(r"^\s*cmd (LC_\w+)", block, re.M)
            if not command or command[1] not in {
                "LC_LOAD_DYLINKER", "LC_LOAD_DYLIB", "LC_LOAD_WEAK_DYLIB",
                "LC_REEXPORT_DYLIB", "LC_LAZY_LOAD_DYLIB", "LC_LOAD_UPWARD_DYLIB",
            }:
                continue
            name = re.search(r"^\s*name (.+?) \(offset \d+\)$", block, re.M)
            require(name, "cannot read Mach-O dependency")
            if command[1] == "LC_LOAD_DYLINKER":
                loader = Path(name[1]).name
            else:
                paths.append(name[1])
        version = re.search(r"^\s*minos ([0-9.]+)$", output, re.M)
        if version:
            minimum = version[1]
    else:
        paths = re.findall(r"\(NEEDED\)\s+Shared library: \[(.+?)\]", output)
        require(len(paths) == output.count("(NEEDED)"), "cannot read ELF dependency")
        interp = re.search(r"Requesting program interpreter: (.+?)\]", output)
        if interp:
            loader = Path(interp[1]).name
    require(loader is None or re.fullmatch(NAME, loader), "invalid loader name")
    names = sorted({Path(path).name for path in paths})
    require(names and all(re.fullmatch(NAME, name) for name in names),
            "missing or unsupported library inspection output")
    return dict(direct_libraries=names, loader=loader, macos_minimum=minimum)


def inspect(path, system, arch, executable=True):
    require(path.is_file(), "missing binary")
    check_arch(path, system, arch, executable)
    flags = ["-l"] if system == "darwin" else ["-W", "-l", "-d"]
    output = run([INSPECTOR[system], *flags, path.resolve()], HERE,
                 {"PATH": os.environ["PATH"], "LC_ALL": "C"}, "library inspection failed")
    result = library_names(output, system)
    require(not executable or result["loader"], "expected dynamic executable with loader")
    return result


def build(work, sdk, info):
    dependencies = {}
    for tool, name in [("phpc", "bin/phpc"), ("php", "bin/php"), ("opcache", OPCACHE)]:
        dependencies[tool] = inspect(sdk / name, info["platform"], info["arch"],
                                     executable=tool != "opcache")
    fixtures = shutil.copytree(HERE / "fixtures", work / "fixtures")
    wrapper = work / "cc"
    shutil.copyfile(HERE / "record-cc", wrapper)
    wrapper.chmod(0o700)
    inputs = work / "libraries"
    env = dict(PATH=os.pathsep.join([str(work), str(sdk / "bin"), os.environ["PATH"]]),
               HOME=str(work), TMPDIR=str(work), LC_ALL="C", PHPC_EMBED_RUNTIME=str(sdk),
               COMPOSER_HOME=str(work / "home"), COMPOSER_DISABLE_NETWORK="1",
               REAL_CC=str(Path(shutil.which("cc")).absolute()), LINK_INPUTS=str(inputs))
    version = run(["composer", "--version", "--no-plugins", "--no-scripts"],
                  work, env, "cannot start Composer 2 with SDK PHP")
    composer = re.search(r"Composer version (2\.\d+\.\d+)", version)
    require(composer, "expected Composer 2")
    run(["composer", "install", "--no-plugins", "--no-scripts", "--no-interaction",
         "--no-dev"], fixtures / "composer", env, "offline Composer setup failed")
    for app, options in [("simple", []), ("composer", ["--auto-extensions", "--composer"])]:
        run([sdk / "bin/phpc", "standalone", "--embedded", *options,
             fixtures / app / "main.php", work / app], work, env,
            f"{app} build failed, check SDK and C toolchain")
    libraries = sorted(set(inputs.read_text().splitlines()))
    require(libraries and all(re.fullmatch(NAME, name) for name in libraries),
            "could not record cc link inputs")
    return dict(compiler="cc", composer=composer[1], link_libraries=libraries,
                sdk_dependencies=dependencies)


def execute(path, sdk):
    output = run([path], path.parent, {"PATH": ""}, "relocated executable failed")
    value, version, zts, debug, loaded = json.loads(output)
    require(value == 42 and version == sdk["php_abi"].split("-")[0]
            and zts is False and debug is False, "wrong application result or PHP identity")
    extensions = sorted(name.lower() for name in loaded)
    available = INTRINSIC.union(sdk["extensions"])
    require(len(extensions) == len(set(extensions)) and INTRINSIC <= set(extensions) <= available,
            "unexpected deployed extensions")
    if path.name == "simple":
        require(set(extensions) == available, "incomplete full registry")
    else:
        require("sqlite3" in extensions, "missing Composer extension")
    return extensions


def deploy(path, sdk):
    evidence = inspect(path, sdk["platform"], sdk["arch"])
    extensions = execute(path, sdk)
    return dict(**evidence, sha256=digest(path), extensions=extensions, relocated_empty_path=True)


def report(source, artifacts, *, export=None):
    system, arch = host()
    require(source.is_dir() and (source / "sdk.json").is_file(), "expected SDK root with sdk.json")
    for tool in ("cc", "composer", INSPECTOR[system]):
        require(shutil.which(tool), f"missing prerequisite: {tool}")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        require(not re.search(r"[\s:]", str(root)), "select TMPDIR without spaces or colons")
        require(source.resolve() not in root.parents, "select TMPDIR outside the SDK")
        work = root / "build"
        work.mkdir()
        unbound = []
        for path in artifacts:
            require(path.is_file(), "missing artifact")
            copy = work / "artifact"
            shutil.copyfile(path, copy)
            unbound.append(dict(**inspect(copy, system, arch), sha256=digest(copy),
                                sdk=None, extensions=None))
            copy.unlink()
        sdk = shutil.copytree(source, work / "sdk")
        info = identity(sdk, system, arch)
        build_info = build(work, sdk, info)
        for app in ("simple", "composer"):
            (work / app).rename(root / app)
        shutil.rmtree(work)
        deployment = {app: deploy(root / app, info) for app in ("simple", "composer")}
        if export is not None:
            export.mkdir()
            for app in deployment:
                shutil.copyfile(root / app, export / app)
    return dict(schema_version=1, sdk=info, build=build_info, deployment=deployment,
                external_data=dict(ca_roots=None, openssl_providers=None, application_state=None),
                transitive_libraries=None, unbound_artifacts=unbound)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path, help="trusted installed SDK root containing sdk.json")
    parser.add_argument("--artifact", type=Path, action="append", default=[],
                        help="also inspect a trusted local binary without running it (repeatable)")
    args = parser.parse_args()
    try:
        result = report(args.sdk, args.artifact)
    except CheckError as error:
        sys.exit(f"sdk-target: {error}")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, shutil.Error):
        sys.exit("sdk-target: invalid or unreadable SDK, build output or artifact")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
