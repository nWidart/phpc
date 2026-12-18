"""Profile authenticated Laravel requests in disposable reusable builds.

Run once without detail flags for phases, then separately with --framework
and --container. Add --memory to each for a private, single-owner store.
Timings include probe overhead, exclude waiting for the initial request line,
and stop before writing diagnostics. One complete warmup scenario is dropped.

distribution and case_distribution report nanoseconds per request (median,
nearest-rank p95, maximum). Hotspots include only requests reaching that
site. Inclusive timings overlap. Self timings exclude other nested hotspots
in the same pass. Pipeline slices include downstream work in inclusive_ns.
For make() and other grouped totals use groups, summed before percentiles.
"""
import argparse
import base64
import collections
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import statistics
import sys
import tempfile

sys.dont_write_bytecode = True
from auth import request, scenario, worker
from auth_profile_sites import instrument_container, instrument_framework, patch
from compare import summary as percentiles
from memory_owner import owner


def instrument(app, clear_sessions, mode):
    entry = app / "auth.php"
    # Keep a staged worker and its matching handler/owner together. Older
    # reusable builds may ship only the array fixture, or no auth entry.
    staged = entry.is_file() and "PHPC_SESSION_MEMORY" in entry.read_text()
    if staged:
        for file in ("memory_owner.php", "memory_session.php"):
            if not (app / file).is_file():
                raise ValueError(f"incomplete staged auth fixture: missing {file}")
    else:
        for file in ("auth.php", "memory_owner.php", "memory_session.php"):
            shutil.copyfile(Path(__file__).with_name(file), app / file)
    shutil.copyfile(Path(__file__).with_name("auth_profile.php"), app / "auth_profile.php")
    patch(entry, [
        ("require __DIR__.'/vendor/autoload.php';", """require __DIR__.'/auth_profile.php';
require __DIR__.'/vendor/autoload.php';"""),
        ("$router = $app['router'];", r"""
        $seen = 0;
        $sessionCount = function ($discard) {
            $count = count($this->storage);
            if ($discard) $this->storage = [];
            return $count;
        };
        $router = $app['router'];"""),
        ("$request = readRequest($line);", """
        AuthProfile::$samples = [];
        AuthProfile::$phase = 'read';
        $GLOBALS['rebindNs'] = $GLOBALS['rebinds'] = $GLOBALS['callbacks'] = $GLOBALS['maxCallbacks'] = 0;
        $t0 = hrtime(true);
        $request = readRequest($line);
        $t1 = hrtime(true);"""),
        ("$response = $kernel->handle($request);", """
            AuthProfile::$phase = 'handle';
            $dispatch = hrtime(true);
            $response = $kernel->handle($request);
            $returned = hrtime(true);"""),
        ("$kernel->terminate($request, $response);", """
        AuthProfile::$phase = 'terminate';
        $t2 = hrtime(true);
        $kernel->terminate($request, $response);
        $t3 = hrtime(true);
        AuthProfile::$phase = 'reset';"""),
        ("Facade::clearResolvedInstances();", """Facade::clearResolvedInstances();
        $t4 = hrtime(true);
        AuthProfile::$phase = 'serialize';"""),
        ("while ($bytes !== '') {", "$t5 = hrtime(true); while ($bytes !== '') {"),
        ("$bytes = substr($bytes, $n);\n        }", """$bytes = substr($bytes, $n);
        }
        $t6 = hrtime(true);
        $used = memory_get_usage();
        $handler = $request->session()->getHandler();
        if ($memoryMode) {
            if (!$memory || $handler !== $memory) throw new LogicException();
            $stored = null;
        } else {
            if ($handler::class !== \\Illuminate\\Session\\ArraySessionHandler::class) throw new LogicException();
            $stored = $sessionCount->call($handler, (++$seen % 18 === 0) && CLEAR_TEST_SESSIONS);
        }
        $record = json_encode([
            'samples' => (object) AuthProfile::$samples,
            'case' => $request->path().'/'.$status, 'read_ns' => $t1-$t0,
            'directory_ns' => $dispatch-$t1, 'handle_ns' => $returned-$dispatch,
            'finish_ns' => $t2-$returned, 'terminate_ns' => $t3-$t2,
            'reset_ns' => $t4-$t3, 'serialize_ns' => $t5-$t4,
            'write_ns' => $t6-$t5, 'total_ns' => $t6-$t0,
            'rebind_ns' => $GLOBALS['rebindNs'], 'callbacks' => $GLOBALS['callbacks'],
            'max_callbacks' => $GLOBALS['maxCallbacks'],
            'rebinds' => $GLOBALS['rebinds'], 'php_bytes' => $used, 'sessions' => $stored,
        ], JSON_THROW_ON_ERROR)."\\n";
        if (file_put_contents(__DIR__.'/timing.jsonl', $record, FILE_APPEND) !== strlen($record)) {
            throw new RuntimeException();
        }
        unset($record);""".replace("CLEAR_TEST_SESSIONS", "true" if clear_sessions else "false")),
    ])
    root = app / "vendor/laravel/framework/src/Illuminate"
    container = root / "Container/Container.php"
    patch(container, [
        ("""foreach ($callbacks as $callback) {
            $callback($this, $instance);
        }""", """$start = hrtime(true);
        foreach ($callbacks as $callback) {
            $callback($this, $instance);
        }
        if ($abstract === 'request' && isset($GLOBALS['rebinds'])) {
            $GLOBALS['rebindNs'] += hrtime(true) - $start;
            ++$GLOBALS['rebinds'];
            $GLOBALS['callbacks'] = count($callbacks);
            $GLOBALS['maxCallbacks'] = max($GLOBALS['callbacks'], $GLOBALS['maxCallbacks']);
        }"""),
    ])

    if mode == "framework":
        instrument_framework(root, entry)
    elif mode == "container":
        instrument_container(root)
    elif mode == "middleware":
        # Time the exact make calls in the standard pipeline and kernel.
        # Leave routes, constructors, callbacks and terminators unchanged.
        patch(entry, [
            ("$t0 = hrtime(true);", """
            $GLOBALS['corsNs'] = $GLOBALS['corsCount'] = 0;
            $GLOBALS['gatherNs'] = $GLOBALS['gatherCount'] = 0;
            $GLOBALS['dispatchNs'] = $GLOBALS['terminateNs'] = 0;
            $GLOBALS['dispatchCount'] = $GLOBALS['terminateCount'] = 0;
            $t0 = hrtime(true);"""),
            ("'case' =>", """'cors_ns' => $GLOBALS['corsNs'], 'cors_count' => $GLOBALS['corsCount'],
            'gather_ns' => $GLOBALS['gatherNs'],
            'gather_count' => $GLOBALS['gatherCount'],
            'dispatch_make_ns' => $GLOBALS['dispatchNs'],
            'terminate_make_ns' => $GLOBALS['terminateNs'],
            'dispatch_count' => $GLOBALS['dispatchCount'],
            'terminate_count' => $GLOBALS['terminateCount'],
            'case' =>"""),
        ])
        if "phpc_pipeline(" in (root / "Pipeline/Pipeline.php").read_text():
            raise ValueError("--middleware requires a build without the lazy pipeline option")
        gather = "return $this->resolveMiddleware($route->gatherMiddleware(), $route->excludedMiddleware());"
        patch(root / "Routing/Router.php", [(gather, f"""
            $started = hrtime(true);
            try {{
                {gather}
            }} finally {{
                $GLOBALS['gatherNs'] += hrtime(true) - $started;
                ++$GLOBALS['gatherCount'];
            }}""")])
        for file, call, phase in (
            ("Pipeline/Pipeline.php", "$pipe = $this->getContainer()->make($name);", "dispatch"),
            ("Foundation/Http/Kernel.php", "$instance = $this->app->make($name);", "terminate"),
        ):
            patch(root / file, [(call, f"""$started = hrtime(true);
                        {call}
                        $elapsed = hrtime(true) - $started;
                        $GLOBALS['{phase}Ns'] += $elapsed;
                        if ($name === \\Illuminate\\Http\\Middleware\\HandleCors::class) {{
                            $GLOBALS['corsNs'] += $elapsed;
                            ++$GLOBALS['corsCount'];
                        }}
                        ++$GLOBALS['{phase}Count'];""")])
    return "build" if staged else "checkout"


