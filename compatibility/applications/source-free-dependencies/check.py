"""Check a relocated source-free Composer executable against stock SDK PHP offline."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ARGS = ["Ada Lovelace", "3"]
PACKAGES = {"phpc-fixture/invoice": "1.0.0", "phpc-fixture/money": "1.0.0"}
QUOTE = (3, b"""<h1>Receipt for Ada Lovelace</h1>
<ul>
  <li>seats: 37,50 EUR</li>
  <li>booking: 3,98 EUR</li>
  <li>donation: 0,42 EUR</li>
</ul>
<p>Total: 41,90 EUR</p>
JPY 123456
App\\Pricing::subtotal(): Return value must be of type int, float returned at Pricing.php:16
""", b"Acme\\Invoice\\Invoice::remove()\n")
# Modules the quote loads, in the order the VM trace reports them.
LOADED = [
    "main.php",
    "vendor/autoload.php",
    "vendor/composer/autoload_real.php",
    "vendor/composer/platform_check.php",
    "vendor/composer/ClassLoader.php",
    "vendor/composer/autoload_static.php",
    "vendor/phpc-fixture/money/functions.php",
    "config/app.php",
    "src/Pricing.php",
    "vendor/phpc-fixture/invoice/src/Invoice.php",
    "vendor/phpc-fixture/money/src/Money.php",
    "templates/receipt.phtml",
    "vendor/phpc-fixture/money/src/Formatter/Grouped.php",
    "vendor/phpc-fixture/money/src/Formatter/Plain.php",
]
# Two direct calls and one call_user_func enter the kernel. Overflow replays PHP.
NATIVE = ["phpc_native_0 native", "phpc_native_0 native", "phpc_native_0 fallback"]
# The probe renders with the plain formatter only.
PROBED = sorted(set(LOADED) - {"vendor/phpc-fixture/money/src/Formatter/Grouped.php"})
COMPOSER = {f"vendor/composer/{name}" for name in (
    "ClassLoader.php", "InstalledVersions.php", "autoload_classmap.php", "autoload_files.php",
    "autoload_namespaces.php", "autoload_psr4.php", "autoload_real.php", "autoload_static.php",
    "installed.php", "platform_check.php")}
MODULES = sorted(COMPOSER | {
    "config/app.php", "main.php", "src/Pricing.php", "templates/receipt.phtml",
    "vendor/autoload.php", "vendor/phpc-fixture/invoice/src/Invoice.php",
    "vendor/phpc-fixture/money/functions.php", "vendor/phpc-fixture/money/src/Money.php",
    "vendor/phpc-fixture/money/src/Formatter/Grouped.php",
    "vendor/phpc-fixture/money/src/Formatter/Plain.php"})
RESOURCES = ["composer.json", "vendor/composer/installed.json",
             "vendor/phpc-fixture/invoice/composer.json",
             "vendor/phpc-fixture/money/composer.json",
             "vendor/phpc-fixture/money/data/currencies.json"]
WARNINGS = ["main.php:31 unresolved include expression",
            "main.php:90 unresolved include expression"]


def stream_failure(function, path, line):
    return (f"\nWarning: {function}(/__phpc__/{path}): Failed to open stream: "
            f"operation failed in /__phpc__/main.php on line {line}\n").encode()


# Kind, stock result, moved exit and the start of moved stdout. PHP prints the
# diagnostics on stdout. Source reads are refused by contract. Data and code
# outside the discovered inventory are gaps in automatic discovery.
PROBES = {
    "reflect-source": ("refused", (0, b"read 10\n", b""), 255,
                       stream_failure("file", "src/Pricing.php", 82)),
    "tokenize": ("refused", (0, b"tokens\n", b""), 255,
                 stream_failure("file_get_contents", "src/Pricing.php", 93)),
    "config-data": ("gap", (0, b"Receipt for\n", b""), 255,
                    stream_failure("file_get_contents", "config/labels.ini", 86)),
    "dynamic-include": ("gap", (0, b"Thank you\n", b""), 0,
                        stream_failure("include", "partials/footer.php", 90)),
}


class Mismatch(ValueError):
    pass


def compare(label, expected, actual):
    if actual != expected:
        raise Mismatch(f"{label}: expected {expected!r}, got {actual!r}")


def compare_run(label, expected, actual):
    for channel, want, got in zip(("exit", "stdout", "stderr"), expected, actual):
        compare(f"{label} {channel}", want, got)


def split_trace(stderr):
    """Separate phpc trace lines from application stderr."""
    vm, native, rest = [], [], []
    for line in stderr.splitlines(keepends=True):
        if line.startswith(b"phpc_vm "):
            vm.append(line[8:].decode().rstrip("\n"))
        elif line.startswith(b"phpc_native_"):
            native.append(line.decode().rstrip("\n"))
        else:
            rest.append(line)
    return vm, native, b"".join(rest)


def check_inventory(label, output, readable):
    files = json.loads(output)
    compare(f"{label} included files", PROBED, sorted(files))
    unexpected = sorted(name for name, value in files.items() if value is not readable)
    compare(f"{label} files with readable={not readable}", [], unexpected)


def check_moved_probe(name, kind, stock, status, failure, actual):
    if actual == stock:
        raise Mismatch(f"{name}: moved executable now matches stock; "
                       f"update the {kind} record in README.md and check.py")
    compare(f"{name} exit", status, actual[0])
    compare(f"{name} stderr", b"", actual[2])
    if not actual[1].startswith(failure):
        raise Mismatch(f"{name}: expected {failure!r}, got {actual[1]!r}")


def launch(command, state, mode, trace=False):
    state.mkdir()
    env = {"PATH": "", "HOME": str(state), "TMPDIR": str(state)}
    if trace:
        env.update(PHPC_TRACE="1", PHPC_VM_TRACE="1")
    result = subprocess.run([*command, mode, *ARGS], cwd=state, env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    leftovers = sorted(path.name for path in state.iterdir())
    compare(f"{state.name} files left in the working directory", [], leftovers)
    return result.returncode, result.stdout, result.stderr


def install(sdk, composer, project):
    shutil.copytree(HERE / "app", project / "app")
    shutil.copytree(HERE / "packages", project / "packages")
    home = project / "home"
    home.mkdir()
    env = {"PATH": f"{sdk}/bin", "HOME": str(home), "COMPOSER_HOME": str(home / "composer"),
           "COMPOSER_CACHE_DIR": str(home / "cache"), "COMPOSER_DISABLE_NETWORK": "1"}
    subprocess.run([sdk / "bin/php", "-n", composer, "install", "--no-dev", "--no-interaction",
                    "--no-plugins", "--no-scripts", "--no-progress", "--quiet"],
                   cwd=project / "app", env=env, stdin=subprocess.DEVNULL, check=True, timeout=120)
    # Only the mirrored copies under vendor remain.
    shutil.rmtree(project / "packages")
    shutil.rmtree(home)
    installed = json.loads((project / "app/vendor/composer/installed.json").read_bytes())
    compare("installed packages", PACKAGES,
            {package["name"]: package["version"] for package in installed["packages"]})


def compiler(phpc, sdk, cwd, *args, check=True):
    env = {"PHPC_EMBED_RUNTIME": str(sdk), "PATH": f"{sdk}/bin:{os.environ['PATH']}",
           "HOME": str(cwd), "TMPDIR": str(cwd)}
    result = subprocess.run([phpc, *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=300)
    if check and result.returncode:
        raise Mismatch(f"phpc {args[0]} exited {result.returncode}: {result.stderr.decode()}")
    return result


def check_inventory_plan(phpc, sdk, build):
    entry = build / "app/main.php"
    discovery = json.loads(compiler(phpc, sdk, build, "discover", entry).stdout)
    # The root requires only invoice. Money arrives transitively.
    compare("discovered packages", sorted(PACKAGES), discovery["packages"])
    compare("discovery warnings", WARNINGS, discovery["warnings"])
    plan = json.loads(compiler(phpc, sdk, build, "audit", entry).stdout)["plan"]
    compare("blocked files", {}, plan["blocked"])
    compare("modules", MODULES, plan["modules"])
    compare("resources", RESOURCES, plan["resources"])
    print(f"PASS inventory: {len(PACKAGES)} packages, {len(MODULES)} modules, "
          f"{len(RESOURCES)} resources, nothing blocked")


def build_executable(phpc, sdk, build, moved):
    result = compiler(phpc, sdk, build, "standalone", "--embedded", "--composer",
                      build / "app/main.php", build / "quote")
    log = (result.stdout + result.stderr).decode()
    for line in ("phpc_native_0 App\\Pricing::subtotal (src/Pricing.php:10)",
                 f"{len(MODULES)} VM modules, {len(RESOURCES)} resources"):
        if line not in log:
            raise Mismatch(f"build log lacks {line!r}: {log}")
    (build / "quote").rename(moved)
    if str(build).encode() in moved.read_bytes():
        raise Mismatch("executable embeds the build directory path")


def negative_controls(phpc, sdk, build):
    """Each changed copy must fail before an executable is written."""
    tagged = build / "tagged"
    shutil.copytree(build / "app", tagged)
    (tagged / "vendor/phpc-fixture/money/data/example.txt").write_text("Use <?php echo 1; ?>\n")
    result = compiler(phpc, sdk, build, "standalone", "--embedded", "--composer",
                      tagged / "main.php", build / "tagged.bin", check=False)
    reason = b"vendor/phpc-fixture/money/data/example.txt: PHP tag in an unclassified resource"
    if result.returncode == 0 or reason not in result.stderr or (build / "tagged.bin").exists():
        raise Mismatch(f"unreviewed PHP tag was not refused: {result.stderr!r}")
    missing = build / "missing"
    shutil.copytree(build / "app", missing)
    shutil.rmtree(missing / "vendor/phpc-fixture/money")
    result = compiler(phpc, sdk, build, "standalone", "--embedded", "--composer",
                      missing / "main.php", build / "missing.bin", check=False)
    reason = b"unresolved file: vendor/phpc-fixture/money"
    if result.returncode == 0 or reason not in result.stderr or (build / "missing.bin").exists():
        raise Mismatch(f"missing transitive package was not refused: {result.stderr!r}")
    print("PASS negative controls: unreviewed PHP tag and missing transitive package refused")


def run(phpc, sdk, composer, root):
    moved = root / "quote"
    stock = {}
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        build = Path(scratch)
        install(sdk, composer, build)
        php = [sdk / "bin/php", "-n", build / "app/main.php"]
        stock["quote"] = launch(php, root / "stock-quote", "quote")
        compare_run("stock quote", QUOTE, stock["quote"])
        probe = launch(php, root / "stock-probe", "probe")
        compare_run("stock probe", (0, probe[1], b""), probe)
        check_inventory("stock", probe[1], readable=True)
        for name, (_, expected, _, _) in PROBES.items():
            compare_run(f"stock {name}", expected, launch(php, root / f"stock-{name}", name))
        print("PASS stock: quote, inventory and probes match fixed expectations")
        check_inventory_plan(phpc, sdk, build)
        build_executable(phpc, sdk, build, moved)
        negative_controls(phpc, sdk, build)
    # The staged project, vendor tree and compiler scratch space are gone.
    if any(root.glob("tmp*")):
        raise Mismatch("build directory still exists")
    compare_run("moved quote", stock["quote"], launch([moved], root / "moved-quote", "quote"))
    print("PASS behavior: moved executable matches stock exit, stdout and stderr")
    result = launch([moved], root / "moved-probe", "probe")
    compare_run("moved probe", (0, result[1], b""), result)
    check_inventory("moved", result[1], readable=False)
    print(f"PASS source: {len(PROBED)} included modules, none readable")
    status, stdout, stderr = launch([moved], root / "moved-trace", "quote", trace=True)
    vm, native, rest = split_trace(stderr)
    compare_run("traced quote", stock["quote"], (status, stdout, rest))
    compare("VM trace", LOADED, vm)
    compare("native trace", NATIVE, native)
    print(f"PASS dispatch: {len(vm)} VM modules, {native.count(NATIVE[0])} native calls, "
          "1 overflow fallback")
    for name, (kind, expected, status, failure) in PROBES.items():
        actual = launch([moved], root / f"moved-{name}", name)
        check_moved_probe(name, kind, expected, status, failure, actual)
        print(f"{kind.upper()} {name}: stock exit 0, moved exit {status} after a stream warning")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[2] / "target/debug/phpc")
    parser.add_argument("--composer", type=Path, help="Composer 2 PHAR or script (default: PATH)")
    args = parser.parse_args()
    if not os.environ.get("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to an embedded SDK installation")
    composer = args.composer or shutil.which("composer")
    if not composer:
        parser.error("install Composer 2 on PATH or pass --composer")
    sdk = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve(strict=True)
    with tempfile.TemporaryDirectory() as directory:
        run(args.phpc.resolve(strict=True), sdk, Path(composer).resolve(strict=True),
            Path(directory).resolve())
    print("PASS source-free dependencies: supported cases match stock; gaps unchanged")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL source-free dependencies: {error}")
