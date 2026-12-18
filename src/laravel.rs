// Opt-in specialization of audited Laravel framework paths.
// Only the staged copies change. Preserve source line numbers for exceptions.
mod actions;
mod cookies;
mod dispatch;
mod injected;
mod pins;
mod routes;
mod session;
mod wire;
use crate::{Result, digest};
pub use actions::Actions;
use std::fs;
use std::path::Path;

const APP: &str = "vendor/laravel/framework/src/Illuminate/Foundation/Application.php";
const CONTAINER: &str = "vendor/laravel/framework/src/Illuminate/Container/Container.php";
const APP_HASH: &str = "3f630d948d1b57220bfdc3e1f034ba331016d3e33f59762e4b2cd51d35f6d17f";
const CONTAINER_HASH: &str = "f9d84127dfb36836a5b54c6c1620f12cfb8a794e516e3c2b2f9c06999c9c359f";

const ILLUMINATE: &str = "vendor/laravel/framework/src/Illuminate/";

#[derive(Clone, Copy, PartialEq, Debug)]
enum Revision {
    Original,
    Release,
    Base,
    Eight,
    Ten,
}

impl Revision {
    fn label(self) -> &'static str {
        match self {
            Self::Original => "13.46.0",
            Self::Release => "13.48.0",
            Self::Base => "13.48.0 (3add6c500f)",
            Self::Eight => "13.48.0 (fc7f156e5c)",
            Self::Ten => "13.48.0 (45ae7ca5a6)",
        }
    }

    // All four 13.48 trees declare the same version. Select one coherent
    // set of pins before changing any staged files.
    fn detect(path: &Path) -> Result<Self> {
        let hash = digest(
            &fs::read(path.join(APP))
                .map_err(|e| format!("Laravel specialization requires {APP}: {e}"))?,
        );
        if hash == APP_HASH {
            return Ok(Self::Original);
        }
        if pins::expected(Self::Release, "Foundation/Application.php") != Some(hash.as_str()) {
            return Err(format!("Laravel specialization requires the original Laravel 13.46.0 or audited 13.48.0 {APP}").into());
        }
        Self::identify(|file| {
            Ok(digest(
                &fs::read(path.join(ILLUMINATE).join(file))
                    .map_err(|e| format!("Laravel specialization requires {file}: {e}"))?,
            ))
        })
    }

    fn identify(hash_file: impl Fn(&str) -> Result<String>) -> Result<Self> {
        let mut candidates = vec![Self::Release, Self::Base, Self::Eight, Self::Ten];
        for file in [
            "Collections/Arr.php",
            "Routing/Route.php",
            "Pipeline/Pipeline.php",
        ] {
            let hash = hash_file(file)?;
            candidates.retain(|&rev| pins::expected(rev, file) == Some(hash.as_str()));
            if candidates.is_empty() {
                return Err(
                    format!("Unrecognized or mixed Laravel 13.48.0 sources at {file}").into(),
                );
            }
        }
        match candidates.as_slice() {
            [revision] => Ok(*revision),
            _ => Err("Ambiguous Laravel source revision".into()),
        }
    }
}

#[derive(Clone, Copy)]
struct Sources<'a> {
    path: &'a Path,
    revision: Revision,
}

fn checked(root: Sources<'_>, file: &str, hash: &str) -> Result<String> {
    let source = fs::read_to_string(root.path.join(file))
        .map_err(|e| format!("Laravel specialization requires {file}: {e}"))?;
    let expected = file
        .strip_prefix(ILLUMINATE)
        .and_then(|path| pins::expected(root.revision, path))
        .unwrap_or(hash);
    if digest(source.as_bytes()) != expected {
        let package = if file.starts_with("vendor/nesbot/carbon/") {
            "Carbon 3.15.2".to_owned()
        } else if file.starts_with("vendor/fruitcake/php-cors/") {
            "fruitcake/php-cors 1.4.0".to_owned()
        } else if file.starts_with("vendor/symfony/") {
            "Symfony 8.2.1".to_owned()
        } else {
            format!("Laravel {}", root.revision.label())
        };
        return Err(
            format!("Laravel specialization requires the original {package} {file}").into(),
        );
    }
    Ok(source)
}

