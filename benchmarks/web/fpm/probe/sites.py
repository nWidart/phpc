"""Stage matched local SDKs with the verified PHP payload and locally built Rust archives."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

root = Path("/sdk")
manifest = root / "sdk.json"
sdk = json.loads(manifest.read_text())
server = sdk["web_library"]
Path("/sites").mkdir()
for name in ("plain", "timed", "joined", "timed-joined"):
    shutil.copy(f"/{name}.a", root / server)
    sdk["sha256"][server] = hashlib.sha256((root / server).read_bytes()).hexdigest()
    manifest.write_text(json.dumps(sdk))
    for raw in (False, True):
        dest = Path("/sites") / (name + ("-raw" if raw else ""))
        options = ["--raw-modules"] if raw else []
        subprocess.run(["phpc", "build", "--web", *options, "-d", "memory_limit=128M",
                        "index.php", "quote.php", "-o", dest], check=True,
                       env=dict(os.environ, CLOCKS="1" if name.startswith("timed") else "0"))