def summary(rows):
    fields = [k for k in rows[0] if k.endswith("_ns")]
    return {k: statistics.median(r[k] for r in rows) for k in fields}


def run(command, label, cycles, memory):
    expected = []

    def check(client, path, jar, status, *args, **kwargs):
        expected.append(f"{path[1:]}/{status}")
        return request(client, path, jar, status, *args, **kwargs)

    with ExitStack() as stack:
        key = "base64:" + base64.b64encode(os.urandom(32)).decode()
        if memory:
            directory = stack.enter_context(tempfile.TemporaryDirectory())
            stack.enter_context(owner(command, directory, key))
            command = [shutil.which("env"), f"PHPC_SESSION_DIR={directory}", "PHPC_SESSION_MEMORY=1", *command]
        # auth.worker and owner each supply their own clean state and TMPDIR.
        with worker(label, command, key=key) as client:
            for _ in range(cycles + 1):
                scenario(client, check)
    return expected


PHASES = ("read_ns", "directory_ns", "handle_ns", "finish_ns", "terminate_ns",
          "reset_ns", "serialize_ns", "write_ns")


def validate(row, mode, memory):
    if (not row["rebinds"] or (row["sessions"] is None) != memory
            or sum(row[k] for k in PHASES) != row["total_ns"]
            or any(type(v) is not int or v < 0 for k, v in row.items() if k.endswith("_ns"))):
        raise ValueError("incomplete or inconsistent request timings")
    if mode == "middleware" and not (row["dispatch_count"] and row["terminate_count"] and row["gather_count"] == 2):
        raise ValueError("missing middleware samples, use the standard pipeline")
    if mode not in ("framework", "container"):
        return
    samples = row["samples"]
    for calls, elapsed, own in samples.values():
        if calls < 1 or not 0 <= own <= elapsed:
            raise ValueError("invalid hotspot timing")
    for phase in ("handle", "terminate"):
        measured = sum(v[2] for k, v in samples.items() if k.startswith(phase + "."))
        if not 0 < measured <= row[phase + "_ns"]:
            raise ValueError(f"incomplete {phase} timings")
    if mode == "framework":
        action = int(row["case"].endswith(("/200", "/409")))
        required = {
            "handle.Router.findRoute": 1, "handle.Router.gatherRouteMiddleware": 1,
            "handle.EncryptCookies.decrypt": 1, "handle.EncryptCookies.encrypt": 1,
            "handle.StartSession.startSession": 1, "handle.StartSession.saveSession": 1,
            "handle.session.read": 1, "handle.session.serializeAndWrite": 1,
            "handle.session.destroy": int(row["case"] in ("login/1/200", "login/2/200", "logout/200")),
            "handle.action": action, "handle.CallableDispatcher.resolveParameters": action,
            "handle.Pipeline.handleException": int(not row["case"].endswith("/200")),
            "terminate.Router.gatherRouteMiddleware": 1, "terminate.middleware": 1,
            "terminate.event": 1, "terminate.application": 1,
        }
        for site, count in required.items():
            if samples.get(site, [0])[0] != count:
                raise ValueError(f"unexpected {site} count on {row['case']}")
        # A CSRF failure skips bindings. An authentication failure also
        # stops before bindings. Termination still walks the full list.
        full = 14 + int(row["case"].startswith(("private/", "logout/", "fail/")))
        reached = full - (1 - action)
        for prefix, count in (("handle.slice.", reached), ("handle.make.", reached),
                              ("terminate.make.", full), ("terminate.callback.", 1)):
            if sum(v[0] for k, v in samples.items() if k.startswith(prefix)) != count:
                raise ValueError(f"unexpected {prefix} count on {row['case']}")


