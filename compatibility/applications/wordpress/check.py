"""Exercise a pinned WordPress site offline with SDK PHP and a moved executable."""

import argparse
from contextlib import closing
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
PINS = {
    "wordpress-7.1.5.zip": "cd44160a3fcce179fe170331132fcfc05e84e2f9284e2aad38df2aea6edaeab1",
    "sqlite-database-integration.3.2.1.zip": "931fb6767b8296e69eb6e681725f4b194cc7faabb9b0976150553d14277bf798",
    "composer.phar": "7a2d379d5b8ffdaa028580ef26494c36d2feef4b178d3dd1473a4dbc5e17c8d6",
}
SITE = "vendor/compat/wordpress/"
# Keep the original long and echo tag cases separate for the asset-classification probe.
ASSETS = {
    "wp-content/themes/twentytwentyfive/assets/fonts/fira-sans/FiraSans-Regular.woff2",
    "wp-content/themes/twentytwentyfour/assets/fonts/cardo/cardo_normal_700.woff2",
    "wp-content/themes/twentytwentythree/assets/fonts/inter/Inter-VariableFont_slnt,wght.ttf",
    "wp-includes/js/customize-loader.js",
    "wp-includes/js/dist/script-modules/vips/worker.min.js",
}
REASON = "PHP tag in an unclassified resource"
PLUGIN = "wp-content/plugins/fixture/fixture.php"
TEMPLATES = {"wp-content/themes/fixture/index.php", "wp-content/themes/fixture/message.php"}
BOOT = {"index.php", "wp-load.php", "wp-settings.php", "wp-content/db.php",
        "wp-content/plugins/sqlite-database-integration/wp-includes/sqlite/db.php",
        "wp-includes/template-loader.php"}
PAGE = b"<main><h1>WordPress</h1><p>Hello from SQLite</p>\n</main>\n"
ACTIVE_PAGE = PAGE.replace(b"SQLite", b"SQLite!")
WARNING = (f"\nWarning: file_get_contents(/__phpc__/{SITE}{PLUGIN}): Failed to open stream: "
           f"operation failed in /__phpc__/{SITE}wp-includes/functions.php on line 7038\n").encode()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stage(inputs, build):
    for name, digest in PINS.items():
        data = (inputs / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"SHA-256 mismatch for {name}")
        if name.endswith(".zip"):
            with zipfile.ZipFile(BytesIO(data)) as archive:
                archive.extractall(build)
        else:
            (build / name).write_bytes(data)

    site = build / "wordpress"
    content = site / "wp-content"
    driver = content / "plugins/sqlite-database-integration"
    (build / driver.name).rename(driver)
    # Install the official drop-in unchanged, without a second copy as readable data.
    (driver / "db.copy").rename(content / "db.php")
    shutil.copyfile(HERE / "wp-config.php", site / "wp-config.php")
    shutil.copytree(HERE / "theme", content / "themes/fixture")
    shutil.copytree(HERE / "plugin", content / "plugins/fixture")
    app = build / "app"
    app.mkdir()
    for name in ("composer.json", "main.php"):
        shutil.copyfile(HERE / name, app / name)
    return app


def inventory(site, pinned):
    """Derive the expected partition from the original site, before Composer mirrors it."""
    modules, resources, blocked = set(), set(), set()
    for path in site.rglob("*"):
        if not path.is_file():
            continue
        name = SITE + path.relative_to(site).as_posix()
        if re.search(r"\.(?:php[0-9]*|phtml|inc)\Z", name, re.I):
            modules.add(name)
        elif b"<?" in path.read_bytes():
            blocked.add(name)
        else:
            resources.add(name)
    expected = {SITE + name for name in pinned}
    require(blocked == expected, f"unexpected tagged assets: {sorted(blocked ^ expected)}")
    return modules, resources, blocked


def check_plan(plan, modules, resources, blocked):
    require(not plan["excluded"] and not plan["templates"], "unexpected exclusions or templates")
    require(plan["blocked"] == {name: REASON for name in blocked},
            "unexpected strict audit blockers or reasons")
    for kind, expected in (("modules", modules), ("resources", resources)):
        actual = {name for name in plan[kind] if name.startswith(SITE)}
        require(actual == expected, f"unexpected site {kind}: {sorted(actual ^ expected)}")


def check_database(state, active):
    database = state / "db/site.sqlite"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        options = dict(db.execute("""
            SELECT option_name, option_value FROM wp_options WHERE option_name IN
            ('template','stylesheet','show_on_front','active_plugins','fixture_suffix')
        """))
        expected = {"template": "fixture", "stylesheet": "fixture", "show_on_front": "page",
                    "active_plugins": "a:0:{}"}
        if active:
            expected.update(active_plugins='a:1:{i:0;s:19:"fixture/fixture.php";}', fixture_suffix="!")
        require(options == expected, "persisted theme or activation options differ")
        rows = db.execute("""
            SELECT post_type, post_status, post_title, post_content FROM wp_posts
            JOIN wp_options ON ID = option_value WHERE option_name = 'page_on_front'
        """).fetchall()
        require(rows == [("page", "publish", "WordPress", "Hello from SQLite")],
                "published front page differs")


