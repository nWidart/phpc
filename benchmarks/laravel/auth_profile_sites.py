"""Timing sites for disposable Laravel auth builds. Fail closed on source drift."""
import re


def patch(path, edits):
    code = path.read_text()
    for before, after in edits:
        if code.count(before) != 1:
            raise ValueError(f"unrecognized instrumentation site in {path.name}: {before[:60]}")
        code = code.replace(before, after)
    path.write_text(code)


def timed(body, name):
    return f"""
        $profileSpan = \\AuthProfile::begin();
        try {{
            {body}
        }} finally {{
            \\AuthProfile::end($profileSpan, {name});
        }}"""


def methods(path, sites):
    # The fixture methods have a one-line signature and a four-space
    # closing brace. Include code injected directly after the opening brace.
    code = path.read_text()
    edits = []
    for method, name in sites.items():
        pattern = rf"^    (?:public|protected) function {method}\(.*?\)(?:: \w+)?\n    {{"
        match, = re.finditer(pattern, code, re.MULTILINE)
        end = code.index("\n    }", match.end())
        edits.append((code[match.start():end], match.group() + timed(code[match.end():end], name)))
    patch(path, edits)


def instrument_container(root):
    # A separate pass avoids adding a timer to every make() in the
    # framework pass. Include early returns from generated fast paths.
    methods(root / "Foundation/Application.php", {
        "make": "'make.'.$profileService",
    })
    # The fallback path can overwrite $abstract with its canonical alias.
    start = "$profileSpan = \\AuthProfile::begin();"
    patch(root / "Foundation/Application.php", [
        (start, "$profileService = is_string($abstract) ? $abstract : get_debug_type($abstract);\n" + start),
    ])


def instrument_framework(root, entry):
    # Include the destination in the nesting tree so that the innermost
    # middleware never gets charged for routing or running the action.
    pipeline = root / "Pipeline/Pipeline.php"
    if "phpc_pipeline(" in pipeline.read_text():
        raise ValueError("--framework requires the standard pipeline")
    destination = "return $destination($passable);"
    make = "$pipe = $this->getContainer()->make($name);"
    patch(pipeline, [
        (destination, timed(destination, "'destination'")),
        ("return function ($passable) use ($stack, $pipe) {", r"""
            return function ($passable) use ($stack, $pipe) {
                $sliceSpan = \AuthProfile::begin();"""),
        (make, timed(make, "'make.'.$name")),
        ("""return $this->handleCarry($carry);
                } catch (Throwable $e) {
                    return $this->handleException($passable, $e);
                }""", r"""return $this->handleCarry($carry);
                } catch (Throwable $e) {
                    return $this->handleException($passable, $e);
                } finally {
                    \AuthProfile::end($sliceSpan, 'slice.'.($name ?? get_debug_type($pipe)));
                }"""),
    ])
    kernel = root / "Foundation/Http/Kernel.php"
    calls = {
        "$this->app['events']->dispatch(new Terminating);": "'event'",
        "$this->terminateMiddleware($request, $response);": "'middleware'",
        "$this->app->terminate();": "'application'",
        "$instance = $this->app->make($name);": "'make.'.$name",
        "$instance->terminate($request, $response);": "'callback.'.$name",
    }
    patch(kernel, [(call, timed(call, name)) for call, name in calls.items()])
    router = root / "Routing/Router.php"
    patch(router, [(call, timed(call, name)) for call, name in {
        "$response = new JsonResponse($response);": "'response.json'",
        "return $response->prepare($request);": "'response.prepare'",
    }.items()])
    # Keep the actual memory handler intact, including locking and rotation.
    store = root / "Session/Store.php"
    read = "$data = $this->handler->read($this->getId())"
    write = """$this->handler->write($this->getId(), $this->prepareForStorage(
            $this->serialization === 'json' ? json_encode($this->attributes, JSON_INVALID_UTF8_SUBSTITUTE) : serialize($this->attributes)
        ));"""
    destroy = "$this->handler->destroy($this->getId());"
    patch(store, [
        (f"if ({read}) {{", timed(read + ";", "'session.read'") + "\n        if ($data) {"),
        (write, timed(write, "'session.serializeAndWrite'")),
        (destroy, timed(destroy, "'session.destroy'")),
    ])
    sites = {
        "Routing/Router": ["findRoute", "gatherRouteMiddleware", "prepareResponse"],
        "Routing/Pipeline": ["handleException"],
        "Routing/Route": ["run"],
        "Routing/CallableDispatcher": ["resolveParameters"],
        "Session/Middleware/StartSession": ["getSession", "startSession", "storeCurrentUrl",
                                             "addCookieToResponse", "saveSession"],
        "Cookie/Middleware/EncryptCookies": ["encrypt", "decrypt"],
        "Http/Middleware/HandleCors": ["hasMatchingPath"],
        "Foundation/Application": ["maintenanceMode"],
        "Foundation/FileBasedMaintenanceMode": ["active"],
        "Foundation/Http/Middleware/PreventRequestForgery": ["tokensMatch", "addCookieToResponse"],
        "Auth/AuthManager": ["createSessionDriver"],
        "Auth/SessionGuard": ["user", "loginUsingId", "logout"],
    }
    for file, names in sites.items():
        cls = file.split("/")[-1]
        methods(root / (file + ".php"), {method: f"'{cls}.{method}'" for method in names})

    # These routes use a closure, including a deliberate abort(409).
    code = entry.read_text()
    start = code.index("$guard = Auth::guard('web');")
    body = code[start:code.index("\n    };", start)]
    patch(entry, [(body, timed(body, "'action'"))])
