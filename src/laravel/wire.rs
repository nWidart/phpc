use super::Sources;
use super::{Result, checked, insert};
use std::fs;

pub(super) fn specialize(root: Sources<'_>, namespace: &str) -> Result<()> {
    const SERVER: &str = "vendor/symfony/http-foundation/ServerBag.php";
    const BAG: &str = "vendor/symfony/http-foundation/HeaderBag.php";
    let mut server = checked(
        root,
        SERVER,
        "fcd06a2d61f37feaba3bc7f5d3594a6c28b10cc5b349c38b7bf39ff9f5c3df73",
    )?;
    let mut bag = checked(
        root,
        BAG,
        "61b7b6419df78b9f48a0d78a39e1ab0c4361a0699c3ea4ef4fefb6f7d9876d13",
    )?;
    checked(
        root,
        "vendor/symfony/http-foundation/ResponseHeaderBag.php",
        "169a4092283614aa23350a7e9c368866d7980a628a53c20dabdb3a1a5b60cbda",
    )?;
    insert(
        &mut server,
        "public function getHeaders(): array\n    {",
        &format!(
            r"<?php if ($this::class === self::class && ($phpc = \{namespace}\phpc_server_headers($this->parameters)) !== null) return $phpc;"
        ),
    )?;
    insert(
        &mut bag,
        "public function __construct(array $headers = [])\n    {",
        &format!(
            r"<?php if ($this::class === self::class && $this->headers === [] && ($phpc = \{namespace}\phpc_header_map($headers)) !== null) {{ $this->headers = $phpc; return; }}"
        ),
    )?;
    // Keep all() and ksort() in the original method. They must run once,
    // including when a value requires PHP conversion during formatting.
    insert(
        &mut bag,
        "ksort($headers);",
        &format!(
            r"<?php if (($this::class === self::class || $this::class === ResponseHeaderBag::class) && ($phpc = \{namespace}\phpc_header_lines($headers)) !== null) return $phpc;"
        ),
    )?;
    fs::write(root.path.join(SERVER), server)?;
    fs::write(root.path.join(BAG), bag)?;
    println!("Symfony native HTTP headers enabled");
    Ok(())
}

#[cfg(test)]
mod tests {
    use crate::{backend, ir::Program, laravel::Mode};
    use std::process::Command;

    #[test]
    fn header_operations_match_php_and_decline_unproven_shapes() {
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
            Mode::parse("--laravel-http=wire").unwrap(),
        )
        .unwrap();
        let php = |disabled: &str, body: &str| {
            let code = format!(
                r#"
                use function Fixture\phpc_server_headers as extractHeaders;
                use function Fixture\phpc_header_map as normalize;
                use function Fixture\phpc_header_lines as lines;
                function same($actual, $expected) {{
                    if ($actual !== $expected) throw new Exception("mismatch at ".debug_backtrace()[0]["line"]);
                }}
                {body}
                "#
            );
            let result = Command::new("php")
                .current_dir(out.path())
                .env_remove("PHPC_WIRE_TRACE")
                .args([
                    "-n",
                    "-d",
                    "extension=./native.so",
                    "-d",
                    &format!("disable_functions={disabled}"),
                    "-r",
                    &code,
                ])
                .output()
                .unwrap();
            assert!(
                result.status.success() && result.stdout.is_empty() && result.stderr.is_empty(),
                "{result:?}"
            );
        };
        php(
            "",
            r#"
            $server = ['SERVER_PORT'=>80, 'HTTP_X_TEST'=>'a', 'HTTP_ACCEPT'=>'b'];
            same(extractHeaders($server), ['X_TEST'=>'a','ACCEPT'=>'b']);
            foreach (['HTTP_AUTHORIZATION', 'REDIRECT_HTTP_AUTHORIZATION', 'PHP_AUTH_USER',
                      'HTTP_PHP_AUTH_USER','HTTP_PHP_AUTH_DIGEST','CONTENT_LENGTH','HTTP_12', 5] as $key) {
                same(extractHeaders($server + [$key=>'']), null);
            }
            $s = 'before';
            same(extractHeaders(['HTTP_A'=>&$s]), null);
            same(normalize(['X_TEST'=>'a','x-test'=>'b']), ['x-test'=>['b']]);
            foreach ([['X'=>&$s],['CACHE_Control'=>'private'],['a'=>null],['n'=>['b']],['1'=>'c']] as $fields) {
                same(normalize($fields), null);
            }
            foreach (['a', 'b-b', 'x--a9', 'X_1-2', str_repeat('a',128)] as $key) {
                $values = ['0', '', "a\0b", '%s', "\xFF", "🍎"];
                $fields = [$key=>$values, 'set-cookie'=>['v=1','z=3']];
                $width = max(strlen($key),10) + 1;
                $expected = '';
                foreach ($fields as $name=>$items) foreach ($items as $item) {
                    $expected .= sprintf("%-{$width}s %s\r\n", ucwords($name, '-').':', $item);
                }
                same(lines($fields), $expected);
            }
            same(lines(['empty'=>[]]), '');
            same(lines(['x'=>[str_repeat('z',65536)]]), "X: ".str_repeat('z',65536)."\r\n");
            same(lines(['x'=>array_fill(0,128,'')]), str_repeat("X: \r\n",128));
            foreach ([['x'=>array_fill(0,129,'')],['x'=>[str_repeat('y',65536),'z']],
                      ['x'=>[&$s]], ['x'=>[null]], ['x'=>[new stdClass]],
                      [str_repeat('z',129)=>['v']], ['2'=>['v']]] as $bad) same(lines($bad), null);
            $many = [];
            for ($i=0; $i<65; ++$i) $many['HTTP_X'.$i] = 'hello';
            same(extractHeaders($many), null);
            same(normalize($many), null);
            same(lines(array_map(fn($v)=>[$v], $many)), null);
        "#,
        );
        php(
            "sprintf,strtr,substr",
            r#"
            same(extractHeaders(['HTTP_X'=>'ok']), null);
            same(normalize(['X'=>'ok']), null);
            same(lines(['x'=>['ok']]), null);
        "#,
        );
    }
}