fn insert(source: &mut String, marker: &str, template: &str) -> Result<()> {
    let code = template
        .strip_prefix("<?php")
        .unwrap()
        .lines()
        .map(str::trim)
        .filter(|line| !line.starts_with("//"))
        .collect::<Vec<_>>()
        .join(" ");
    let pos = source
        .find(marker)
        .ok_or("missing Laravel insertion point")?;
    source.insert_str(pos + marker.len(), &code);
    Ok(())
}

#[derive(Clone, Copy, PartialEq)]
pub enum Mode {
    Off,
    Di,
    Http {
        actions: bool,
        session: bool,
        cookies: bool,
        history: bool,
        transients: bool,
        pipeline: bool,
        routes: bool,
        wire: bool,
        guards: bool,
        factories: bool,
        injected: bool,
        gather: bool,
        cors: bool,
        dispatch: bool,
    },
}

impl Mode {
    pub fn parse(flag: &str) -> Option<Self> {
        if flag == "--laravel-di" {
            return Some(Self::Di);
        }
        let (mut actions, mut session, mut cookies, mut history) = (false, false, false, false);
        let (mut transients, mut pipeline, mut routes, mut wire) = (false, false, false, false);
        let (mut guards, mut factories) = (false, false);
        let (mut injected, mut gather, mut cors) = (false, false, false);
        let mut dispatch = false;
        if flag != "--laravel-http" {
            for name in flag.strip_prefix("--laravel-http=")?.split(',') {
                let enabled = match name {
                    "actions" => &mut actions,
                    "session" => &mut session,
                    "cookies" => &mut cookies,
                    "history" => &mut history,
                    "transients" => &mut transients,
                    "pipeline" => &mut pipeline,
                    "routes" => &mut routes,
                    "wire" => &mut wire,
                    "guards" => &mut guards,
                    "factories" => &mut factories,
                    "injected" => &mut injected,
                    "gather" => &mut gather,
                    "cors" => &mut cors,
                    "dispatch" => &mut dispatch,
                    _ => return None,
                };
                if *enabled {
                    return None;
                }
                *enabled = true;
            }
        }
        Some(Self::Http {
            actions,
            session,
            cookies,
            history,
            transients,
            pipeline,
            routes,
            wire,
            guards,
            factories: factories || injected || cors,
            injected: injected || cors,
            cors,
            dispatch,
            gather,
        })
    }

