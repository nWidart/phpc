use super::Sources;
use super::{Result, checked};
use std::fs;

pub(super) fn specialize(root: Sources<'_>, namespace: &str) -> Result<()> {
    const FILE: &str = "vendor/laravel/framework/src/Illuminate/Encryption/Encrypter.php";
    let mut source = checked(
        root,
        FILE,
        "daa44c56805694db3e5463c1a91448c5c59d364d39951e8ce0b735a283ff8909",
    )?;
    // Only replace the JSON expressions. Keep the original calls to base64,
    // validPayload, tag validation, MAC checks for all keys and OpenSSL.
    let decode = "$payload = json_decode(base64_decode($payload), true);";
    let encode = "json_encode(['iv' => $iv, 'value' => $value, 'mac' => $mac, 'tag' => $tag], JSON_UNESCAPED_SLASHES)";
    if !source.contains(decode) || !source.contains(encode) {
        return Err("missing Laravel envelope codec site".into());
    }
    source = source.replace(decode, &format!(
        r"$phpcJson = base64_decode($payload); $payload = ($this::class === self::class ? \{namespace}\phpc_unpack($phpcJson) : null) ?? json_decode($phpcJson, true); unset($phpcJson);"
    )).replace(encode, &format!(
        r"($this::class === self::class && JSON_UNESCAPED_SLASHES === \JSON_UNESCAPED_SLASHES ? \{namespace}\phpc_pack($iv, $value, $mac, $tag) : null) ?? {encode}"
    ));
    fs::write(root.path.join(FILE), source)?;
    println!("Laravel encrypted envelope codec enabled");
    Ok(())
}

#[cfg(test)]
mod tests {
    use crate::{backend, ir::Program, laravel::Mode};
    use std::process::Command;

    #[test]
    fn options_are_independent_and_reject_duplicates() {
        assert!(matches!(
            Mode::parse("--laravel-http=history,cookies"),
            Some(Mode::Http {
                cookies: true,
                history: true,
                session: false,
                actions: false,
                transients: false,
                pipeline: false,
                routes: false,
                guards: false,
                factories: false,
                injected: false,
                gather: false,
                cors: false,
                dispatch: false,
                wire: false
            })
        ));
        assert!(matches!(
            Mode::parse("--laravel-http=cors"),
            Some(Mode::Http {
                factories: true,
                injected: true,
                cors: true,
                ..
            })
        ));
        for flags in [
            "",
            "history,",
            "cookies,cookies",
            "guards,guards",
            "factories,factories",
            "injected,injected",
            "gather,gather",
            "cors,cors",
            "dispatch,dispatch",
            "session,unknown",
            "actions,,history",
        ] {
            assert!(Mode::parse(&format!("--laravel-http={flags}")).is_none());
        }
    }

    #[test]
    fn envelope_json_matches_php_or_falls_back_without_changing_error_state() {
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
            Mode::parse("--laravel-http=cookies").unwrap(),
        )
        .unwrap();
        let php = |disabled: &str, body: &str| {
            let code = format!(
                r#"
                use function Fixture\phpc_pack as encode;
                use function Fixture\phpc_unpack as decode;
                $iv = str_repeat('i', 24);
                $value = '/abc+123=';
                $mac = str_repeat('a', 64);
                $tag = '';
                {body}
            "#
            );
            let output = Command::new("php")
                .current_dir(out.path())
                .env_remove("PHPC_ENVELOPE_TRACE")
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
                output.status.success() && output.stderr.is_empty() && output.stdout.is_empty(),
                "{output:?}"
            );
        };
        php(
            "",
            r#"
            $fixed = strlen(json_encode(['iv'=>$iv, 'value'=>'', 'mac'=>$mac, 'tag'=>'']));
            foreach (['', $value, str_repeat('z', 8192 - $fixed)] as $text) {
                $fields = ['iv'=>$iv, 'value'=>$text, 'mac'=>$mac, 'tag'=>''];
                $json = json_encode($fields, JSON_UNESCAPED_SLASHES);
                json_decode('[');
                if (encode(...array_values($fields)) !== $json || json_last_error()) exit(1);
                json_decode('[');
                if (decode($json) !== $fields || json_last_error()) exit(2);
            }
            $long = $text.'x';
            $packet = encode($iv,$value,$mac,'');
            json_decode('[');
            $error = json_last_error();
            foreach ([null, [], false, '', $packet.' ', substr($packet,1), substr($packet,0,-1),
                      str_replace($value,$long,$packet), str_replace('/', '\/', $packet),
                      str_replace('","mac"', '","mac":"x","mac"', $packet)] as $bad) {
                if (decode($bad) !== null || json_last_error() !== $error) exit(3);
            }
            foreach ([$long, null, [], 0, "\xff", "\n", "\0", '"', "\\"] as $bad) {
                if (encode($iv,$bad,$mac,'') !== null || json_last_error() !== $error) exit(4);
            }
            if (encode($iv,$value,'','tag') !== null || encode($iv,$value,$mac,'tag') !== null) exit(5);
            // Change every byte of a packet, including the structural boundaries.
            // Every accepted result must match stock PHP with associative decoding.
            for ($i=0; $i<strlen($packet); $i++) {
                for ($b=0; $b<256; $b++) {
                    $mutated = $packet;
                    $mutated[$i] = chr($b);
                    $result = decode($mutated);
                    if ($result !== null && $result !== json_decode($mutated, true)) exit(6);
                }
            }
            eval('namespace Illuminate\\Encryption; function json_encode() {} function json_decode() {}');
            if (encode($iv,$value,$mac,'') !== null || decode($packet) !== null) exit(7);
        "#,
        );
        php(
            "json_encode",
            "if (encode($iv,$value,$mac,'') !== null) exit(8);",
        );
        php(
            "json_decode",
            "if (decode(encode($iv,$value,$mac,'')) !== null) exit(9);",
        );
    }
}
