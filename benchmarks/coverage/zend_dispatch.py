"""Compare matching GCC PHP SDKs with and without Zend global registers on Apple Silicon."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import tempfile
import time

from measure import packages, parse_build
from parser_app import APPS, HERE, measure, run

VARIANTS = ("stock", "embedded_clang_native", "sdk_call", "sdk_hybrid",
            "embedded_call_native", "embedded_hybrid_native")
PAIRS = (("sdk_call", "sdk_hybrid"), ("embedded_call_native", "embedded_hybrid_native"),
         ("embedded_clang_native", "embedded_call_native"),
         ("embedded_clang_native", "embedded_hybrid_native"), ("stock", "embedded_hybrid_native"))


def instructions(path, symbol):
    result = run(["xcrun", "llvm-objdump", "--disassemble-symbols=_" + symbol, path])
    data = result.stdout.decode()
    if f"<_{symbol}>:" not in data:
        raise ValueError(f"{path}: missing {symbol}")
    return data


def verify_vm(php, binary, hybrid):
    # The standalone link dead-strips zend_vm_kind. Check the first opcode
    # dispatch in execute_ex as well as the SDK CLI's reported VM kind.
    kind = instructions(php, "zend_vm_kind")
    number = 4 if hybrid else 1
    if not re.search(rf"\bmov\s+w0,\s*#(?:0x)?{number}\b", kind):
        raise ValueError(f"{php}: expected VM kind {number}")
    expected = "br" if hybrid else "blr"
    for path in (php, binary):
        loop = instructions(path, "execute_ex")
        branch = re.search(r"\b(blr|br)\s+x\d+\b", loop)
        if not branch or branch[1] != expected:
            raise ValueError(f"{path}: cannot confirm {expected} dispatch")
    return {"kind": number, "first_indirect_branch": expected}


def configuration(sdks):
    # Only use private build trees. Packaged SDKs lack the configure log.
    if len(set(sdks.values())) != len(sdks):
        raise ValueError("use distinct SDK directories")
    versions, flags, headers = {}, {}, {}
    for name, sdk in sdks.items():
        log = (sdk.parent / "config.log").read_text()
        tool = "Apple clang" if name == "clang" else "gcc"
        version = re.search(rf"^{tool} version .+$", log, re.M)
        if not version:
            raise ValueError(f"{sdk}: no {tool} version in configure log")
        versions[name] = version[0].strip()
        if name != "clang":
            config = (sdk.parent / "config.nice").read_text().splitlines()
            flag = "'--disable-gcc-global-regs'"
            if any(line.startswith(flag) for line in config) != (name == "call"):
                raise ValueError(f"{sdk}: unexpected global register option")
            header = (sdk.parent / "main/php_config.h").read_text().splitlines()
            headers[name] = [line for line in header if "HAVE_GCC_GLOBAL_REGS" not in line]
            flags[name] = [line for line in config if not line.startswith((flag, "'--prefix="))]
    if headers["call"] != headers["hybrid"]:
        raise ValueError("unmatched PHP configuration headers")
    if versions["call"] != versions["hybrid"] or flags["call"] != flags["hybrid"]:
        raise ValueError("GCC versions or configure flags differ")
    return versions


def build(root, compiler, sdks):
    app = root / "app"
    app.mkdir()
    for name in ("composer.json", "composer.lock"):
        shutil.copyfile(APPS / name, app / name)
    shutil.copytree(APPS / "vendor", app / "vendor")
    entry = (HERE / "parser_index.php").read_text()
    manual = "require __DIR__.'/ParserAbstract.php';"
    if entry.count(manual) != 1:
        raise ValueError("unexpected parser fixture")
    main = app / "main.php"
    main.write_text(entry.replace(manual, ""))  # Use Composer's installed class.
    commands = {"stock": ["php", "-n", str(main)]}
    metadata = {}
    modules = run([sdks["call"] / "bin/php", "-n", "-m"]).stdout
    for name, sdk in sdks.items():
        php = sdk / "bin/php"
        if run([php, "-n", "-m"]).stdout != modules:
            raise ValueError(f"{name}: mismatched extensions")
        if name != "clang":
            commands["sdk_" + name] = [str(php), "-n", str(main)]
        dest = root / name
        env = {"PATH": os.environ["PATH"], "PHPC_EMBED_RUNTIME": str(sdk),
               "PHPC_NATIVE_VENDOR": "nikic/php-parser"}
        plan = run([compiler, "standalone", "--embedded", "--composer", "--policy",
                    HERE / "policy.json", main, dest], env=env)
        kernels = parse_build(plan.stdout)
        if plan.stderr or len(kernels) != 1 or kernels[0][2] != "PhpParser\\ParserAbstract::createTokenMap":
            raise RuntimeError(f"{name}: unexpected build: {plan.stdout!r} {plan.stderr!r}")
        moved = root / ("relocated " + name)
        dest.rename(moved)
        metadata[name] = {**verify_vm(php, moved, name == "hybrid"),
                          "bytes": moved.stat().st_size,
                          "php": run([php, "-n", "-v"]).stdout.decode().splitlines()[0],
                          "sha256": hashlib.sha256(moved.read_bytes()).hexdigest()}
        commands["embedded_" + name + "_native"] = [str(moved)]
    return commands, metadata, modules.decode().splitlines()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("clang", "call", "hybrid"):
        parser.add_argument("--" + name, type=Path, required=True, help="private SDK install directory")
    parser.add_argument("--compiler", type=Path, default=HERE.parents[1] / "target/release/phpc")
    parser.add_argument("--rounds", type=int, default=24)
    args = parser.parse_args()
    if args.rounds < 6 or args.rounds % 6:
        parser.error("use a positive multiple of six rounds")
    sdks = {name: getattr(args, name).resolve() for name in ("clang", "call", "hybrid")}
    versions = configuration(sdks)
    lock = APPS / "composer.lock"
    installed = APPS / "vendor/composer/installed.json"
    if not installed.is_file() or packages(lock) != packages(installed):
        parser.error("install the locked dependencies in benchmarks/coverage/apps first")
    corpus = [file.read_text() for file in sorted((APPS / "vendor/guzzlehttp/psr7/src").rglob("*.php"))]
    if len(corpus) != 46:
        parser.error("install the locked dependencies in benchmarks/coverage/apps first")
    data = json.dumps(corpus, separators=(",", ":")).encode()
    report = {"compilers": versions, "system": platform.platform(), "cpus": os.cpu_count(),
              "rounds": args.rounds, "php": run(["php", "-n", "-v"]).stdout.decode().splitlines()[0],
              "lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest(),
              "corpus_sha256": hashlib.sha256(data).hexdigest(),
              "compiler_sha256": hashlib.sha256(args.compiler.read_bytes()).hexdigest()}
    with tempfile.TemporaryDirectory() as tmp:
        commands, report["builds"], report["modules"] = build(Path(tmp), args.compiler.resolve(), sdks)
        report["started"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        report.update(measure(commands, data, len(corpus), args.rounds, VARIANTS, PAIRS))
    report["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