    pub fn specialize(self, root: &Path, namespace: &str, actions: &Actions) -> Result<()> {
        if self == Mode::Off {
            return Ok(());
        }

        let root = Sources {
            path: root,
            revision: Revision::detect(root)?,
        };
        let mut app = checked(root, APP, APP_HASH)?;
        let mut container = checked(root, CONTAINER, CONTAINER_HASH)?;
        let make_site = "public function make($abstract, array $parameters = [])\n    {";
        // Prepend in reverse order so existing instances are always checked first.
        if let Mode::Http {
            factories: true,
            injected,
            cors,
            ..
        } = self
        {
            insert(
                &mut app,
                make_site,
                &injected::template(root, namespace, injected, cors)?,
            )?;
            println!("Laravel constructorless middleware factories enabled");
        }
        insert(&mut app, make_site, include_str!("laravel/make.php.in"))?;
        let load = "$this->loadDeferredProviderIfNeeded($abstract = $this->getAlias($abstract));";
        let guard = r"if ($this::class !== self::class || !\is_string($abstract) || isset($this->aliases[$abstract]) || isset($this->deferredServices[$abstract])) ";
        app = app.replace(load, &format!("{guard}{load}"));
        insert(
            &mut container,
            "protected function resolve($abstract, $parameters = [], $raiseEvents = true)\n    {",
            include_str!("laravel/resolve.php.in"),
        )?;
        let build = container
            .find("$object = $this->isBuildable($concrete, $abstract)")
            .ok_or("missing Laravel build site")?;
        container.insert_str(build, "phpcBuild: ");
        insert(
            &mut container,
            "public function build($concrete)\n    {",
            include_str!("laravel/build.php.in"),
        )?;
        insert(
            &mut container,
            "$constructor = $reflector->getConstructor();",
            include_str!("laravel/learn.php.in"),
        )?;
        // Use the original constructor site so exceptions keep their location.
        let site = "$reflector->getAttributes(), $instance = new $concrete(...$instances)";
        let pos = container
            .find(site)
            .ok_or("missing Laravel constructor site")?;
        let call = container[..pos]
            .rfind("$this->fireAfterResolvingAttributeCallbacks(")
            .ok_or("missing Laravel callback site")?;
        container.replace_range(
            pos..pos + site.len(),
            "$reflector?->getAttributes() ?? [], $instance = new $concrete(...$instances)",
        );
        container.insert_str(call, "phpcConstruct: ");
        if let Mode::Http {
            session,
            cookies,
            history,
            transients,
            pipeline,
            routes,
            wire,
            guards,
            dispatch,
            gather,
            ..
        } = self
        {
            if transients {
                checked(
                    root,
                    "vendor/laravel/framework/src/Illuminate/Container/Util.php",
                    "61762b6832c5da1434e6ca6472688c4aa934fd0af130a2fc967ff0401f43ef5b",
                )?;
                insert(
                    &mut container,
                    "|| !isset($this->instances[$phpcKey])) {",
                    include_str!("laravel/last-dependency.php.in"),
                )?;
                insert(
                    &mut container,
                    ": $this->make($concrete);",
                    &include_str!("laravel/transients.php.in").replace("PHPC_NAMESPACE", namespace),
                )?;
                let finish = container.find("if (! $needsContextualBuild) {\n            $this->resolved[$abstract] = true;")
                    .ok_or("missing Laravel resolution epilogue")?;
                container.insert_str(finish, "phpcResolved: ");
                println!("Laravel transient resolution enabled");
            }
            if session || history {
                session::specialize_store(root, session, history)?;
            }
            if session {
                session::specialize(root)?;
            }
            if cookies {
                cookies::specialize(root, namespace)?;
            }
            if routes {
                routes::specialize(root)?;
            }
            if gather {
                routes::specialize_gather(root)?;
            }
            if wire {
                wire::specialize(root, namespace)?;
            }
            if guards {
                const MANAGER: &str =
                    "vendor/laravel/framework/src/Illuminate/Auth/AuthManager.php";
                let mut manager = checked(
                    root,
                    MANAGER,
                    "4266c447f2d783aa343325f410584d9487c2d2c752a72f0478f3f39423bcba74",
                )?;
                checked(
                    root,
                    "vendor/laravel/framework/src/Illuminate/Auth/SessionGuard.php",
                    "25722f9657f02082eb7d1daf32a53aa91734ac00c9eea2fd30a1005f75087687",
                )?;
                insert(
                    &mut manager,
                    "$guard->setDispatcher($this->app['events']);",
                    include_str!("laravel/guards.php.in"),
                )?;
                fs::write(root.path.join(MANAGER), manager)?;
                println!("Laravel weak session guard refresh enabled");
            }
            specialize_http(root, namespace, actions, pipeline)?;
            // Read the originals for routes and controller actions first.
            if dispatch {
                dispatch::specialize(root)?;
            }
        }
        fs::write(root.path.join(APP), app)?;
        fs::write(root.path.join(CONTAINER), container)?;
        println!("Laravel DI enabled for {}", root.revision.label());
        Ok(())
    }
}

pub const PIPELINE_DEPTH: usize = 16;

// Emit one lexical closure per possible depth. A short stack reaches the
// destination early. No recursive closure or shared cursor is needed.
fn lazy_pipeline(namespace: &str) -> String {
    let destination = "$this->prepareDestination($destination)";
    let mut next = destination.to_owned();
    let dispatch = include_str!("laravel/dispatch.php.in");
    for index in (1..PIPELINE_DEPTH).rev() {
        let slice = include_str!("laravel/slice.php.in")
            .replace("PHPC_DISPATCH", dispatch)
            .replace("PHPC_INDEX", &index.to_string())
            .replace("PHPC_NEXT", &next);
        next = format!("isset($pipes[{index}]) ? {slice} : {destination}");
    }
    include_str!("laravel/pipeline.php.in")
        .replace("PHPC_NAMESPACE", namespace)
        .replace("PHPC_DISPATCH", dispatch)
        .replace("PHPC_INDEX", "0")
        .replace("PHPC_NEXT", &next)
}

