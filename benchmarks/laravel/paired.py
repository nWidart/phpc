"""Compare complete Laravel HTTP builds and separately time controller injection."""
import argparse
import base64
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from compare import HERE, NATIVE, launch, summary

ACTION = b"phpc_action App\\Http\\Controllers\\QuoteController::__invoke\n"
SESSION = b"phpc_session xsrf\nphpc_session cookie\nphpc_session flash\n"
HISTORY = b"phpc_history url\nphpc_history route\n"
PACK = b"phpc_envelope pack\n" * 2
UNPACK = b"phpc_envelope unpack\n" * 2
BODY = b'{"currency":"EUR","total":3699}\n'


VARIANTS = ("base", "actions", "session", "both", "all", "transients", "pipeline")


def pipeline_trace(depth, visited):
    return (f"phpc_pipeline start {depth}\n" +
            "".join(f"phpc_pipeline next {i}\n" for i in range(visited))).encode()


QUOTE_PIPELINE = pipeline_trace(8, 8) + pipeline_trace(7, 7)


def transient_trace(requests):
    # The first dispatch populates Laravel's scope map. Its termination and
    # every subsequent dispatch and termination can use the native check.
    route = [r"Illuminate\Cookie\Middleware\EncryptCookies",
             r"Illuminate\Cookie\Middleware\AddQueuedCookiesToResponse",
             r"Illuminate\View\Middleware\ShareErrorsFromSession",
             r"Illuminate\Foundation\Http\Middleware\PreventRequestForgery",
             r"Illuminate\Routing\Middleware\SubstituteBindings",
             r"App\Http\Middleware\QuoteCurrency"]
    outer = [r"Illuminate\Http\Middleware\ValidatePathEncoding",
             r"Illuminate\Foundation\Http\Middleware\InvokeDeferredCallbacks",
             r"Illuminate\Http\Middleware\TrustProxies",
             r"Fruitcake\Cors\CorsService", r"Illuminate\Http\Middleware\HandleCors",
             r"Illuminate\Foundation\Http\Middleware\PreventRequestsDuringMaintenance",
             r"Illuminate\Http\Middleware\ValidatePostSize",
             r"Illuminate\Foundation\Http\Middleware\TrimStrings",
             r"Illuminate\Foundation\Http\Middleware\ConvertEmptyStringsToNull"]
    terminate = route + outer
    dispatch = outer + route + [r"App\Services\Pricing"]
    names = terminate + (dispatch + terminate) * (requests - 1)
    return "".join(f"phpc_transient {name}\n" for name in names).encode()


