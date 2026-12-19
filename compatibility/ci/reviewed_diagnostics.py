"""Exact PHP 8.4.29 diagnostics for the 15 selections added at the 20% checkpoint.

Each case still fails strict comparison. The CI gate checks the diagnostic
kind, source line and message against both staged previews.
"""

COMPILE_ERRORS = {
    "Zend/tests/alternative_offset_syntax_compile_error_in_const_expr.phpt": (
        "Parse", 2, 'syntax error, unexpected token "{", expecting "," or ";"'),
    "Zend/tests/alternative_offset_syntax_compile_error_outside_const_expr.phpt": (
        "Parse", 3, 'syntax error, unexpected token "{", expecting ")"'),
    "Zend/tests/alternative_offset_syntax_in_encaps_string.phpt": (
        "Parse", 1, 'syntax error, unexpected token "{", expecting "->" or "?->" or "["'),
    "Zend/tests/argument_restriction_001.phpt": (
        "Fatal", 8, 'Declaration of & Sub::test() must be compatible with & Base::test($foo, array '
        "$bar, $option = null, $extra = 'llllllllll...')"),
    "Zend/tests/argument_restriction_002.phpt": (
        "Fatal", 8, 'Declaration of Sub::test($foo, array &$bar) must be compatible with '
        'Base::test($foo, array &$bar, $option = null, $extra = 3.1415926535898)'),
    "Zend/tests/argument_restriction_003.phpt": (
        "Fatal", 11, 'Declaration of Sub::test() must be compatible with Base::test(Foo $foo, array '
        "$bar, $option = null, $extra = 'llllllllll...')"),
    "Zend/tests/argument_restriction_006.phpt": (
        "Fatal", 8, 'Declaration of Sub::test($foo, $extra) must be compatible with Base::test($foo, '
        '$extra = [...])'),
    "Zend/tests/assign_coalesce_004.phpt": (
        "Fatal", 4, "Can't use function return value in write context"),
    "Zend/tests/assign_coalesce_005.phpt": (
        "Fatal", 5, 'Cannot re-assign $this'),
    "Zend/tests/assign_coalesce_009.phpt": (
        "Fatal", 2, 'Cannot use result of built-in function in write context'),
    "Zend/tests/asymmetric_visibility/cpp_no_type.phpt": (
        "Fatal", 4, 'Property with asymmetric visibility Foo::$bar must have type'),
    "Zend/tests/asymmetric_visibility/cpp_wider_set_scope.phpt": (
        "Fatal", 4, 'Visibility of property Foo::$bar must not be weaker than set visibility'),
    "Zend/tests/asymmetric_visibility/decrease_scope_private_protected.phpt": (
        "Fatal", 4, 'Visibility of property Foo::$bar must not be weaker than set visibility'),
    "Zend/tests/asymmetric_visibility/duplicate_modifier.phpt": (
        "Fatal", 4, 'Multiple access type modifiers are not allowed'),
    "Zend/tests/asymmetric_visibility/duplicate_modifier_2.phpt": (
        "Fatal", 4, 'Multiple access type modifiers are not allowed'),
    "Zend/tests/asymmetric_visibility/no_type.phpt": (
        "Fatal", 4, 'Property with asymmetric visibility Foo::$bar must have type'),
    "Zend/tests/asymmetric_visibility/override_private_public.phpt": (
        "Fatal", 7, 'Cannot override final property A::$foo'),
    "Zend/tests/asymmetric_visibility/override_protected_private.phpt": (
        "Fatal", 7, 'Set access level of B::$foo must be protected(set) (as in class A) or weaker'),
    "Zend/tests/asymmetric_visibility/override_public_private.phpt": (
        "Fatal", 7, 'Set access level of B::$foo must be omitted (as in class A)'),
    "Zend/tests/asymmetric_visibility/override_public_protected.phpt": (
        "Fatal", 7, 'Set access level of B::$foo must be omitted (as in class A)'),
    "Zend/tests/asymmetric_visibility/static_props.phpt": (
        "Fatal", 4, 'Static property may not have asymmetric visibility'),
    "Zend/tests/asymmetric_visibility/virtual_get_only.phpt": (
        "Fatal", 5, 'Read-only virtual property Foo::$bar must not specify asymmetric visibility'),
    "Zend/tests/asymmetric_visibility/virtual_set_only.phpt": (
        "Fatal", 5, 'Write-only virtual property Foo::$bar must not specify asymmetric visibility'),
    "Zend/tests/attributes/override/003.phpt": (
        "Fatal", 6, 'C::c() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/attributes/override/004.phpt": (
        "Fatal", 9, 'P::i() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/attributes/override/005.phpt": (
        "Fatal", 11, 'P::i() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/attributes/override/006.phpt": (
        "Fatal", 5, 'I::i() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/attributes/override/010.phpt": (
        "Fatal", 9, 'C::p() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/attributes/override/011.phpt": (
        "Fatal", 9, 'C::p() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/attributes/override/021.phpt": (
        "Fatal", 9, 'C::__construct() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/attributes/override/022.phpt": (
        "Fatal", 6, 'C::c() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/closure_use_parameter_name.phpt": (
        "Fatal", 4, 'Cannot use lexical variable $a as a parameter name'),
    "Zend/tests/closure_use_variable_twice.phpt": (
        "Fatal", 4, 'Cannot use variable $a twice'),
    "Zend/tests/constant_expressions_coalesce_empty_dim.phpt": (
        "Fatal", 3, 'Cannot use [] for reading'),
    "Zend/tests/constant_expressions_dynamic_class_name_error.phpt": (
        "Fatal", 4, 'Dynamic class names are not allowed in compile-time class constant references'),
    "Zend/tests/constant_expressions_static_class_name_error.phpt": (
        "Fatal", 3, '"static::" is not allowed in compile-time constants'),
    "Zend/tests/first_class_callable_008.phpt": (
        "Fatal", 6, 'Cannot create Closure for new expression'),
    "Zend/tests/first_class_callable_011.phpt": (
        "Fatal", 3, 'Cannot create Closure as attribute argument'),
    "Zend/tests/first_class_callable_012.phpt": (
        "Fatal", 3, 'Cannot combine nullsafe operator with Closure creation'),
    "Zend/tests/first_class_callable_013.phpt": (
        "Fatal", 3, 'Cannot combine nullsafe operator with Closure creation'),
    "Zend/tests/foreach_list_003.phpt": (
        "Fatal", 5, 'Cannot use list as key element'),
    "Zend/tests/foreach_list_004.phpt": (
        "Fatal", 5, 'Cannot use empty list'),
    "Zend/tests/function_arguments_001.phpt": (
        "Parse", 2, 'syntax error, unexpected identifier "string", expecting ")"'),
    "Zend/tests/function_arguments_002.phpt": (
        "Parse", 2, 'syntax error, unexpected token "/", expecting ")"'),
    "Zend/tests/function_outside_namespace.phpt": (
        "Fatal", 5, 'Namespace declaration statement has to be the very first statement or after any '
        'declare call in the script'),
    "Zend/tests/isset_expr_error.phpt": (
        "Fatal", 2, 'Cannot use isset() on the result of an expression (you can use "null !== '
        'expression" instead)'),
    "Zend/tests/isset_func_error.phpt": (
        "Fatal", 2, 'Cannot use isset() on the result of an expression (you can use "null !== '
        'expression" instead)'),
    "Zend/tests/list_008.phpt": (
        "Fatal", 3, 'Assignments can only happen to writable values'),
    "Zend/tests/list_010.phpt": (
        "Fatal", 3, 'Cannot mix [] and list()'),
    "Zend/tests/list_011.phpt": (
        "Parse", 3, 'syntax error, unexpected token ")", expecting "="'),
    "Zend/tests/list_012.phpt": (
        "Fatal", 3, 'Cannot use empty array elements in arrays'),
    "Zend/tests/list_013.phpt": (
        "Fatal", 3, 'Cannot use empty array elements in arrays'),
    "Zend/tests/list_014.phpt": (
        "Fatal", 3, 'Cannot assign to array(), use [] instead'),
    "Zend/tests/list_empty_error.phpt": (
        "Fatal", 3, 'Cannot use empty list'),
    "Zend/tests/list_empty_error_keyed.phpt": (
        "Fatal", 4, 'Cannot use empty array entries in keyed array assignment'),
    "Zend/tests/list_keyed_leading_comma.phpt": (
        "Fatal", 3, 'Cannot use empty array entries in keyed array assignment'),
    "Zend/tests/list_mixed_keyed_unkeyed.phpt": (
        "Fatal", 9, 'Cannot mix keyed and unkeyed array entries in assignments'),
    "Zend/tests/lsb_006.phpt": (
        "Fatal", 3, 'Cannot use "static" as class name, as it is reserved'),
    "Zend/tests/lsb_007.phpt": (
        "Fatal", 3, 'Cannot use "static" as interface name, as it is reserved'),
    "Zend/tests/lsb_008.phpt": (
        "Parse", 2, 'syntax error, unexpected token "static", expecting identifier'),
    "Zend/tests/lsb_009.phpt": (
        "Parse", 2, 'syntax error, unexpected token "static", expecting identifier'),
    "Zend/tests/magic_by_ref_001.phpt": (
        "Fatal", 4, 'Method test::__set() cannot take arguments by reference'),
    "Zend/tests/magic_by_ref_002.phpt": (
        "Fatal", 4, 'Method test::__set() cannot take arguments by reference'),
    "Zend/tests/magic_by_ref_003.phpt": (
        "Fatal", 4, 'Method test::__get() cannot take arguments by reference'),
    "Zend/tests/magic_by_ref_004.phpt": (
        "Fatal", 4, 'Method test::__unset() cannot take arguments by reference'),
    "Zend/tests/magic_by_ref_005.phpt": (
        "Fatal", 4, 'Method test::__isset() cannot take arguments by reference'),
    "Zend/tests/magic_by_ref_006.phpt": (
        "Fatal", 4, 'Method test::__call() cannot take arguments by reference'),
    "Zend/tests/magic_by_ref_007.phpt": (
        "Fatal", 4, 'Method test::__call() cannot take arguments by reference'),
    "Zend/tests/magic_methods_003.phpt": (
        "Fatal", 4, 'Method foo::__unset() cannot be static'),
    "Zend/tests/magic_methods_005.phpt": (
        "Fatal", 4, 'Method a::__call() cannot be static'),
    "Zend/tests/magic_methods_006.phpt": (
        "Fatal", 4, 'Method a::__callstatic() must be static'),
    "Zend/tests/magic_methods_007.phpt": (
        "Fatal", 4, 'Method b::__set() must take exactly 2 arguments'),
    "Zend/tests/magic_methods_010.phpt": (
        "Fatal", 4, 'Method a::__toString() cannot take arguments'),
    "Zend/tests/magic_methods_011.phpt": (
        "Fatal", 3, 'Foo::__set(): Parameter #1 ($name) must be of type string when declared'),
    "Zend/tests/magic_methods_012.phpt": (
        "Fatal", 3, 'Foo::__get(): Parameter #1 ($name) must be of type string when declared'),
    "Zend/tests/magic_methods_013.phpt": (
        "Fatal", 3, 'Foo::__isset(): Parameter #1 ($name) must be of type string when declared'),
    "Zend/tests/magic_methods_014.phpt": (
        "Fatal", 3, 'Foo::__unset(): Parameter #1 ($name) must be of type string when declared'),
    "Zend/tests/magic_methods_015.phpt": (
        "Fatal", 3, 'Foo::__call(): Parameter #1 ($name) must be of type string when declared'),
    "Zend/tests/magic_methods_016.phpt": (
        "Fatal", 3, 'Foo::__call(): Parameter #2 ($arguments) must be of type array when declared'),
    "Zend/tests/magic_methods_017.phpt": (
        "Fatal", 3, 'Foo::__callStatic(): Parameter #1 ($name) must be of type string when declared'),
    "Zend/tests/magic_methods_018.phpt": (
        "Fatal", 3, 'Foo::__callStatic(): Parameter #2 ($args) must be of type array when declared'),
    "Zend/tests/magic_methods_019.phpt": (
        "Fatal", 3, 'Foo::__unserialize(): Parameter #1 ($name) must be of type array when declared'),
    "Zend/tests/magic_methods_020.phpt": (
        "Fatal", 4, 'Foo::__set_state(): Parameter #1 ($properties) must be of type array when declared'),
    "Zend/tests/magic_methods_inheritance_rules_non_trivial_01.phpt": (
        "Fatal", 11, 'Declaration of C::__get(array|string $name): int must be compatible with '
        'B::__get(object|array|string $name): int'),
    "Zend/tests/magic_methods_inheritance_rules_non_trivial_02.phpt": (
        "Fatal", 11, 'Declaration of C::__get(object|array|string $name): int|float must be compatible'
        ' with B::__get(object|array|string $name): int'),
    "Zend/tests/magic_methods_serialize.phpt": (
        "Fatal", 3, 'Method Foo::__serialize() cannot take arguments'),
    "Zend/tests/magic_methods_set_state.phpt": (
        "Fatal", 4, 'Method Foo::__set_state() must be static'),
    "Zend/tests/magic_methods_sleep.phpt": (
        "Fatal", 3, 'Method Foo::__sleep() cannot take arguments'),
    "Zend/tests/magic_methods_unserialize.phpt": (
        "Fatal", 3, 'Method Foo::__unserialize() must take exactly 1 argument'),
    "Zend/tests/magic_methods_wakeup.phpt": (
        "Fatal", 3, 'Method Foo::__wakeup() cannot take arguments'),
    "Zend/tests/namespace_name_namespace.phpt": (
        "Fatal", 3, "Cannot use 'NAMEspace' as namespace name"),
    "Zend/tests/namespace_name_namespace_start.phpt": (
        "Parse", 3, 'syntax error, unexpected namespace-relative name "NAMEspace\\xyz", expecting "{"'),
    "Zend/tests/namespaced_name_whitespace.phpt": (
        "Parse", 3, 'syntax error, unexpected token "\\"'),
    "Zend/tests/ns_029.phpt": (
        "Fatal", 4, 'Cannot redeclare class Foo (previously declared as local import)'),
    "Zend/tests/ns_030.phpt": (
        "Fatal", 5, 'Cannot use A\\B as Foo because the name is already in use'),
    "Zend/tests/ns_068.phpt": (
        "Fatal", 3, 'Namespace declaration statement has to be the very first statement or after any '
        'declare call in the script'),
    "Zend/tests/ns_075.phpt": (
        "Fatal", 3, "Cannot redeclare constant 'NULL'"),
    "Zend/tests/ns_079.phpt": (
        "Fatal", 3, 'Namespace declarations cannot be nested'),
    "Zend/tests/ns_081.phpt": (
        "Fatal", 9, 'Cannot mix bracketed namespace declarations with unbracketed namespace declarations'),
    "Zend/tests/ns_083.phpt": (
        "Fatal", 4, 'Namespace declaration statement has to be the very first statement or after any '
        'declare call in the script'),
    "Zend/tests/ns_084.phpt": (
        "Fatal", 9, 'Cannot mix bracketed namespace declarations with unbracketed namespace declarations'),
    "Zend/tests/ns_087.phpt": (
        "Fatal", 10, 'No code may exist outside of namespace {}'),
    "Zend/tests/ns_088.phpt": (
        "Parse", 5, 'syntax error, unexpected token "{", expecting "}"'),
    "Zend/tests/ns_094.phpt": (
        "Parse", 7, 'syntax error, unexpected token "const", expecting "}"'),
    "Zend/tests/ns_096.phpt": (
        "Parse", 3, 'syntax error, unexpected fully qualified name "\\Baz", expecting identifier or '
        'namespaced name or "function" or "const"'),
    "Zend/tests/ns_trailing_comma_error_01.phpt": (
        "Parse", 2, 'syntax error, unexpected token "}", expecting identifier or namespaced name or '
        '"function" or "const"'),
    "Zend/tests/ns_trailing_comma_error_02.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting identifier or namespaced name or '
        '"function" or "const"'),
    "Zend/tests/ns_trailing_comma_error_03.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting "}"'),
    "Zend/tests/ns_trailing_comma_error_04.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting identifier or namespaced name or '
        '"function" or "const"'),
    "Zend/tests/ns_trailing_comma_error_05.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting "}"'),
    "Zend/tests/ns_trailing_comma_error_06.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting "}"'),
    "Zend/tests/ns_trailing_comma_error_07.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting identifier or namespaced name'),
    "Zend/tests/ns_trailing_comma_error_08.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting "}"'),
    "Zend/tests/property_hooks/abstract_get_set_readonly.phpt": (
        "Fatal", 5, 'Class C contains 1 abstract method and must therefore be declared abstract or '
        'implement the remaining methods (P::$prop::set)'),
    "Zend/tests/property_hooks/abstract_hook_in_non_abstract_class.phpt": (
        "Fatal", 3, 'Class Test contains 1 abstract method and must therefore be declared abstract or'
        ' implement the remaining methods (Test::$prop::get)'),
    "Zend/tests/property_hooks/abstract_hook_not_implemented.phpt": (
        "Fatal", 10, 'Class B contains 1 abstract method and must therefore be declared abstract or '
        'implement the remaining methods (A::$prop::get)'),
    "Zend/tests/property_hooks/abstract_prop_final.phpt": (
        "Fatal", 4, 'Cannot use the final modifier on an abstract property'),
    "Zend/tests/property_hooks/abstract_prop_not_implemented.phpt": (
        "Fatal", 3, 'Class A contains 2 abstract methods and must therefore be declared abstract or '
        'implement the remaining methods (A::$prop::get, A::$prop::set)'),
    "Zend/tests/property_hooks/abstract_prop_without_hooks.phpt": (
        "Fatal", 4, 'Only hooked properties may be declared abstract'),
    "Zend/tests/property_hooks/bug003.phpt": (
        "Fatal", 9, 'Cannot create Closure for parent property hook call'),
    "Zend/tests/property_hooks/bug004.phpt": (
        "Fatal", 5, 'Parameter $value of set hook B::$x must not have a default value'),
    "Zend/tests/property_hooks/default_on_virtual.phpt": (
        "Fatal", 6, 'Cannot specify default value for virtual hooked property Test::$prop'),
    "Zend/tests/property_hooks/default_on_virtual_with_inheritance.phpt": (
        "Fatal", 7, 'Cannot specify default value for virtual hooked property B::$prop'),
    "Zend/tests/property_hooks/duplicate_hook.phpt": (
        "Fatal", 6, 'Cannot redeclare property hook "get"'),
    "Zend/tests/property_hooks/final.phpt": (
        "Fatal", 9, 'Cannot override final property hook A::$prop::get()'),
    "Zend/tests/property_hooks/final_private_prop.phpt": (
        "Fatal", 4, 'Property cannot be both final and private'),
    "Zend/tests/property_hooks/final_prop.phpt": (
        "Fatal", 7, 'Cannot override final property A::$prop'),
    "Zend/tests/property_hooks/final_prop_2.phpt": (
        "Fatal", 7, 'Cannot override final property A::$prop'),
    "Zend/tests/property_hooks/gh15419_1.phpt": (
        "Fatal", 4, 'Hooked properties cannot be readonly'),
    "Zend/tests/property_hooks/gh15419_2.phpt": (
        "Fatal", 4, 'Hooked properties cannot be readonly'),
    "Zend/tests/property_hooks/interface_explicit_abstract.phpt": (
        "Fatal", 4, 'Property in interface cannot be explicitly abstract. All interface members are '
        'implicitly abstract'),
    "Zend/tests/property_hooks/interface_final_hook.phpt": (
        "Fatal", 3, 'Property hook cannot be both abstract and final'),
    "Zend/tests/property_hooks/interface_final_prop.phpt": (
        "Fatal", 3, 'Property in interface cannot be final'),
    "Zend/tests/property_hooks/interface_invalid_explicitly_abstract.phpt": (
        "Fatal", 4, 'Property in interface cannot be explicitly abstract. All interface members are '
        'implicitly abstract'),
    "Zend/tests/property_hooks/interface_not_public.phpt": (
        "Fatal", 4, 'Property in interface cannot be protected or private'),
    "Zend/tests/property_hooks/invalid_abstract_body.phpt": (
        "Fatal", 5, 'Abstract property Test::$prop must specify at least one abstract hook'),
    "Zend/tests/property_hooks/invalid_abstract_final.phpt": (
        "Fatal", 4, 'Property hook cannot be both abstract and final'),
    "Zend/tests/property_hooks/invalid_abstract_indirect.phpt": (
        "Fatal", 7, 'Class B contains 1 abstract method and must therefore be declared abstract or '
        'implement the remaining methods (A::$prop::get)'),
    "Zend/tests/property_hooks/invalid_abstract_indirect_2.phpt": (
        "Fatal", 7, 'Class B contains 1 abstract method and must therefore be declared abstract or '
        'implement the remaining methods (A::$prop::get)'),
    "Zend/tests/property_hooks/invalid_abstract_private.phpt": (
        "Fatal", 4, 'Property hook cannot be both abstract and private'),
    "Zend/tests/property_hooks/invalid_empty_hooks.phpt": (
        "Fatal", 4, 'Property hook list must not be empty'),
    "Zend/tests/property_hooks/invalid_final_private.phpt": (
        "Fatal", 4, 'Property hook cannot be both final and private'),
    "Zend/tests/property_hooks/invalid_hook_visibility.phpt": (
        "Fatal", 5, 'Cannot use the public modifier on a property hook'),
    "Zend/tests/property_hooks/invalid_static.phpt": (
        "Fatal", 5, 'Cannot use the static modifier on a property hook'),
    "Zend/tests/property_hooks/invalid_static_prop.phpt": (
        "Fatal", 4, 'Cannot declare hooks for static property'),
    "Zend/tests/property_hooks/no_get_parameters.phpt": (
        "Fatal", 5, 'get hook of property Test::$prop must not have a parameter list'),
    "Zend/tests/property_hooks/override_attribute_fail.phpt": (
        "Fatal", 12, 'B::$prop::get() has #[\\Override] attribute, but no matching parent method exists'),
    "Zend/tests/property_hooks/parent_get_not_in_class.phpt": (
        "Fatal", 3, 'Cannot use "parent" when no class scope is active'),
    "Zend/tests/property_hooks/parent_get_rw.phpt": (
        "Fatal", 14, "Can't use method return value in write context"),
    "Zend/tests/property_hooks/parent_in_different_hook.phpt": (
        "Fatal", 6, 'Must not use parent::$foo::get() in a different property hook (set)'),
    "Zend/tests/property_hooks/parent_in_different_property.phpt": (
        "Fatal", 6, 'Must not use parent::$bar::get() in a different property ($foo)'),
    "Zend/tests/property_hooks/parent_outside_property.phpt": (
        "Fatal", 5, 'Must not use parent::$prop::get() outside a property hook'),
    "Zend/tests/property_hooks/private_prop_final_hook.phpt": (
        "Fatal", 4, 'Property hook cannot be both final and private'),
    "Zend/tests/property_hooks/readonly.phpt": (
        "Fatal", 4, 'Hooked properties cannot be readonly'),
    "Zend/tests/property_hooks/type_compatibility_invalid.phpt": (
        "Fatal", 7, 'Declaration of B::$a::get(): int|float must be compatible with A::$a::get(): int'),
    "Zend/tests/property_hooks/type_compatibility_invalid_2.phpt": (
        "Fatal", 7, 'Declaration of B::$a::set(int $value): void must be compatible with '
        'A::$a::set(int|float $value): void'),
    "Zend/tests/property_hooks/unknown_hook.phpt": (
        "Fatal", 5, 'Unknown hook "foobar" for property Test::$prop, expected "get" or "set"'),
    "Zend/tests/property_hooks/unknown_hook_private.phpt": (
        "Fatal", 5, 'Unknown hook "foobar" for property Test::$prop, expected "get" or "set"'),
    "Zend/tests/self_class_const_outside_class.phpt": (
        "Fatal", 3, 'Cannot use "self" when no class scope is active'),
    "Zend/tests/static_in_trait_insteadof_reference.phpt": (
        "Fatal", 8, 'Cannot use "static" as trait name, as it is reserved'),
    "Zend/tests/static_variables_closure_bind.phpt": (
        "Fatal", 6, 'Duplicate declaration of static variable $a'),
    "Zend/tests/this_as_parameter.phpt": (
        "Fatal", 2, 'Cannot use $this as parameter'),
    "Zend/tests/traits/bug55524.phpt": (
        "Parse", 5, 'syntax error, unexpected token "extends", expecting "{"'),
    "Zend/tests/traits/bug60145.phpt": (
        "Fatal", 8, 'Cannot use traits inside of interfaces. foo is used in MyInterface'),
    "Zend/tests/traits/bugs/interfaces.phpt": (
        "Parse", 8, 'syntax error, unexpected token "implements", expecting "{"'),
    "Zend/tests/traits/error_009.phpt": (
        "Fatal", 5, 'Class foo cannot extend trait abc'),
    "Zend/tests/traits/error_013.phpt": (
        "Fatal", 8, 'Cannot use "static" as method modifier in trait alias'),
    "Zend/tests/traits/language018.phpt": (
        "Fatal", 6, 'Cannot use "abstract" as method modifier in trait alias'),
    "Zend/tests/unset_cast_removed.phpt": (
        "Fatal", 4, 'The (unset) cast is no longer supported'),
    "Zend/tests/use_late_binding_conflict.phpt": (
        "Fatal", 6, 'Cannot use Foo\\B as B because the name is already in use'),
    "tests/classes/__call_002.phpt": (
        "Fatal", 4, 'Method Test::__call() must take exactly 2 arguments'),
    "tests/classes/__set__get_002.phpt": (
        "Fatal", 3, 'Method Test::__get() must take exactly 1 argument'),
    "tests/classes/__set__get_003.phpt": (
        "Fatal", 3, 'Method Test::__set() must take exactly 2 arguments'),
    "tests/classes/bug29446.phpt": (
        "Fatal", 5, 'Cannot redefine class constant testClass::TEST_CONST'),
    "tests/classes/property_override_protectedStatic_private.phpt": (
        "Fatal", 11, 'Cannot redeclare static A::$p as non static B::$p'),
    "tests/classes/property_override_protectedStatic_privateStatic.phpt": (
        "Fatal", 11, 'Access level to B::$p must be protected (as in class A) or weaker'),
    "tests/classes/property_override_protectedStatic_protected.phpt": (
        "Fatal", 11, 'Cannot redeclare static A::$p as non static B::$p'),
    "tests/classes/property_override_protectedStatic_public.phpt": (
        "Fatal", 11, 'Cannot redeclare static A::$p as non static B::$p'),
    "tests/classes/property_override_protected_private.phpt": (
        "Fatal", 11, 'Access level to B::$p must be protected (as in class A) or weaker'),
    "tests/classes/property_override_protected_privateStatic.phpt": (
        "Fatal", 11, 'Cannot redeclare non static A::$p as static B::$p'),
    "tests/classes/property_override_protected_protectedStatic.phpt": (
        "Fatal", 11, 'Cannot redeclare non static A::$p as static B::$p'),
    "tests/classes/property_override_protected_publicStatic.phpt": (
        "Fatal", 11, 'Cannot redeclare non static A::$p as static B::$p'),
    "tests/classes/property_override_publicStatic_private.phpt": (
        "Fatal", 11, 'Cannot redeclare static A::$p as non static B::$p'),
    "tests/classes/property_override_publicStatic_privateStatic.phpt": (
        "Fatal", 11, 'Access level to B::$p must be public (as in class A)'),
    "tests/classes/property_override_publicStatic_protected.phpt": (
        "Fatal", 11, 'Cannot redeclare static A::$p as non static B::$p'),
    "tests/classes/property_override_publicStatic_protectedStatic.phpt": (
        "Fatal", 11, 'Access level to B::$p must be public (as in class A)'),
    "tests/classes/property_override_publicStatic_public.phpt": (
        "Fatal", 11, 'Cannot redeclare static A::$p as non static B::$p'),
    "tests/classes/property_override_public_private.phpt": (
        "Fatal", 11, 'Access level to B::$p must be public (as in class A)'),
    "tests/classes/property_override_public_privateStatic.phpt": (
        "Fatal", 11, 'Cannot redeclare non static A::$p as static B::$p'),
    "tests/classes/property_override_public_protected.phpt": (
        "Fatal", 11, 'Access level to B::$p must be public (as in class A)'),
    "tests/classes/property_override_public_protectedStatic.phpt": (
        "Fatal", 11, 'Cannot redeclare non static A::$p as static B::$p'),
    "tests/classes/property_override_public_publicStatic.phpt": (
        "Fatal", 11, 'Cannot redeclare non static A::$p as static B::$p'),
    "tests/classes/static_mix_1.phpt": (
        "Fatal", 10, 'Cannot make static method pass::show() non static in class fail'),
    "tests/classes/static_mix_2.phpt": (
        "Fatal", 10, 'Cannot make non static method pass::show() static in class fail'),
    "tests/classes/static_this.phpt": (
        "Fatal", 16, 'Cannot use $this as parameter'),
    "tests/classes/this.phpt": (
        "Fatal", 11, 'Cannot re-assign $this'),
    "tests/classes/type_hinting_005a.phpt": (
        "Fatal", 8, 'Declaration of D2::f(SomeClass $a) must be compatible with C::f(array $a)'),
    "tests/classes/type_hinting_005c.phpt": (
        "Fatal", 5, 'Declaration of D::f(array $a) must be compatible with C::f(SomeClass $a)'),
    "tests/classes/type_hinting_005d.phpt": (
        "Fatal", 5, 'Declaration of D::f(array $a) must be compatible with C::f($a)'),
    "tests/lang/bug21820.phpt": (
        "Parse", 6, 'syntax error, unexpected string content "", expecting "-" or identifier or '
        'variable or number'),
    "tests/lang/bug24573.phpt": (
        "Fatal", 6, 'Cannot re-assign $this'),
    "tests/lang/foreachLoop.006.phpt": (
        "Fatal", 3, 'Key element cannot be a reference'),
    "tests/lang/invalid_octal.phpt": (
        "Parse", 3, 'Invalid numeric literal'),
    "tests/lang/static_basic_002.phpt": (
        "Fatal", 4, 'Duplicate declaration of static variable $a'),
    "tests/lang/string/unicode_escape_empty.phpt": (
        "Parse", 3, 'Invalid UTF-8 codepoint escape sequence'),
    "tests/lang/string/unicode_escape_incomplete.phpt": (
        "Parse", 3, 'Invalid UTF-8 codepoint escape sequence'),
    "tests/lang/string/unicode_escape_large_codepoint.phpt": (
        "Parse", 3, 'Invalid UTF-8 codepoint escape sequence: Codepoint too large'),
    "tests/lang/string/unicode_escape_sign.phpt": (
        "Parse", 3, 'Invalid UTF-8 codepoint escape sequence'),
    "tests/lang/string/unicode_escape_sign2.phpt": (
        "Parse", 3, 'Invalid UTF-8 codepoint escape sequence'),
    "tests/lang/string/unicode_escape_whitespace.phpt": (
        "Parse", 3, 'Invalid UTF-8 codepoint escape sequence'),
    "tests/lang/type_hints_003.phpt": (
        "Fatal", 3, 'Cannot use int as default value for parameter $p of type P'),
}