fn specialize_http(
    root: Sources<'_>,
    namespace: &str,
    actions: &Actions,
    lazy: bool,
) -> Result<()> {
    const ROUTER: &str = "vendor/laravel/framework/src/Illuminate/Routing/Router.php";
    const PIPELINE: &str = "vendor/laravel/framework/src/Illuminate/Pipeline/Pipeline.php";
    const KERNEL: &str = "vendor/laravel/framework/src/Illuminate/Foundation/Http/Kernel.php";
    let mut router = checked(
        root,
        ROUTER,
        "18904993636dab6c2c21bd19215620eaf0b9ba04ca0c40a05b5152100605767c",
    )?;
    let mut pipeline = checked(
        root,
        PIPELINE,
        "b381284f50d355d86c483e215189dd0a4d3cdc3127f948d0401cd2692f29da07",
    )?;
    let mut kernel = checked(
        root,
        KERNEL,
        "f4025e249236353a5e3ba35b43abcdc2d9a77330970356b40c9e76211680272c",
    )?;
    checked(
        root,
        "vendor/laravel/framework/src/Illuminate/Routing/MiddlewareNameResolver.php",
        "db03b95188e38b5b418ce81388669e6f59e820fd4ad893e71af12a959d761da9",
    )?;
    checked(
        root,
        "vendor/laravel/framework/src/Illuminate/Routing/SortedMiddleware.php",
        "3da3d3aa201ced3393121d52fc90893186bf1edd5e182ce57119c4063bfd9524",
    )?;
    checked(
        root,
        "vendor/laravel/framework/src/Illuminate/Routing/Pipeline.php",
        "75bc483519e29435dedb319f007c6a3c1027fce93be2ffa6766cdf22d056620a",
    )?;

    insert(
        &mut router,
        "public function resolveMiddleware(array $middleware, array $excluded = [])\n    {",
        &include_str!("laravel/router.php.in").replace("PHPC_NAMESPACE", namespace),
    )?;
    // The basic HTTP path only skips parsing. The optional lazy path below
    // also specializes dispatch for short lists of plain names.
    pipeline = pipeline.replace("[$name, $parameters] = $this->parsePipeString($pipe);",
        r"if ($this::class === \Illuminate\Routing\Pipeline::class && \is_string($pipe) && !\str_contains($pipe, ':')) { $name = $pipe; $parameters = []; } else { [$name, $parameters] = $this->parsePipeString($pipe); }")
        .replace("= array_merge([$passable, $stack], $parameters);",
        "= $parameters === [] ? [$passable, $stack] : array_merge([$passable, $stack], $parameters);");
    if lazy {
        insert(
            &mut pipeline,
            "public function then(Closure $destination)\n    {",
            &lazy_pipeline(namespace),
        )?;
        println!("Laravel lazy middleware pipeline enabled");
    }
    kernel = kernel.replace("[$name] = $this->parseMiddleware($middleware);",
        r"if ($this::class === self::class && !\str_contains($middleware, ':')) { $name = $middleware; } else { [$name] = $this->parseMiddleware($middleware); }");
    if let Some(plan) = actions.template() {
        const DISPATCHER: &str =
            "vendor/laravel/framework/src/Illuminate/Routing/ControllerDispatcher.php";
        let mut dispatcher = checked(
            root,
            DISPATCHER,
            "9ebc0849a1bce4fee0dcbaeb2fc6157ade907a9ec8a04ad1322f32becbf7faf2",
        )?;
        checked(
            root,
            "vendor/laravel/framework/src/Illuminate/Routing/ResolvesRouteDependencies.php",
            "28c0aaebb8256b96c4c91fde380781f451c2dadc50076623ad1035acbab81717",
        )?;
        dispatcher = dispatcher.replace("$route->parametersWithoutNulls()", "$phpcParams");
        insert(
            &mut dispatcher,
            "protected function resolveParameters(Route $route, $controller, $method)\n    {",
            &plan,
        )?;
        fs::write(root.path.join(DISPATCHER), dispatcher)?;
        println!("Laravel controller argument plans enabled");
    }
    fs::write(root.path.join(ROUTER), router)?;
    fs::write(root.path.join(PIPELINE), pipeline)?;
    fs::write(root.path.join(KERNEL), kernel)?;
    println!("Laravel HTTP enabled for {}", root.revision.label());
    Ok(())
}

#[cfg(test)]
mod tests {
    use crate::{backend, ir::Program};
    use std::process::Command;