def request(command, state, secret, phase, trace=False):
    env = {"HOME": str(state), "TMPDIR": str(state), "PATH": "", "SITE_SECRET": secret}
    if trace:
        env["PHPC_VM_TRACE"] = "1"
    result = subprocess.run([*command, phase], cwd=state, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=60)
    if result.returncode == 2 and result.stderr == b"Missing PDO SQLite\n":
        raise ValueError("SDK missing PDO SQLite")
    return result.returncode, result.stdout, result.stderr


def exercise(command, state, *, moved=False, seeded=False):
    secret = secrets.token_hex(32)
    if not seeded:
        (state / "db").mkdir(parents=True)
        require(request(command, state, secret, "install") == (0, b"installed\n", b""),
                "WordPress installation failed")
        check_database(state, False)
        require(request(command, state, secret, "render") == (0, PAGE, b""),
                "front page without plugins differs")
        print(f"{state.name}: installed, verified SQLite and rendered the front page")
        activation = request(command, state, secret, "activate")
        if moved and activation == (5, WARNING, b"Plugin header missing\n"):
            check_database(state, False)
            print("BLOCKED discovery: get_plugins could not read the compiled plugin header")
            return False
        require(activation == (0, b"activated\n", b""), "unexpected plugin discovery/activation result")
    check_database(state, True)
    page = request(command, state, secret, "render")
    warned = moved and page == (0, WARNING + ACTIVE_PAGE, b"")
    require(warned or page == (0, ACTIVE_PAGE, b""), "active plugin front page differs")
    check_database(state, True)
    if moved:
        status, body, trace = request(command, state, secret, "render", trace=True)
        lines = trace.splitlines()
        required = BOOT | TEMPLATES | {PLUGIN, "wp-content/plugins/fixture/includes/greeting.inc"}
        require((status, body) == page[:2] and all(line.startswith(b"phpc_vm ") for line in lines)
                and {f"phpc_vm {SITE}{name}".encode() for name in required}.issubset(lines),
                "missing VM execution or unexpected trace output")
        print(f"{state.name}: traced bootstrap, plugin, dynamic include and theme templates")
    if warned:
        print("BLOCKED active page: expected HTML preceded by a plugin header warning")
    else:
        print(f"{state.name}: active plugin and rendered page verified")
    return not warned


def run(inputs, sdk, phpc, root):
    php = sdk / "bin/php"
    moved = root / "moved"
    moved.mkdir()
    binary = moved / "site"
    seeded = root / "preactivated"
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        build = Path(scratch)
        app = stage(inputs, build)
        additional = (HERE / "short-tag-assets.txt").read_text().splitlines()
        modules, resources, blocked = inventory(build / "wordpress", ASSETS.union(additional))
        env = {"PATH": f"{sdk}/bin:{os.environ['PATH']}", "PHPC_EMBED_RUNTIME": str(sdk),
               "HOME": scratch, "TMPDIR": scratch, "COMPOSER_DISABLE_NETWORK": "1"}

        def tool(label, *args):
            result = subprocess.run(args, cwd=app, env=env, stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=300)
            require(result.returncode == 0, f"{label} exited {result.returncode}")
            return result.stdout

        entry = app / "main.php"
        tool("SDK PDO SQLite preflight", php, "-n", entry, "extensions")
        tool("offline Composer install", php, "-n", build / "composer.phar", "--no-plugins",
             "--no-scripts", "--no-interaction", "update", "--no-dev", "--no-audit")
        stock = root / "stock"
        exercise([php, "-n", entry], stock)
        plan = json.loads(tool("audit", phpc, "audit", entry))["plan"]
        check_plan(plan, modules, resources, blocked)
        if blocked:
            print(f"BLOCKED full packaging: {len(blocked)} static assets contain <?")
            for name in sorted(blocked):
                (app / name).unlink()
            stock = root / "stock-reduced"
            exercise([php, "-n", entry], stock)
            plan = json.loads(tool("reduced audit", phpc, "audit", entry))["plan"]
            check_plan(plan, modules, resources, set())
        print(f"Audit: {len(plan['modules'])} modules, {len(plan['resources'])} resources")
        tool("embedded build", phpc, "standalone", "--embedded", "--composer", entry, build / "site")
        (build / "site").rename(binary)
        (seeded / "db").mkdir(parents=True)
        with closing(sqlite3.connect((stock / "db/site.sqlite").as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(seeded / "db/site.sqlite")) as dest:
                src.backup(dest)

    # No staged WordPress, Composer installation, build directory or PHP on PATH.
    fresh = exercise([binary], root / "relocated", moved=True)
    active = exercise([binary], seeded, moved=True, seeded=True)
    return not blocked and fresh and active


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, help="directory with the three pinned artifacts")
    parser.add_argument("--phpc", type=Path, default=HERE.parents[2] / "target/release/phpc")
    args = parser.parse_args()
    if not os.environ.get("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to an embedded SDK installation")
    sdk = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve(strict=True)
    with tempfile.TemporaryDirectory() as directory:
        if not run(args.inputs, sdk, args.phpc.resolve(strict=True), Path(directory).resolve()):
            sys.exit("FAIL WordPress: full parity blocked")
    print("PASS WordPress")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        print(f"FAIL WordPress: {error}", file=sys.stderr)
        sys.exit(2)
    except (OSError, KeyError, sqlite3.Error, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(f"FAIL WordPress: {type(error).__name__}", file=sys.stderr)
        sys.exit(2)
