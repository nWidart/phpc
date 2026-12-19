// Admit one complete function shape so that even code outside the replay
// span cannot alias the live variables, observe scratch space or jump in.
use super::{Kind, Parser};
use crate::ir::{Body, Effects, IntegerBody, Kernel, Op, RegionResult, Step, Value};

impl<'a> Parser<'a, '_> {
    fn reduction_parameter(&mut self) -> Option<&'a str> {
        if matches!(self.peek()?, "int" | "mixed") {
            self.take()?;
        }
        let name = self.variable()?;
        self.define(name)?;
        Some(name)
    }

    fn literal_echo(&mut self) -> Option<()> {
        self.expect("echo")?;
        (self.take()?.kind == Kind::Quoted).then_some(())?;
        self.expect(";")
    }

    pub(super) fn reduction(&mut self) -> Option<Kernel> {
        let line = self.tokens.first()?.line;
        self.expect("function")?;
        let name = self.take()?;
        (name.kind == Kind::Name).then_some(())?;
        self.expect("(")?;
        let limit = self.reduction_parameter()?;
        self.expect(",")?;
        let seed = self.reduction_parameter()?;
        self.expect(")")?;
        if self.peek()? == ":" {
            self.sequence(&[":", "array"])?;
        }
        self.expect("{")?;
        self.literal_echo()?;
        let sum = self.variable()?;
        self.define(sum)?;
        self.sequence(&["=", seed, ";"])?;

        let start = self.tokens.first()?.pos;
        self.sequence(&["for", "("])?;
        let index = self.variable()?;
        self.define(index)?;
        self.sequence(&["=", "0", ";", index, "<", limit, ";", "++", index, ")", "{"])?;
        self.sequence(&[sum, "+=", index, ";"])?;
        let end = self.tokens.first()?.pos + 1;
        self.expect("}")?;

        self.literal_echo()?;
        self.sequence(&["return", "[", sum, ",", index, "]", ";", "}"])?;

        // The helper sees the two live inputs after Zend initializes sum.
        // Slot 1 is a private copy. Only a successful return can publish it.
        let body = IntegerBody {
            reduction_index: Some(index.to_owned()),
            closure: None,
            public_static: false,
            effects: Effects {
                iterates: true,
                ..Default::default()
            },
            strings: Default::default(),
            mixed: Default::default(),
            nullable: Default::default(),
            array_param: None,
            tables: Default::default(),
            slots: 4,
            steps: vec![Step::Loop {
                index: 2,
                start: 0,
                limit: 0,
                inclusive: false,
                body: vec![
                    Step::Binary {
                        dest: 3,
                        op: Op::Add,
                        args: [Value::Slot(1), Value::Slot(2)],
                    },
                    Step::Set {
                        dest: 1,
                        value: Value::Slot(3),
                    },
                ],
            }],
            result: RegionResult::Integer(Value::Slot(1)),
        };
        let params = vec![limit.to_owned(), sum.to_owned()];
        body.verify_replay(params.len())?;
        Some(Kernel {
            name: name.text.clone(),
            line,
            params,
            on_overflow: start..end,
            body: Body::Integer(Box::new(body)),
        })
    }
}

#[test]
fn pending_interrupt_discards_partial_sum_and_leaves_delivery_to_zend() {
    use crate::backend::{self, Target};
    use std::{fs, process::Command};

    let source = r#"<?php declare(strict_types=1);
function fold($n, $seed) {
    echo 'before';
    $sum = $seed;
    for ($i = 0; $i < $n; ++$i) { $sum += $i; }
    echo 'after';
    return [$sum, $i];
}
var_dump(fold(2048, 7), fold(5, 9));
"#;
    let mut kernel = None;
    let mut program = crate::frontend::compile_with(source.to_owned(), |_, tokens| {
        kernel = Parser::new(
            tokens,
            &Default::default(),
            &[],
            super::Scope::Independent,
            Default::default(),
        )
        .reduction();
    })
    .unwrap();
    program.native = vec![kernel.unwrap()];
    let dir = tempfile::tempdir().unwrap();
    let out = dir.path();
    backend::emit(program, out, Target::Reusable).unwrap();

    // Inject a real VM flag in this test's extension only. One interrupt
    // reaches a periodic poll and the other reaches the final guard.
    let path = out.join("native.c");
    let c = fs::read_to_string(&path).unwrap()
        .replace("if ((v2 & 1023)", r#"if (v2 == 1024 || (v0 == 5 && v2 == 4)) zend_atomic_bool_store_ex(&EG(vm_interrupt), true);
        if ((v2 & 1023)"#)
        .replace("fallback:\n", r#"fallback:
    if (zend_atomic_bool_load_ex(&EG(vm_interrupt))) fprintf(stderr, "pending %ld\n", (long)v2);
"#);
    fs::write(path, c).unwrap();
    backend::compile_extension(out, Target::Reusable).unwrap();
    fs::write(out.join("stock.php"), source).unwrap();
    let stock = Command::new("php")
        .current_dir(out)
        .args(["-n", "stock.php"])
        .output()
        .unwrap();
    let run = Command::new("php")
        .current_dir(out)
        .env("PHPC_TRACE", "1")
        .args(["-n", "-d"])
        .arg(format!("extension={}", out.join("native.so").display()))
        .arg("main.php")
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    assert_eq!(stock.status, run.status, "{run:?}");
    assert_eq!(stock.stdout, run.stdout);
    assert_eq!(
        run.stderr,
        b"pending 1024\nphpc_native_0 fallback\npending 5\nphpc_native_0 fallback\n"
    );
}
