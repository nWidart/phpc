"""Build matched macOS CLI pairs with the two private SDK copies."""
import argparse
import os
from pathlib import Path
import shutil
import tempfile

import dispatch_apps as apps

SIDES = ("before", "direct")
CASES = ("literal", "symfony", "laravel")
EXPECTED = {**apps.EXPECTED, "literal": b"1835008,1835008,1835008\n"}


def fixtures(src, frameworks):
    for app in ("symfony", "laravel"):
        project = src / app
        shutil.copytree(frameworks / app, project)
        lock = apps.ROOT / "examples/frameworks" / app / "composer.lock"
        if ((project / "composer.lock").read_bytes() != lock.read_bytes()
                or apps.packages(lock) != apps.packages(project / "vendor/composer/installed.json")):
            raise ValueError(f"{app}: expected locked production dependencies")
    (src / "symfony/console.php").unlink()
    shutil.copyfile(apps.HERE / "dispatch/symfony.php", src / "symfony/main.php")
    literal = src / "literal"
    literal.mkdir()
    (literal / "main.php").write_text("""<?php
$values = [];
register_shutdown_function(function () use (&$values) {
    echo implode(',', array_map('strlen', $values)), "\\n";
});
for ($i = 0; $i < 3; $i++) {
    $values[] = require __DIR__.'/data.php';
}
""")
    (literal / "data.php").write_text("<?php return '" + "x" * (1792 * 1024) + "';")


def build(root, compiler, frameworks):
    pairs = root / "pairs"
    pairs.mkdir(mode=0o700)
    (pairs / "cc").symlink_to(apps.HERE / "arena_cc.py")
    sdk = root / "before/install"
    php = sdk / "bin/php"
    env = dict(PATH=f"{pairs}:{sdk}/bin:{os.environ['PATH']}", PHPC_EMBED_RUNTIME=str(sdk),
               NEXT_ARCHIVE=str(root / "direct/install/libphpc.a"))
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        src = Path(tmp)
        fixtures(src, frameworks)
        secret = apps.key()
        for app in CASES:
            entry = src / app / apps.ENTRIES.get(app, "main.php")
            case = "json" if app == "laravel" else app
            state = src / "state" / app
            state.mkdir(parents=True)
            out = apps.run([php, "-n", entry], cwd=state,
                           env=dict(PATH="", APP_KEY=secret, PHPC_STATE_DIR=str(state), TMPDIR=str(state)))
            if out.stderr or out.stdout != EXPECTED[case]:
                raise ValueError(f"{app}: unexpected reference {out}")
            flags = [] if app == "literal" else ["--composer"]
            extra = ["data.php"] if app == "literal" else []
            if app == "laravel":
                audit = src / "audit.json"
                audit.write_bytes(apps.run([compiler, "audit", "--policy", apps.TEMPLATES / "http.json",
                                            entry], env=env).stdout)
                generated = src / "generated"
                apps.run([php, "-n", apps.TEMPLATES / "prepare.php", entry.parent, audit,
                          apps.TEMPLATES / "blade.php", generated],
                         env=dict(env, APP_KEY=secret, PHPC_STATE_DIR=str(src / "prepare")))
                flags += ["--policy", generated / "policy.json"]
            for mode in ("compressed", "raw"):
                pair = pairs / f"{app}-{mode}"
                pair.mkdir()
                storage = ["--raw-modules"] if mode == "raw" else []
                print(pair.name, flush=True)
                result = apps.run([compiler, "standalone", "--embedded", *storage, *flags,
                                   entry, pair / "before", *extra], env=dict(env, PAIR=str(pair)))
                if result.stderr:
                    raise ValueError(result.stderr)
                (pair / "build.log").write_bytes(result.stdout)
                for side in SIDES:
                    dest = root / "moved" / side
                    dest.mkdir(parents=True, exist_ok=True)
                    (pair / side).rename(dest / pair.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("frameworks", type=Path)
    args = parser.parse_args()
    build(args.root.resolve(), args.compiler.resolve(), args.frameworks.resolve())
