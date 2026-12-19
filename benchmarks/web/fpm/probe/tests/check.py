"""Run inside a disposable Linux container with the two private loader fixtures."""
import os
from pathlib import Path
import subprocess

from spans import ROW, SCHEMA, validate

spans = Path("/tmp/spans")
for version, hook in (("previous", 1), ("current", 2)):
    subprocess.run(["cc", "-O2", "-I" + version, "-c", "loader.c", "-o", "embedded_cache.o"], check=True)
    subprocess.run(["ar", "rcs", "libphpc.a", "embedded_cache.o"], check=True)
    env = dict(os.environ, CLOCKS="1")
    # Match the SDK link, then expose nested zlib references to GNU ld too.
    for mode in ("-Bdynamic", "-Bstatic"):
        link = ["/probe/cc", "-O2", "-Wl,--gc-sections,--wrap=clock_gettime", "web.c",
                "libphpc.a", "-Wl,--as-needed", "-Wl," + mode, "-lz", "-Wl,-Bdynamic", "-o", "control"]
        subprocess.run(link, check=True)
        plain = subprocess.check_output(["./control"])
        assert not spans.exists()
        subprocess.run([*link, "-DTIMED"], env=env, check=True)
        assert subprocess.check_output(["./control"]) == plain
        raw, first, second, corrupt, recovered, checksum, last = plain.splitlines()
        assert raw.isdigit() and first == second == recovered == last == raw
        assert corrupt == b"phpc: invalid compressed VM image"
        assert checksum == b"phpc: invalid embedded VM checksum"

        data = spans.read_bytes()
        spans.unlink()
        header, *records = ROW.iter_unpack(data)
        assert header[0] == SCHEMA and not any(map(any, records[6:]))
        for i, record in enumerate(records[:6]):
            if i in (2, 4):
                assert record[11] == 0  # The worker recovered, but this request is unusable.
                continue
            assert record[11] == hook
            # The fixture runs only the worker. Use zero supervisor handoff delays.
            row = list(record)
            row[0], row[3], row[5] = row[1], row[2], row[4]
            validate(row, "quote" if i == 1 else "cart", i == 0, SCHEMA)

    # A missing reference must fail preflight even if other objects use zlib.
    missing = "inflateEnd" if hook == 2 else "uncompress"
    subprocess.run(["objcopy", "--redefine-sym", missing + "=unknown", "embedded_cache.o"], check=True)
    subprocess.run(["ar", "rcs", "libphpc.a", "embedded_cache.o"], check=True)
    result = subprocess.run(link, env=env, capture_output=True)
    assert result.returncode and b"unsupported embedded loader hooks" in result.stderr