    #[test]
    fn revisions_require_matching_source_sets() {
        use super::{
            Revision::{self, *},
            pins,
        };
        for version in [Release, Base, Eight, Ten] {
            let detected =
                Revision::identify(|file| Ok(pins::expected(version, file).unwrap().to_owned()));
            assert_eq!(detected.unwrap(), version);
        }
        let mixed = Revision::identify(|file| {
            let version = if file == "Collections/Arr.php" {
                Release
            } else {
                Ten
            };
            Ok(pins::expected(version, file).unwrap().to_owned())
        });
        assert!(mixed.is_err());
        assert!(Revision::identify(|_| Ok("unknown".to_owned())).is_err());
    }

    #[test]
    fn flash_aging_needs_no_store_imports() {
        let mut source = r#"
namespace Illuminate\Support { class Arr {} class Collection {} }
namespace Illuminate\Session {
    class Store {
        public $attributes = [];
        public function ageFlashData() {
            echo "original\n";
        }
    }
    $store = new Store;
    $store->ageFlashData();
    $store->ageFlashData();
    $store->attributes['_flash']['new'][] = 'key';
    $store->ageFlashData();
}
"#
        .to_owned();
        super::insert(
            &mut source,
            "public function ageFlashData() {",
            include_str!("laravel/flash.php.in"),
        )
        .unwrap();
        let out = Command::new("php")
            .args(["-n", "-r", &source])
            .env("PHPC_SESSION_TRACE", "1")
            .output()
            .unwrap();
        assert!(out.status.success());
        assert_eq!(out.stdout, b"original\n");
        assert_eq!(out.stderr, b"phpc_session flash\nphpc_session flash\n");
    }

    #[test]
    fn only_discarded_session_guard_registrations_are_removed() {
        let mut source = r#"
namespace Illuminate\Container {
    class Container {
        protected $reboundCallbacks = [];
        public $request = 0, $alias = false, $fallback = 0;
        function isAlias($key) { return $this->alias; }
        function rebinding($key, $cb) {
            $this->reboundCallbacks[$key][] = $cb;
            return $this->request;
        }
        function refresh($key, $guard, $method) {
            ++$this->fallback;
            return $this->rebinding($key, function ($app, $request) use ($guard, $method) {
                $guard->$method($request);
            });
        }
        function advance() {
            ++$this->request;
            foreach ($this->reboundCallbacks['request'] as $cb) $cb($this, $this->request);
            return count($this->reboundCallbacks['request']);
        }
    }
}
namespace Illuminate\Foundation {
    class Application extends \Illuminate\Container\Container {}
}
namespace Illuminate\Auth {
    class SessionGuard {
        public $request;
        function setRequest($request) { $this->request = $request; }
    }
    class AuthManager {
        function __construct(public $app) {}
        function createSessionDriver() {
            $guard = new SessionGuard;
            /* register */
            $guard->setRequest($this->app->refresh('request', $guard, 'setRequest'));
            return $guard;
        }
    }
    function check($ok) { if (!$ok) throw new \Exception('unexpected guard lifetime'); }
    $app = new \Illuminate\Foundation\Application;
    $auth = new AuthManager($app);
    $app->rebinding('request', static function ($app, $request) use (&$events) {
        $events[] = $request;
        if ($request === 1) {
            $app->rebinding('request', static function ($app, $request) use (&$events) {
                $events[] = -$request;
            });
        }
    });
    $kept = $auth->createSessionDriver();
    check($kept->request === 0);
    $weak = \WeakReference::create($kept);
    for ($i=1; $i<=128; ++$i) {
        $discarded = \WeakReference::create($auth->createSessionDriver());
        check($discarded->get() === null && $app->advance() === 3);
        check($kept->request === $i);
    }
    check(count($events) === 255 && $events[254] === -128 && $app->fallback === 0);
    unset($kept);
    check($weak->get() === null && $app->advance() === 2);
    $app->alias = true;
    $auth->createSessionDriver();
    $app->alias = false;
    (new class($app) extends AuthManager {})->createSessionDriver();
    check($app->fallback === 2 && $app->advance() === 4);
    $other = new class extends \Illuminate\Foundation\Application {};
    (new AuthManager($other))->createSessionDriver();
    check($other->fallback === 1 && $other->advance() === 1);
    echo 'ok';
}
"#
        .to_owned();
        let lines = source.lines().count();
        super::insert(
            &mut source,
            "/* register */",
            include_str!("laravel/guards.php.in"),
        )
        .unwrap();
        assert_eq!(lines, source.lines().count());
        let output = Command::new("php")
            .args(["-n", "-r", &source])
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        assert_eq!(output.stdout, b"ok");
        assert!(output.stderr.is_empty());
    }

