// Opt-in specialization of audited Laravel 13.46.0 framework paths.
// Only the staged copies change. Preserve source line numbers for exceptions.
mod actions;
mod cookies;
mod session;
use crate::{Result, digest};
pub use actions::Actions;
use std::fs;
use std::path::Path;

const APP: &str = "vendor/laravel/framework/src/Illuminate/Foundation/Application.php";
const CONTAINER: &str = "vendor/laravel/framework/src/Illuminate/Container/Container.php";
const APP_HASH: &str = "3f630d948d1b57220bfdc3e1f034ba331016d3e33f59762e4b2cd51d35f6d17f";
const CONTAINER_HASH: &str = "f9d84127dfb36836a5b54c6c1620f12cfb8a794e516e3c2b2f9c06999c9c359f";

fn checked(root: &Path, file: &str, hash: &str) -> Result<String> {
    let source = fs::read_to_string(root.join(file))
        .map_err(|e| format!("Laravel specialization requires {file}: {e}"))?;
    if digest(source.as_bytes()) != hash {
        let package = if file.starts_with("vendor/nesbot/carbon/") {
            "Carbon 3.15.2"
        } else {
            "Laravel 13.46.0"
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
    },
}

impl Mode {
    pub fn parse(flag: &str) -> Option<Self> {
        if flag == "--laravel-di" {
            return Some(Self::Di);
        }
        let (mut actions, mut session, mut cookies, mut history) = (false, false, false, false);
        let mut transients = false;
        if flag != "--laravel-http" {
            for name in flag.strip_prefix("--laravel-http=")?.split(',') {
                let enabled = match name {
                    "actions" => &mut actions,
                    "session" => &mut session,
                    "cookies" => &mut cookies,
                    "history" => &mut history,
                    "transients" => &mut transients,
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
        })
    }

    pub fn specialize(self, root: &Path, namespace: &str, actions: &Actions) -> Result<()> {
        if self == Mode::Off {
            return Ok(());
        }

        let mut app = checked(root, APP, APP_HASH)?;
        let mut container = checked(root, CONTAINER, CONTAINER_HASH)?;
        insert(
            &mut app,
            "public function make($abstract, array $parameters = [])\n    {",
            include_str!("laravel/make.php.in"),
        )?;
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
            specialize_http(root, namespace, actions)?;
        }
        fs::write(root.join(APP), app)?;
        fs::write(root.join(CONTAINER), container)?;
        println!("Laravel DI enabled for 13.46.0");
        Ok(())
    }
}

fn specialize_http(root: &Path, namespace: &str, actions: &Actions) -> Result<()> {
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
    // Only skip parsing. Keep make(), handle(), handleCarry(), and terminate()
    // at their original call sites, even for apparently stateless classes.
    pipeline = pipeline.replace("[$name, $parameters] = $this->parsePipeString($pipe);",
        r"if ($this::class === \Illuminate\Routing\Pipeline::class && \is_string($pipe) && !\str_contains($pipe, ':')) { $name = $pipe; $parameters = []; } else { [$name, $parameters] = $this->parsePipeString($pipe); }")
        .replace("= array_merge([$passable, $stack], $parameters);",
        "= $parameters === [] ? [$passable, $stack] : array_merge([$passable, $stack], $parameters);");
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
        fs::write(root.join(DISPATCHER), dispatcher)?;
        println!("Laravel controller argument plans enabled");
    }
    fs::write(root.join(ROUTER), router)?;
    fs::write(root.join(PIPELINE), pipeline)?;
    fs::write(root.join(KERNEL), kernel)?;
    println!("Laravel HTTP enabled for 13.46.0");
    Ok(())
}

#[cfg(test)]
mod tests {
    use crate::{backend, ir::Program};
    use std::process::Command;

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

    // Exercise the generated extension even on hosts without Composer.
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
