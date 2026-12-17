"""Measure warm checkout calls on rotating carts. JSON on stdout."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run

EXAMPLE = run.HERE.parent / "examples/checkout/checkout.php"
SIZES = (1, 4, 16, 64)
CARTS = 16
PASSES = 625
CALLS = CARTS * PASSES
TRACE = "phpc_native_1 native\n"


def carts(lines):
    for cart in range(CARTS):
        items = [dict(unit_cents=99 + (cart * 137 + i * 73) % 1900,
                      quantity=1 + (cart * 7 + i * 5) % 16)
                 for i in range(lines)]
        yield dict(items=items, discount_percent=(cart % 4) * 5)


def total(order):
    subtotal = 0
    for item in order["items"]:
        quantity = item["quantity"]
        amount = item["unit_cents"] * quantity
        subtotal += amount - (amount // 10 if quantity >= 10 else 0)
    subtotal -= subtotal * order["discount_percent"] // 100
    return subtotal + (599 if subtotal < 5000 else 0)


def fixture(tmp):
    # Replace the CLI tail only. Decode once, before warm.php starts its clock.
    prefix, marker, _ = EXAMPLE.read_text().partition("\nfunction priceOrder(")
    if not marker:
        raise ValueError("checkout CLI changed")
    orders = {lines: list(carts(lines)) for lines in SIZES}
    source = tmp / "checkout.php"
    source.write_text(prefix + f"""
$orders = (array) json_decode('{json.dumps(orders)}', false, 16, JSON_THROW_ON_ERROR);

function batch(int $lines): int {{
    global $orders;
    $carts = $orders[$lines];
    $checksum = 0;
    for ($pass = 0; $pass < {PASSES}; ++$pass) {{
        foreach ($carts as $cart) {{
            $checksum += checkout($cart->items, $cart->discount_percent);
        }}
    }}
    return $checksum;
}}
""")
    return source, {lines: PASSES * sum(map(total, group)) for lines, group in orders.items()}


def benchmark(tmp, args, report):
    source, expected = fixture(tmp)
    report["expected_checksums"] = expected
    phpc, _ = run.release()
    build = tmp / "build"
    run.invoke([phpc, "build", source, build])
    if not (build / "native.so").is_file():
        raise ValueError("checkout compiled as Zend only")
    cases = {"stock": ([], source),
             "native": (["-d", f"extension={build / 'native.so'}"], build / "main.php")}

    failed = False
    for mode, cmd in run.modes().items():
        if args.mode and mode != args.mode:
            continue
        group = report["modes"][mode] = dict(command=cmd, rows={})
        for lines, checksum in expected.items():
            try:
                for name, (flags, script) in cases.items():
                    trace = TRACE * CALLS if name == "native" else ""
                    run.warm(cmd + flags, script, mode, lines, 0, 1, trace, expected=checksum)
            except (ValueError, subprocess.TimeoutExpired) as error:
                group["rows"][lines] = {"preflight_error": f"{name}: {error}"}
                failed = True
                continue

            def sample(flags, script):
                return run.warm(cmd + flags, script, mode, lines, args.warmups, args.samples,
                                expected=checksum)

            rows = run.measure(cases, args.rounds, sample, CALLS, args.samples)
            group["rows"][lines] = rows
            failed |= any(row["failures"] for row in rows.values())
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["plain", "opcache", "jit"], help="default: all three")
    for option, default in dict(rounds=2, warmups=3, samples=10).items():
        parser.add_argument("--" + option, type=int, default=default, help=f"default {default}")
    args = parser.parse_args()
    if min(args.rounds, args.warmups, args.samples) < 1:
        parser.error("all counts must be positive")

    report = dict(settings=vars(args), platform=platform.platform(), calls_per_sample=CALLS,
                  load_before=os.getloadavg(), modes={}, failed=True)
    try:
        report["php"] = run.invoke(run.PHP + ["-v"])[0].decode().strip()
        with tempfile.TemporaryDirectory() as tmp:
            report["failed"] = benchmark(Path(tmp), args, report)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())