    #[test]
    fn plain_factory_requires_a_loaded_unobserved_middleware_class() {
        let out = tempfile::tempdir().unwrap();
        let program = Program {
            source: String::new(),
            has_payload: false,
            helper_namespace: "Fixture".to_owned(),
            native: vec![],
        };
        backend::build_module(
            &program,
            out.path(),
            backend::Target::Reusable,
            super::Mode::parse("--laravel-http=factories").unwrap(),
        )
        .unwrap();
        let output = Command::new("php")
            .current_dir(out.path())
            .args([
                "-n",
                "-d",
                "extension=./native.so",
                "-r",
                r#"
                namespace Illuminate\Contracts\Container { interface SelfBuilding {} }
                namespace Fruitcake\Cors {
                    class CorsService { function __construct(array $options = []) {} }
                    class Other { function __construct() {} }
                }
                namespace {
                    use function Fixture\phpc_plain_factory as plain;
                    $cors = Fruitcake\Cors\CorsService::class;
                    if (!plain($cors, [], [], __FILE__) || plain($cors, [], []) ||
                        plain($cors, [], [], 'different.php') || plain($cors, [$cors=>[]], [], __FILE__) ||
                        plain($cors, [], [$cors=>[]], __FILE__) ||
                        plain(Fruitcake\Cors\Other::class, [], [], __FILE__)) exit(7);
                    interface Tagged {}
                    class Layer { function handle() {} }
                    class Child extends Layer implements Tagged {}
                    class Factory extends Layer implements Illuminate\Contracts\Container\SelfBuilding {}
                    class Constructed extends Layer { function __construct() {} }
                    class Inherited extends Constructed {}
                    if (plain('Constructed', [], [], 'different.php') ||
                        plain('Layer', [], [], __FILE__) || !plain('Constructed', [], [], __FILE__)) exit(6);
                    class Finalized extends Layer { function __destruct() {} }
                    #[Example] class Annotated extends Layer {}
                    abstract class AbstractLayer extends Layer {}
                    class NoHandle {}
                    class_alias(Child::class, 'Alias');
                    spl_autoload_register(function () { throw new Exception("autoload"); });
                    new Child;
                    $map = ['Unknown'=>[], 'Late'=>[]];
                    if (!plain('Child', $map, []) || !plain('Layer', [], [])) exit(1);
                    foreach (['Factory', 'Constructed', 'Inherited', 'Finalized', 'Annotated',
                              'AbstractLayer', 'NoHandle', 'Tagged', 'Alias', 'child',
                              'Missing', 'stdClass', '', [], null] as $name) {
                        if (plain($name, [], [])) exit(2);
                    }
                    class_alias(Tagged::class, 'Late');
                    foreach (['Child', 'LAYER', 'Tagged', 'Late', 'Alias', '', 3] as $type) {
                        if (plain('Child', [$type=>[]], []) || plain('Child', [], [$type=>[]])) exit(3);
                    }
                    $many = [];
                    for ($i=0; $i<65; ++$i) $many["Other$i"] = [];
                    if (plain('Child', $many, []) || plain('Child', null, [])) exit(4);
                }
            "#,
            ])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty() && output.stdout.is_empty(),
            "{output:?}"
        );
    }

    #[test]
    fn transient_callback_guard_checks_live_types_without_autoloading() {
        let out = tempfile::tempdir().unwrap();
        let program = Program {
            source: String::new(),
            has_payload: false,
            helper_namespace: "Fixture".to_owned(),
            native: vec![],
        };
        backend::build_module(
            &program,
            out.path(),
            backend::Target::Reusable,
            super::Mode::parse("--laravel-http=transients").unwrap(),
        )
        .unwrap();
        let output = Command::new("php")
            .current_dir(out.path())
            .args([
                "-n",
                "-d",
                "extension=./native.so",
                "-r",
                r#"
                use function Fixture\phpc_unobserved as clear;
                interface Tagged {}
                class Base {}
                class Child extends Base implements Tagged {}
                spl_autoload_register(function () { throw new Exception("autoload"); });
                $obj = new Child;
                $callbacks = ['Unknown'=>[], 'Late'=>[], 'stdClass'=>[]];
                if (!clear('Child', $obj, $callbacks, [])) exit(1);
                class_alias(Base::class, 'Late');
                if (clear('Child', $obj, $callbacks, [])) exit(2);
                foreach (['Child', 'child', 'bAse', 'Tagged', '\\Tagged', 'LATE', '', 3] as $type) {
                    if (clear('Child', $obj, [$type=>[]], []) ||
                        clear('Child', $obj, [], [$type=>[]])) exit(3);
                }
                if (clear('Base', $obj, [], []) || clear('Child', null, [], []) ||
                    clear('Child', $obj, null, []) || clear([], $obj, [], [])) exit(4);
                $many = [];
                for ($i=0; $i<65; ++$i) $many["Other$i"] = [];
                if (clear('Child', $obj, $many, [])) exit(5);
            "#,
            ])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty() && output.stdout.is_empty(),
            "{output:?}"
        );
    }

    #[test]
    fn lazy_pipeline_guards_depth_and_preserves_a_repeated_next() {
        let out = tempfile::tempdir().unwrap();
        let program = Program {
            source: String::new(),
            has_payload: false,
            helper_namespace: "Fixture".to_owned(),
            native: vec![],
        };
        backend::build_module(
            &program,
            out.path(),
            backend::Target::Reusable,
            super::Mode::parse("--laravel-http=pipeline").unwrap(),
        )
        .unwrap();
        // Exercise the generated PHP even when the real framework is absent.
        let mut source = r#"<?php
namespace Illuminate\Routing;
use function Fixture\phpc_pipeline as eligible;
class Pipeline {
    public $withinTransaction = false, $method = 'handle', $finally, $passable, $pipes;
    public $container;
    function __construct() { $this->container = $this; }
    function make($name) { return new $name(); }
    function prepareDestination($end) { return $end; }
    function then($destination) { return 'fallback'; }
}
class Pipe {
    static $calls = 0, $first = [];
    function handle($value, $next) {
        ++self::$calls;
        if ($value === 1) self::$first[] = $next;
        if ($value === 2 && array_shift(self::$first) !== $next) exit(4);
        return $next($value);
    }
}
class Stop {
    static $next;
    function handle($value, $next) { self::$next = $next; return 'stop'; }
}
$pipe = Pipe::class;
foreach ([[], [1=>$pipe], [$pipe.':x'], [&$pipe], [new Pipe], ["x\0y"], [''], [null],
          array_fill(0, 17, $pipe)] as $bad) {
    if (eligible($bad)) exit(1);
}
$p = new Pipeline();
$p->pipes = array_fill(0,16,$pipe);
$p->pipes[0] = Stop::class;
if ($p->then(fn($x)=>$x+5) !== 'stop' || Pipe::$calls !== 0) exit(2);
$next = Stop::$next;
$p->pipes = [$pipe];
$p->passable = 9;
if ($p->then(fn($x)=>$x) !== 9 || $next(1) !== 6 || $next(2) !== 7 || Pipe::$calls !== 31) exit(3);
$p->withinTransaction = null;
if ($p->then(fn()=>0) !== 'fallback') exit(5);
"#
        .to_owned();
        super::insert(
            &mut source,
            "function then($destination) {",
            &super::lazy_pipeline("Fixture"),
        )
        .unwrap();
        std::fs::write(out.path().join("pipeline.php"), source).unwrap();
        let output = Command::new("php")
            .current_dir(out.path())
            .env("PHPC_PIPELINE_TRACE", "1")
            .args(["-n", "-d", "extension=./native.so", "pipeline.php"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stdout.is_empty(),
            "{output:?}"
        );
        let mut expected = "phpc_pipeline start 16\nphpc_pipeline next 0\nphpc_pipeline start 1\nphpc_pipeline next 0\n".to_owned();
        for index in 1..16 {
            expected.push_str(&format!("phpc_pipeline next {index}\n"));
        }
        assert_eq!(output.stderr, expected.as_bytes());
    }

    // Exercise the generated extension even on hosts without Composer.
    #[test]
    fn gather_reorders_ranked_items_around_unranked_items() {
        let out = tempfile::tempdir().unwrap();
        let program = Program {
            source: String::new(),
            has_payload: false,
            helper_namespace: "Fixture".to_owned(),
            native: vec![],
        };
        backend::build_module(
            &program,
            out.path(),
            backend::Target::Reusable,
            super::Mode::parse("--laravel-http=gather").unwrap(),
        )
        .unwrap();
        let output = Command::new("php")
            .current_dir(out.path())
            .env_remove("PHPC_HTTP_TRACE")
            .args([
                "-n",
                "-d",
                "extension=./native.so",
                "-r",
                r#"
                use function Fixture\phpc_middleware as resolve;
                interface Later {}
                interface Earlier {}
                class Base {}
                class Alpha extends Base implements Later, Earlier {}
                class Beta extends Base {}
                class Gamma {}
                class Gap {}
                class Tail {}
                spl_autoload_register(function () { throw new Exception("autoload"); });
                $group = ['web'=>['alias','Gap','Gamma','Tail','Beta']];
                $aliases = ['alias'=>'Alpha'];
                $rank = ['Earlier','Base','Gamma','Later'];
                if (resolve(['web'], $aliases, $group, $rank) !==
                    ['Beta','Gamma','Alpha','Gap','Tail']) exit(1);
                $rank[] = 'Beta';
                if (resolve(['web'], $aliases, $group, $rank) !==
                    ['Gamma','Alpha','Gap','Tail','Beta']) exit(2);
                if (resolve(['Missing'], [], [], []) !== null) exit(3);
                class_alias(Beta::class, 'Missing');
                if (resolve(['Gamma','Missing'], [], [], ['Base','Gamma']) !== ['Missing','Gamma']) exit(4);
                $names = [];
                for ($i=0; $i<64; $i++) $names[] = "Item$i";
                if (resolve(array_reverse($names), [], [], $names) !== $names) exit(5);
                if (resolve(['Alpha','Alpha'], [], [], $rank) !== null) exit(6);
                if (resolve(['Alpha:1'], [], [], $rank) !== null) exit(7);
            "#,
            ])
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        assert!(output.stdout.is_empty(), "{output:?}");
        assert!(output.stderr.is_empty(), "{output:?}");
    }

    #[test]
    fn native_middleware_accepts_only_proven_order_without_autoloading() {
        let out = tempfile::tempdir().unwrap();
        let program = Program {
            source: String::new(),
            has_payload: false,
            helper_namespace: "Fixture".to_owned(),
            native: vec![],
        };
        backend::build_module(
            &program,
            out.path(),
            backend::Target::Reusable,
            super::Mode::parse("--laravel-http").unwrap(),
        )
        .unwrap();
        let output = Command::new("php")
            .current_dir(out.path())
            .env("PHPC_HTTP_TRACE", "1")
            .args([
                "-n",
                "-d",
                "extension=./native.so",
                "-r",
                r#"
                use function Fixture\phpc_middleware as resolve;
                interface Tagged {}
                class First {}
                class Last extends First implements Tagged {}
                spl_autoload_register(function () { throw new Exception("autoload"); });
                $map = ['one'=>'First'];
                $groups = ['web'=>['one','Last']];
                $order = ['First','Last'];
                if (resolve(['web'], $map, $groups, $order) !== $order) exit(1);
                $groups['web'] = ['Last'];
                if (resolve(['web'], $map, $groups, []) !== ['Last']) exit(2);
                $ref = 'First';
                foreach ([
                    [['Last','First'],[],[],$order],
                    [['Last'],[],[],['First']],
                    [['Last'],[],[],['Tagged']],
                    [['Unknown'],[],[],[]],
                    [['First','First'],[],[],[]],
                    [['First:0'],[],[],[]],
                    [['web'],[],['web'=>['web']],[]],
                    [['one'],['one'=>fn()=>null],[],[]],
                    [[&$ref],[],[],[]],
                    [['First'],[],[],[&$ref]],
                    [['First'],[],[],[4=>'First']],
                    [['First'],[],[],array_fill(0,65,'First')],
                    [array_fill(0,65,'Last'),[],[],[]],
                    [['First'],null,[],[]],
                ] as $i => $args) {
                    if (resolve(...$args) !== null) exit(10 + $i);
                }
            "#,
            ])
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        assert!(output.stdout.is_empty(), "{output:?}");
        assert_eq!(output.stderr, b"phpc_http native 2\nphpc_http native 1\n");
    }
}