def breakdown(rows):
    # Aggregate calls within a request before taking percentiles. Absent
    # sites (e.g. the action on a rejected CSRF token) are not zero samples.
    sites = collections.defaultdict(list)
    groups = collections.defaultdict(list)
    for row in rows:
        totals = collections.defaultdict(lambda: [0, 0])
        for name, sample in row["samples"].items():
            sites[name].append(sample)
            group = totals[".".join(name.split(".", 2)[:2])]
            group[0] += sample[0]
            group[1] += sample[2]
        for name, total in totals.items():
            groups[name].append(total)
    hotspots = {}
    for name, samples in sorted(sites.items()):
        counts, elapsed, own = zip(*samples)
        hotspots[name] = dict(requests=len(samples), calls=sum(counts), calls_per_request=percentiles(counts),
                              inclusive_ns=percentiles(elapsed), self_ns=percentiles(own), total_self_ns=sum(own))
    grouped = {}
    for name, samples in sorted(groups.items()):
        counts, own = zip(*samples)
        grouped[name] = dict(requests=len(samples), calls=sum(counts), calls_per_request=percentiles(counts),
                             self_ns=percentiles(own), total_self_ns=sum(own))
    phases = {k: percentiles([r[k] for r in rows]) for k in rows[0] if k.endswith("_ns")}
    return dict(requests=len(rows), phases=phases, groups=grouped, hotspots=hotspots)


