"""Translate the packer's CLI calls to the selected local SAPI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    cli, profile, binary, env, flags = json.loads(Path(__file__).with_name("config.json").read_text())
    args = sys.argv[1:]
    # OPcache can fold ini_get() when producing the cached opcodes. Keep
    # the reviewed cache mode identical at compile time and at execution.
    if profile == "opcache" and "opcache.file_cache_only=0" in flags:
        args = ["opcache.file_cache_only=0" if a == "opcache.file_cache_only=1" else a
                for a in args]
        if "-r" in args:
            args[:0] = ["-d", f"opcache.lockfile_path={Path(__file__).parent}"]
    # Keep tokenization on the CLI. Fingerprint and compile the bundle
    # under the destination SAPI, which has its own Zend system ID.
    if profile in ("cgi", "phpdbg") and "-r" in args and "zend_extension=opcache" in args:
        i = args.index("-r")
        # Timestamp validation is disabled. Never reuse a cached probe name.
        with tempfile.NamedTemporaryFile(dir=Path(__file__).parent, suffix=".php", delete=False) as f:
            probe = Path(f.name)
        tail = args[i+2:]
        if tail[:1] == ["--"]:
            tail = tail[1:]
        options = [*args[:i], "-d", f"opcache.lockfile_path={probe.parent}", *flags]
        if profile == "cgi":
            # CGI registers a different set of functions outside a request.
            # Use a real request and pass the packer's argv out of band.
            os.environ.update(SCRIPT_FILENAME=str(probe), REDIRECT_STATUS="1", REQUEST_METHOD="GET",
                              QUERY_STRING="", PHPC_PREPARE_ARGS=json.dumps([str(probe), *tail]))
            probe.write_text("<?php $argv=json_decode(getenv('PHPC_PREPARE_ARGS')); " + args[i+1])
            result = subprocess.run([binary, *options], stdout=subprocess.PIPE)
            headers, sep, body = result.stdout.partition(b"\r\n\r\n")
            if not sep or not headers.startswith(b"X-Powered-By: PHP/"):
                sys.exit(f"invalid CGI setup response {result.stdout[:200]!r}")
            sys.stdout.buffer.write(body)
            sys.exit(result.returncode)
        probe.write_text("<?php " + args[i+1])
        os.execv(binary, [binary, "-qrr", *options, str(probe), *tail])
    if args[-3:-2] != ["-f"] or args[-1:] != ["--"]:
        os.execv(cli, [cli, *args])
    options, script = args[:-3], args[-2]
    if profile == "cgi":
        os.environ.update(env, SCRIPT_FILENAME=script)
        os.execv(binary, [binary, *options, *flags])
    if profile == "phpdbg":
        # phpdbg reads the file itself for the interactive source listing.
        script = next((s.split("=", 1)[1] for s in options if s.startswith("phpc.entry=")), script)
        os.execv(binary, [binary, "-qIb", *options, *flags, script])
    if "zend_extension=opcache" in options:
        flags = [*flags]
        i = flags.index("zend_extension=opcache")
        del flags[i-1:i+1]
    os.execv(cli, [cli, *options, *flags, *args[-3:]])


if __name__ == "__main__":
    main()
