"""Compare checkout replay costs on escaped keys, duplicates and invalid orders."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from functools import partial

sys.dont_write_bytecode = True
import batch

FALLBACK = b"phpc_native_3 fallback\nphpc_native_2 fallback\n" + batch.PRICING_TRACE.encode()
REPLAY = b"phpc_native_3 fallback\nphpc_native_2 replay\n" + batch.PRICING_TRACE.encode()


def duplicates(payload, every):
    data, expected = bytearray(), bytearray()
    old, new = bytearray(), bytearray()
    for index, record in enumerate(payload.splitlines(), 1):
        order = json.loads(record)
        if index % every == 0:
            # Keep both keys on the wire, but price the last value independently.
            discount = (order["discount_percent"] + 25) % 51
            record = record[:-1] + f',"discount_percent":{discount}}}'.encode()
            order["discount_percent"] = discount
            old.extend(FALLBACK)
            new.extend(REPLAY)
        else:
            old.extend(batch.FUSED_TRACE)
            new.extend(batch.FUSED_TRACE)
        data.extend(record + b"\n")
        expected.extend(f'{{"total_cents":{batch.total(order)}}}\n'.encode())
    return bytes(data), bytes(expected), bytes(old), bytes(new)


def fixtures(count):
    payload, expected, _ = batch.fixture(count)
    native = batch.FUSED_TRACE * count
    fallback = FALLBACK * count
    yield "canonical", payload, expected, native, native, 0, 0
    yield "escaped_metadata", batch.fixture(count, 1, True)[0], expected, fallback, native, 0, 0
    schema = payload.replace(b'"items"', br'"\u0069tems"')
    schema = schema.replace(b'"unit_cents"', br'"\u0075nit_cents"')
    yield "escaped_schema", schema, expected, fallback, native, 0, 0
    # Rotate through all 64 carts and exercise a duplicate even on tiny runs.
    for name, every in (("duplicate_mixed", min(count, 7)), ("duplicate_all", 1)):
        yield name, *duplicates(payload, every), count // every, 0


def duplicate_fixtures(count):
    """Compare the replay build with native last-value handling."""
    payload, expected, _ = batch.fixture(count)
    native = batch.FUSED_TRACE * count
    yield "canonical", payload, expected, native, native, 0, 0
    for name, every in (("duplicate_mixed", min(count, 7)), ("duplicate_all", 1)):
        data, output, _, replay = duplicates(payload, every)
        yield name, data, output, replay, native, count // every, 0

    # Insert an invalid earlier value. Only the original fields survive.
    rows = payload.replace(b'"quantity":', br'"quantit\u0079":"old","quantity":')
    yield "row_alias", rows, expected, REPLAY * count, native, count, 0
    del rows
    lists = payload.replace(b'"items":', b'"items":[{}],"items":')
    yield "replaced_list", lists, expected, REPLAY * count, native, count, 0
    del lists

    # Genuine misses must reach the original PHP exception path.
    miss = b"phpc_native_3 fallback\nphpc_native_2 replay\n" * count

    def errors(message):
        return b"".join(b'{"line":%d,"error":"%s"}\n' % (i, message) for i in range(1, count + 1))

    early = payload.replace(b'"items":[', b'"items":[{"unit_cents":1,"quantity":0},')
    yield ("early_invalid", early, errors(b"items[0].quantity must be an integer from 1 to 1000"),
           miss, miss, 0, 1)
    del early
    late = payload.replace(b'}\n', b',"discount_percent":-1}\n')
    yield ("duplicate_invalid", late, errors(b"discount_percent must be an integer from 0 to 50"),
           miss, miss, count, 1)


def compare(tmp, args, report):
    env = os.environ.copy()
    env.pop("PHPC_TRACE", None)
    plain = report["php_command"] = batch.run.modes()["plain"]
    commands = {}
    for name in ("old", "new"):
        path = Path(getattr(args, name)).resolve(strict=True)
        cmd = plain + ["-d", f"extension={path / 'native.so'}"]
        probe, _ = batch.run.invoke(cmd + [batch.run.HERE / "warm.php"])
        batch.run.check_mode("plain", json.loads(probe))
        commands[name] = cmd + [path / "main.php", "--batch", "--buffered"]

    generate = duplicate_fixtures if args.duplicates else fixtures
    for name, payload, expected, old, new, duplicate_count, status in generate(args.orders):
        group = report["cases"][name] = dict(
            input_bytes=len(payload), output_bytes=len(expected), duplicate_orders=duplicate_count,
            expected_status=status,
            preflight_errors={}, rows={})
        data = batch.stage_input(args.input, tmp / "orders.ndjson", payload)
        launch = partial(batch.launch, status=status)
        variants = {}
        for build, trace in (("old", old), ("new", new)):
            variants[build] = (commands[build], env, data, expected)
            try:
                launch(*variants[build], trace)
            except (ValueError, subprocess.TimeoutExpired) as error:
                group["preflight_errors"][build] = str(error)
        if group["preflight_errors"]:
            report["failed"] = True
            continue
        rows = group["rows"] = batch.run.measure(variants, args.rounds, launch, args.orders, 1)
        report["failed"] |= any(row["failures"] for row in rows.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", help="trusted dc88e73 build, or a281459 with --duplicates")
    parser.add_argument("new", help="trusted updated reusable build directory")
    parser.add_argument("--orders", type=int, default=50000)
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--duplicates", action="store_true",
                        help="compare a281459 and current builds on duplicates and validation errors")
    batch.input_argument(parser)
    args = parser.parse_args()
    if min(args.orders, args.rounds) < 1:
        parser.error("orders and rounds must be positive")

    report = dict(settings=vars(args), load_before=os.getloadavg(), cases={}, failed=False)
    try:
        report["php"] = batch.run.invoke(batch.run.PHP + ["-v"])[0].decode().strip()
        with tempfile.TemporaryDirectory() as tmp:
            compare(Path(tmp), args, report)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        report.update(failed=True, error=str(error))
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())