def bench(args, tmp, result):
    env = dict(PATH=os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false",
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(), TMPDIR=str(tmp))
    cases = {}
    probes = {"check_actions.php": 6, "check_middleware.php": 0, "check_cookies.php": 4,
              "check_session.php": 0, "check_history.php": 0, "check_signature.php": 0,
              "check_termination.php": 0, "check.php": 0, "check_pipeline.php": 0}
    expected = {}
    for probe in probes:
        out, err, _ = launch(["php", "-n", HERE / probe, args.stock], tmp, env, PHPC_STATE_DIR=str(tmp / "stock"))
        if not out or err:
            raise ValueError(f"invalid stock {probe} result")
        expected[probe] = out
    for label in VARIANTS:
        pair = getattr(args, label)
        if not pair:
            continue
        root, vm = pair
        cli = ["php", "-n", "-d", f"extension={root}/native.so"]
        app = root / "app"
        cases[label] = {"php": cli + [app / "request.php", "json"], "vm": [vm, "json"],
                        "resolve": cli + [HERE / "parameters.php", app]}
        result["samples_ns"][label] = {k: [] for k in cases[label]}
        transients = label in ("transients", "pipeline")
        complete = transients or label == "all"
        planned = complete or label in ("actions", "both")
        session = complete or label in ("session", "both")
        state = dict(env, PHPC_STATE_DIR=str(tmp / label))
        for probe, hits in probes.items():
            out, err, _ = launch(cli + [HERE / probe, app], tmp, state, PHPC_ACTION_TRACE="1")
            if expected[probe] != out or err != ACTION * (hits if planned else 0):
                raise ValueError(f"{label} {probe} mismatch: {err[:160]!r}")
        if transients:
            out, err, _ = launch(cli + [HERE / "check_termination.php", app], tmp, state,
                                 PHPC_DI_TRACE="1", PHPC_TRANSIENT_TRACE="1")
            # Warm factory, nested registration, then an instance. Throwing
            # factories must never reach the constructor trace or replay.
            if (out != expected["check_termination.php"]
                    or err.count(b"phpc_di construct Consumer\n") != 3
                    or err.count(b"phpc_transient Consumer\n") != 1):
                raise ValueError("Missing constructor plan or incorrect callback handling")
        for kind in ("php", "vm"):
            cmd = cases[label][kind] + ["3"]
            flags = {"PATH": ""} if kind == "vm" else {}
            for flag, proof in (("PHPC_TRACE", NATIVE * 3), ("PHPC_HTTP_TRACE", b"phpc_http native 7\n" * 5),
                                ("PHPC_ACTION_TRACE", ACTION * 3 if planned else b""),
                                ("PHPC_SESSION_TRACE", SESSION * 3 if session else b""),
                                ("PHPC_HISTORY_TRACE", HISTORY * 3 if complete else b""),
                                ("PHPC_ENVELOPE_TRACE", PACK * 3 if complete else b""),
                                ("PHPC_TRANSIENT_TRACE", transient_trace(3) if transients else b""),
                                ("PHPC_PIPELINE_TRACE", QUOTE_PIPELINE * 3 if label == "pipeline" else b"")):
                out, err, _ = launch(cmd, tmp, state, **flags, **{flag: "1"})
                if out != BODY or err != proof:
                    raise ValueError(f"{label} {kind} {flag} failed: {err[:160]!r}")
            if kind == "vm":
                out, err, _ = launch(cmd, tmp, state, PATH="", PHPC_VM_TRACE="1")
                required = [b"/Routing/ControllerDispatcher.php\n"]
                if complete:
                    required += [b"/Session/Store.php\n", b"/Encryption/Encrypter.php\n"]
                if transients:
                    required.append(b"/Container/Container.php\n")
                if label == "pipeline":
                    required += [b"/Pipeline/Pipeline.php\n", b"/Routing/Pipeline.php\n"]
                if out != BODY or any(path not in err for path in required):
                    raise ValueError("Missing VM framework module")
    result["load_start"] = os.getloadavg()
    for i in range(args.rounds):
        names = list(cases)
        shift = i // 2 % len(names)
        order = names[shift:] + names[:shift]
        if i % 2:
            order.reverse()
        result["order"].append(order)
        for kind in ("php", "vm", "resolve"):
            for label in order:
                state = dict(env, PHPC_STATE_DIR=str(tmp / label), PHPC_BENCH="1")
                if kind == "vm":
                    state["PATH"] = ""
                n = args.requests if kind != "resolve" else args.resolutions
                cmd = cases[label][kind] + [str(n + int(kind != "resolve"))]
                out, err, _ = launch(cmd, tmp, state)
                if kind == "resolve":
                    if err:
                        raise ValueError(f"unexpected diagnostic stderr {err[:160]!r}")
                    elapsed = int(out)
                else:
                    if out != BODY:
                        raise ValueError(f"{label} invalid body")
                    elapsed = int(err)
                if elapsed <= 0:
                    raise ValueError("invalid timer")
                result["samples_ns"][label][kind].append(elapsed / n)
    result["load_end"] = os.getloadavg()
    result["reference"] = next(iter(cases))
    for label, samples in result["samples_ns"].items():
        result["stats"][label] = {}
        for kind, ns in samples.items():
            baseline = result["samples_ns"][result["reference"]][kind]
            differences = [a-b for a, b in zip(baseline, ns)]
            result["stats"][label][kind] = dict(ns=summary(ns), per_second=1e9/statistics.mean(ns),
                wins=sum(d > 0 for d in differences), paired_saved_ns=statistics.median(differences))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=lambda p: Path(p).resolve(), required=True)
    for name in VARIANTS:
        parser.add_argument("--"+name, nargs=2, metavar=("REUSABLE", "VM"), type=lambda p: Path(p).resolve())
    parser.add_argument("--rounds", default=20, type=int)
    parser.add_argument("--requests", default=1000, type=int)
    parser.add_argument("--resolutions", default=10000, type=int)
    args = parser.parse_args()
    if min(args.rounds, args.requests, args.resolutions) <= 0:
        parser.error("require positive sample sizes")
    if not args.base and (args.actions or args.session):
        parser.error("individual action or session comparisons require --base")
    if sum(bool(getattr(args, name)) for name in VARIANTS) < 2:
        parser.error("provide at least two builds")
    if args.pipeline and not args.transients:
        parser.error("--pipeline requires --transients as a control")
    if args.transients and not (args.all or args.pipeline):
        parser.error("--transients requires --all as a control")
    result = dict(failed=True, cpus=os.cpu_count(), order=[], samples_ns={}, stats={},
                  requests=args.requests, resolutions=args.resolutions, rounds=args.rounds)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args, Path(tmp).resolve(), result)
        result["failed"] = False
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    print(json.dumps(result, indent=2))
    return int(result["failed"])


if __name__ == "__main__":
    raise SystemExit(main())
