use super::Sources;
use super::{Result, checked};
use std::fmt::Write;

// Each audited constructor only stores its required services in ordinary,
// untyped properties. No observers, calls, defaults or parameter attributes.
const PLANS: &[(&str, &str, &[&str])] = &[
    (
        "Auth/Middleware/Authenticate",
        "59323b12dd07631adc5def2dedda34f7aa37e7d19c49ce4dab3bcd68c38031ee",
        &[r"Auth\Factory"],
    ),
    (
        "Foundation/Http/Middleware/PreventRequestsDuringMaintenance",
        "3061daf0290ef80ebe67cc04eb1747c9cf517464d03e05163956bec38754995a",
        &[r"Foundation\Application"],
    ),
    (
        "Foundation/Http/Middleware/PreventRequestForgery",
        "3a953bd263f17638a4020a8f4f447d0b958723cce85cc378925dca07630c5a30",
        &[r"Foundation\Application", r"Encryption\Encrypter"],
    ),
    (
        "Cookie/Middleware/EncryptCookies",
        "2b87acd85dff799df6cef3b4a5a9f50fcf077d63e3606d3a411995b0ef9b294d",
        &[r"Encryption\Encrypter"],
    ),
    (
        "Cookie/Middleware/AddQueuedCookiesToResponse",
        "1c3ba338d2dedc1ffd809e81882c905726c0b4eadf2c9af203b116c47361594d",
        &[r"Cookie\QueueingFactory"],
    ),
    (
        "Routing/Middleware/SubstituteBindings",
        "4b27155340536c4d03f369e3b846924463fa2976ffbdbca84cab71c8671cf3d9",
        &[r"Routing\Registrar"],
    ),
    (
        "View/Middleware/ShareErrorsFromSession",
        "96defd8bffd05ebdf7502aa167450a3ed6e6e3d0c9857c16830f26c8fd4aaea0",
        &[r"View\Factory"],
    ),
];

pub(super) fn template(
    root: Sources<'_>,
    namespace: &str,
    injected: bool,
    cors: bool,
) -> Result<String> {
    let source = include_str!("factories.php.in").replace("PHPC_NAMESPACE", namespace);
    if !injected {
        return Ok(source
            .replace("PHPC_PLANS", "")
            .replace("PHPC_FILE", "")
            .replace("PHPC_INJECT", ""));
    }
    // A literal __DIR__ would force Application out of the VM module set.
    // Reflect the loaded application once to share its logical or physical root.
    let mut plans = String::from(
        r"static $phpcPlans; if ($phpcPlans === null) {
        $phpcRoot = \dirname((new \ReflectionClass(self::class))->getFileName(), 2);
        $phpcPlans = [",
    );
    for &(path, hash, types) in PLANS {
        checked(
            root,
            &format!("vendor/laravel/framework/src/Illuminate/{path}.php"),
            hash,
        )?;
        let class = path.replace('/', "\\");
        write!(
            plans,
            r"\Illuminate\{class}::class => [$phpcRoot.'/{path}.php'"
        )?;
        for ty in types {
            write!(plans, r", \Illuminate\Contracts\{ty}::class")?;
        }
        plans.push_str("],");
    }
    let service = if cors {
        checked(
            root,
            "vendor/laravel/framework/src/Illuminate/Http/Middleware/HandleCors.php",
            "1aa053b7750a5d54e33256ee3a29d2053f255f75689a7520ed1409885bcd18cb",
        )?;
        checked(
            root,
            "vendor/fruitcake/php-cors/src/CorsService.php",
            "6b55820c5b6835dab71bd5238dae0b7fde0686635594d4dcc47794f6b6af78fd",
        )?;
        plans.push_str(r"\Illuminate\Http\Middleware\HandleCors::class => [
            $phpcRoot.'/Http/Middleware/HandleCors.php', \Illuminate\Contracts\Container\Container::class,
            \Fruitcake\Cors\CorsService::class, \dirname($phpcRoot, 4).'/fruitcake/php-cors/src/CorsService.php'],");
        println!("Laravel fresh CORS service construction enabled");
        include_str!("cors.php.in")[5..].replace("PHPC_NAMESPACE", namespace)
    } else {
        String::new()
    };
    plans.push_str("]; }");
    println!("Laravel injected middleware factories enabled");
    Ok(source
        .replace("PHPC_PLANS", &plans)
        .replace("PHPC_FILE", ", $phpcPlans[$abstract][0] ?? null")
        .replace(
            "PHPC_INJECT",
            &include_str!("injected.php.in")[5..].replace("PHPC_CORS", &service),
        )
        + " phpcRegular: ")
}