def profile(build, cycles, clear_sessions, mode, memory):
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp).resolve() / "app"
        shutil.copytree(build / "app", app)
        fixture = instrument(app, clear_sessions, mode)
        return measure(app, build, cycles, clear_sessions, mode, memory, fixture)


def measure(app, build, cycles, clear_sessions, mode, memory, fixture):
    """Run a fresh worker in an instrumented temporary project."""
    log = app / "timing.jsonl"
    log.unlink(missing_ok=True)
    command = [shutil.which("php"), "-n", "-d", f"extension={build.resolve()}/native.so",
               app / "auth.php"]
    expected = run(command, build.name, cycles, memory)
    with log.open() as stream:
        rows = [json.loads(line) for line in stream]
    if len(expected) != (cycles + 1) * 18 or [r["case"] for r in rows] != expected:
        raise ValueError("incomplete profile or mismatched response order")
    rows = rows[18:]
    by_case = collections.defaultdict(list)
    for row in rows:
        validate(row, mode, memory)
        by_case[row["case"]].append(row)
    width = 18 * min(10, cycles // 2)
    return dict(build=str(build), fixture=fixture, requests=len(rows), mode=mode, backend="memory" if memory else "array",
                warmup=18, distribution=breakdown(rows),
                case_distribution={k: breakdown(v) for k, v in by_case.items()},
                overall=summary(rows),
                calls={k: sorted(set(r[k] for r in rows)) for k in rows[0] if k.endswith("_count")},
                first=summary(rows[:width]), last=summary(rows[-width:]),
                callbacks=[rows[0]["callbacks"], rows[-1]["callbacks"]],
                rebinds=sorted(set(r["rebinds"] for r in rows)),
                clear_sessions=clear_sessions, sessions=[rows[0]["sessions"], rows[-1]["sessions"]],
                max_callbacks=max(r["max_callbacks"] for r in rows),
                php_bytes=[rows[0]["php_bytes"], rows[-1]["php_bytes"]],
                by_case={k: summary(v) for k, v in by_case.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, nargs="+")
    parser.add_argument("--cycles", type=int, default=200)
    backend = parser.add_mutually_exclusive_group()
    backend.add_argument("--memory", action="store_true", help="use a private SysV session owner and worker")
    backend.add_argument("--clear-sessions", action="store_true",
                         help="empty the private array store after each complete 18-request scenario")
    probes = parser.add_mutually_exclusive_group()
    for mode, help_text in (("middleware", "middleware resolution in dispatch and termination"),
                            ("framework", "pipeline slices, route action, session, auth and termination"),
                            ("container", "Application::make by phase and requested service")):
        probes.add_argument("--" + mode, action="store_const", const=mode, dest="mode", help=help_text)
    parser.set_defaults(mode="phases")
    args = parser.parse_args()
    # Four retained IDs per scenario. Leave headroom for uneven stripe occupancy.
    limit = 500 if args.memory else 1000
    if not 2 <= args.cycles <= limit:
        parser.error(f"use 2 to {limit} cycles")
    print(json.dumps([profile(build, args.cycles, args.clear_sessions, args.mode, args.memory) for build in args.build]))
