"""Prepare the two clean applications and verify trusted release downloads."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from time import monotonic
from urllib.request import urlopen
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
# laravel/laravel v13.11.0, same skeleton and production lock as laravel.py
SKELETON = "https://codeload.github.com/laravel/laravel/legacy.zip/06d016a364a37430eec9cbc52209adce3d7667ce"
SHA256 = "544ee1a789b7f6beff50acd7b331511e61b85e1c24ec89a6386b58508e5df961"


def fixture(root, kind):
    app = root / "app"
    if kind == "laravel":
        archive = root / "laravel.zip"
        with urlopen(SKELETON, timeout=60) as response:
            archive.write_bytes(response.read())
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == SHA256, "check Laravel archive"
        with zipfile.ZipFile(archive) as source:
            source.extractall(root)
        (root / "laravel-laravel-06d016a").rename(app)
        shutil.copy(REPO / "examples/frameworks/laravel/composer.lock", app)
        (app / "resources/views/welcome.blade.php").unlink()
        css, js = "resources/css/app.css", "resources/js/app.js"
        view = "resources/views/inbox.blade.php"
    else:
        css, js = "public/app.css", "public/app.js"
        view = "public/index.php"
    shutil.copytree(HERE / kind, app, dirs_exist_ok=True)
    (app / css).write_text("body { --inbox: teal; color: var(--inbox) }")
    (app / js).write_text("window.inboxReady = true;")
    for path in ["vendor", "node_modules", "public/build", ".env", ".env.docker"]:
        assert not (app / path).exists(), path
    return app, app / view


def edit(view):
    text = view.read_text()
    assert text.count("Inbox A") == 1
    # A previous trial may have left an identical B layer in BuildKit.
    marker = f"Inbox B</h1><!-- {uuid.uuid4().hex} -->"
    view.write_text(text.replace("Inbox A</h1>", marker))


def unpack(archive, root):
    expected = Path(f"{archive}.sha256").read_text().split()
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert expected == [digest, archive.name], archive
    print(archive.name, digest, flush=True)
    subprocess.run(["tar", "-xzf", archive, "-C", root], check=True)
    return root / archive.name[:-7]


def record(phase, start):
    print(json.dumps(dict(phase=phase, seconds=round(monotonic() - start, 4))), flush=True)
