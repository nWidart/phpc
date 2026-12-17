// Build plans from validated tokens, never by loading application code.
// Limit this first lowering to two imported classes on a final invokable.
use crate::parser::Token;
use std::collections::BTreeMap;

#[derive(Default)]
pub struct Actions(BTreeMap<String, [String; 2]>);

fn qualified(name: &str) -> bool {
    name.split('\\').all(|segment| {
        let mut bytes = segment.bytes();
        matches!(bytes.next(), Some(b'a'..=b'z' | b'A'..=b'Z' | b'_'))
            && bytes.all(|b| b.is_ascii_alphanumeric() || b == b'_')
    })
}

impl Actions {
    pub fn collect(&mut self, namespace: &str, mut tokens: &[Token]) {
        if !qualified(namespace) {
            return;
        }
        let mut imports = BTreeMap::new();
        while let [keyword, ty, end, rest @ ..] = tokens {
            if keyword.text != "use" {
                break;
            }
            if end.text != ";" || !qualified(&ty.text) {
                return;
            }
            let Some((_, name)) = ty.text.rsplit_once('\\') else {
                return;
            };
            imports.insert(name, ty.text.as_str());
            tokens = rest;
        }
        let [
            modifier,
            class,
            name,
            brace,
            visibility,
            function,
            method,
            open,
            first,
            a,
            comma,
            second,
            b,
            close,
            ..,
        ] = tokens
        else {
            return;
        };
        if modifier.text != "final"
            || class.text != "class"
            || !qualified(&name.text)
            || brace.text != "{"
            || visibility.text != "public"
            || function.text != "function"
            || method.text != "__invoke"
            || open.text != "("
            || !a.text.starts_with('$')
            || comma.text != ","
            || !b.text.starts_with('$')
            || close.text != ")"
        {
            return;
        }
        let (Some(left), Some(right)) = (
            imports.get(first.text.as_str()),
            imports.get(second.text.as_str()),
        ) else {
            return;
        };
        if !left.eq_ignore_ascii_case(right) {
            self.0.insert(
                format!("{namespace}\\{}", name.text),
                [left.to_string(), right.to_string()],
            );
        }
    }

    pub fn template(&self) -> Option<String> {
        if self.0.is_empty() {
            return None;
        }
        let mut table = String::new();
        for (controller, [first, second]) in &self.0 {
            table.push_str(&format!(
                r"\{controller}::class => [\{first}::class, \{second}::class],"
            ));
        }
        Some(include_str!("actions.php.in").replace("/* plans */", &table))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::frontend;

    fn generated(source: &str) -> Option<String> {
        let mut actions = Actions::default();
        frontend::compile_with(source.to_owned(), |ns, body| actions.collect(ns, body)).unwrap();
        actions.template()
    }

    #[test]
    fn only_emit_plans_for_two_plain_distinct_imports() {
        let source = r"<?php declare(strict_types=1); namespace Demo\Http;
            use Vendor\Input; use Domain\Service;
            final class Show { public function __invoke(Input $a, Service $b) {} }";
        assert!(
            generated(source).unwrap().contains(
                r"\Demo\Http\Show::class => [\Vendor\Input::class, \Domain\Service::class]"
            )
        );
        for (from, to) in [
            ("strict_types=1", "strict_types=0"),
            ("final class", "class"),
            ("public function", "public static function"),
            ("__invoke", "other"),
            ("Input $a", "#[FromRoute] Input $a"),
            ("Input $a", "Input &$a"),
            ("Input $a", "Input|Service $a"),
            ("Input $a", "Input&Service $a"),
            ("Service $b", "?Service $b"),
            ("Service $b", "Service ...$b"),
            ("Service $b", "Service $b = new Service"),
            ("Service $b", "Input $b"),
            ("Service $b", "Unknown $b"),
            ("Service $b", "string $b"),
            ("Service $b", "Service $b, int $c"),
        ] {
            assert!(generated(&source.replace(from, to)).is_none(), "{to}");
        }
    }
}
