use super::Sources;
use super::{Result, checked, insert};
use std::fs;

fn expiry(delay: &str, label: &str, result: &str) -> String {
    include_str!("expiry.php.in")
        .replace("PHPC_DELAY", delay)
        .replace("PHPC_LABEL", label)
        .replace("PHPC_RESULT", result)
}

pub(super) fn specialize(root: Sources<'_>) -> Result<()> {
    const START: &str =
        "vendor/laravel/framework/src/Illuminate/Session/Middleware/StartSession.php";
    const TIME: &str = "vendor/laravel/framework/src/Illuminate/Support/InteractsWithTime.php";
    let mut start = checked(
        root,
        START,
        "26c4e277f23a458e7efbe6e5374c9eb248674af734296722d8f1d522e316ddaa",
    )?;
    let mut time = checked(
        root,
        TIME,
        "ee4ef3a2e714fa539b223287a3a62b618b1d3a9e44f2e1f92981f2c3e2773ad5",
    )?;
    for (file, hash) in [
        (
            "laravel/framework/src/Illuminate/Support/Carbon.php",
            "a44878edff37bd10149b73b4572b70d70f3565b9fe999908dfdf052cc10e7278",
        ),
        (
            "laravel/framework/src/Illuminate/Foundation/Http/Middleware/PreventRequestForgery.php",
            "3a953bd263f17638a4020a8f4f447d0b958723cce85cc378925dca07630c5a30",
        ),
        (
            "laravel/framework/src/Illuminate/Collections/Collection.php",
            "0ec2569624f63c1693bb50a46a50a48263a2b8b92740d09355fd4e45090a840b",
        ),
        (
            "nesbot/carbon/src/Carbon/Carbon.php",
            "04c14b487d33a16b4b10b54504e8261938747e0e3b1942f4b23ff4d4bb378d36",
        ),
        (
            "nesbot/carbon/src/Carbon/CarbonInterval.php",
            "f463d8b59097deceeccb0b085aea22ea3154dd399ef7bc848f9676bcc799dab1",
        ),
        (
            "nesbot/carbon/src/Carbon/Traits/Date.php",
            "c5ae0098ab49fc61237bfdb331f41d07d269aa76b8c83ae4cb42a5e8d7741581",
        ),
        (
            "nesbot/carbon/src/Carbon/Traits/Units.php",
            "f3ff0316f88205c057115f323383b6e0119bdd9435a9c4581848b6966138169e",
        ),
    ] {
        checked(root, &format!("vendor/{file}"), hash)?;
    }
    let old = "return $this->manager->getSessionConfig()['expire_on_close']\n            ? 0\n            : Date::instance(\n                Carbon::now()->addSeconds($this->getSessionLifetimeInSeconds())\n            );";
    let marker = "if ($this->manager->getSessionConfig()['expire_on_close']) return 0;";
    start = start.replace(old, &format!("{marker}\n\n\n\n"));
    insert(
        &mut start,
        marker,
        &expiry(
            "$this->getSessionLifetimeInSeconds()",
            "cookie",
            "Date::instance($phpcDate)",
        ),
    )?;
    // Only the forgery middleware receives the shortcut. Leave other users of
    // InteractsWithTime (including queues) on their original path.
    let marker = "protected function availableAt($delay = 0)\n    {\n        $delay = $this->parseDateInterval($delay);";
    let body = expiry("$delay", "xsrf", "$phpcDate->getTimestamp()");
    insert(
        &mut time,
        marker,
        &format!(
            r"<?php if ($this::class === \Illuminate\Foundation\Http\Middleware\PreventRequestForgery::class && \is_int($delay)) {{ {} }}",
            &body[5..]
        ),
    )?;
    fs::write(root.path.join(START), start)?;
    fs::write(root.path.join(TIME), time)?;
    println!("Laravel session shortcuts enabled");
    Ok(())
}

pub(super) fn specialize_store(root: Sources<'_>, session: bool, history: bool) -> Result<()> {
    const STORE: &str = "vendor/laravel/framework/src/Illuminate/Session/Store.php";
    let mut store = checked(
        root,
        STORE,
        "dd40f966a7a1bdcc12c7e37a37cfe4518d34a93fe7929cbd0f140b13457e1dce",
    )?;
    checked(
        root,
        "vendor/laravel/framework/src/Illuminate/Collections/Arr.php",
        "9da6dc4a87f77d70a3cb5f341ff712954ef7490fb8b28a45504ac37e80e819ed",
    )?;
    if session {
        insert(
            &mut store,
            "public function ageFlashData()\n    {",
            include_str!("flash.php.in"),
        )?;
    }
    if history {
        for (method, field) in [("Url", "url"), ("Route", "route")] {
            insert(
                &mut store,
                &format!("public function setPrevious{method}(${field})\n    {{"),
                &include_str!("history.php.in").replace("PHPC_FIELD", field),
            )?;
        }
        println!("Laravel session history writes enabled");
    }
    fs::write(root.path.join(STORE), store)?;
    Ok(())
}
