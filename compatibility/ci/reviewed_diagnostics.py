"""Exact PHP 8.4.29 compile diagnostics for reviewed selections.

COMPILE_ERRORS covers the 15 selections added at the 20% checkpoint and
THIRTY_PERCENT_ERRORS the 19 scope selections added at the 30% checkpoint.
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

# The driver keeps 300 bytes of each stream. The Linux previews of the four
# internal_declaration_error cases end inside the staged path, before the line.
# Their lines follow the userland cases: the child method's declaration line.
THIRTY_PERCENT_ERRORS = {
    "Zend/tests/030.phpt": (
        "Fatal", 11, 'Cannot re-assign $this'),
    "Zend/tests/031.phpt": (
        "Fatal", 4, 'Cannot use [] for reading'),
    "Zend/tests/034.phpt": (
        "Fatal", 13, 'Switch statements may only contain one default clause'),
    "Zend/tests/abstract_inheritance_003.phpt": (
        "Fatal", 4, 'Declaration of B::bar($x) must be compatible with A::bar($x, $y = 0)'),
    "Zend/tests/access_modifiers_001.phpt": (
        "Fatal", 4, 'Multiple access type modifiers are not allowed'),
    "Zend/tests/access_modifiers_002.phpt": (
        "Fatal", 4, 'Multiple access type modifiers are not allowed'),
    "Zend/tests/access_modifiers_003.phpt": (
        "Fatal", 3, 'Multiple final modifiers are not allowed'),
    "Zend/tests/access_modifiers_004.phpt": (
        "Fatal", 4, 'Multiple abstract modifiers are not allowed'),
    "Zend/tests/access_modifiers_005.phpt": (
        "Fatal", 4, 'Multiple final modifiers are not allowed'),
    "Zend/tests/access_modifiers_006.phpt": (
        "Fatal", 4, 'Multiple static modifiers are not allowed'),
    "Zend/tests/access_modifiers_007.phpt": (
        "Fatal", 4, 'Cannot use the final modifier on an abstract method'),
    "Zend/tests/access_modifiers_013.phpt": (
        "Fatal", 3, 'Cannot use the final modifier on an abstract class'),
    "Zend/tests/allow_dynamic_properties_on_enum.phpt": (
        "Fatal", 4, 'Cannot apply #[AllowDynamicProperties] to enum Test'),
    "Zend/tests/allow_dynamic_properties_on_interface.phpt": (
        "Fatal", 4, 'Cannot apply #[AllowDynamicProperties] to interface Test'),
    "Zend/tests/allow_dynamic_properties_on_trait.phpt": (
        "Fatal", 4, 'Cannot apply #[AllowDynamicProperties] to trait Test'),
    "Zend/tests/array_unpack/in_destructuring.phpt": (
        "Fatal", 3, 'Spread operator is not supported in assignments'),
    "Zend/tests/array_unpack/in_destructuring_2.phpt": (
        "Fatal", 3, 'Spread operator is not supported in assignments'),
    "Zend/tests/array_unpack/unpack_invalid_type_compile_time.phpt": (
        "Fatal", 3, 'Only arrays and Traversables can be unpacked, int given'),
    "Zend/tests/break_error_001.phpt": (
        "Fatal", 3, "'break' operator accepts only positive integers"),
    "Zend/tests/break_error_002.phpt": (
        "Fatal", 3, "'break' operator with non-integer operand is no longer supported"),
    "Zend/tests/break_error_003.phpt": (
        "Fatal", 3, "'break' not in the 'loop' or 'switch' context"),
    "Zend/tests/break_error_004.phpt": (
        "Fatal", 4, "Cannot 'break' 2 levels"),
    "Zend/tests/bug60573.phpt": (
        "Fatal", 49, 'Declaration of Bar4::setSelf(Bar4 $s) must be compatible with Foo4::setSelf(Foo4 $s)'),
    "Zend/tests/bug60573_2.phpt": (
        "Fatal", 55, 'Declaration of Bar5::setSelf(Foo5 $s) must be compatible with Foo5::setSelf(Base $s)'),
    "Zend/tests/bug60611.phpt": (
        "Fatal", 10, 'Method name must be a string'),
    "Zend/tests/bug60613.phpt": (
        "Fatal", 8, 'Method name must be a string'),
    "Zend/tests/bug61970_1.phpt": (
        "Fatal", 8, 'Access level to Bar::__construct() must be public (as in class Foo)'),
    "Zend/tests/bug61970_2.phpt": (
        "Fatal", 12, 'Access level to Baz::__construct() must be public (as in class Foo)'),
    "Zend/tests/bug62814.phpt": (
        "Fatal", 12, 'Access level to C::test() must be protected (as in class B) or weaker'),
    "Zend/tests/bug64515.phpt": (
        "Fatal", 2, 'Redefinition of parameter $unused'),
    "Zend/tests/bug64660.phpt": (
        "Parse", 3, 'memory exhausted'),
    "Zend/tests/bug64988.phpt": (
        "Fatal", 17, 'Declaration of Smooth1::insert(array $data) must be compatible with '
        'Noisy1::insert(array $data, $option1 = null)'),
    "Zend/tests/bug68370.phpt": (
        "Fatal", 4, 'Cannot unset $this'),
    "Zend/tests/bug69767.phpt": (
        "Fatal", 2, 'Cannot use int as default value for parameter $bar of type string'),
    "Zend/tests/builtin_in_write_context_error1.phpt": (
        "Fatal", 3, 'Cannot use result of built-in function in write context'),
    "Zend/tests/builtin_in_write_context_error2.phpt": (
        "Fatal", 3, 'Cannot use result of built-in function in write context'),
    "Zend/tests/call_user_func_array_array_slice_named_args.phpt": (
        "Fatal", 2, 'Cannot use positional argument after named argument'),
    "Zend/tests/class_name_as_scalar_error_001.phpt": (
        "Fatal", 5, 'static::class cannot be used for compile-time class name resolution'),
    "Zend/tests/class_name_as_scalar_error_002.phpt": (
        "Fatal", 5, 'Cannot use "parent" when current class scope has no parent'),
    "Zend/tests/class_name_as_scalar_error_003.phpt": (
        "Fatal", 5, 'static::class cannot be used for compile-time class name resolution'),
    "Zend/tests/class_on_constant_evaluated_expression.phpt": (
        "Fatal", 3, 'Cannot use "::class" on int'),
    "Zend/tests/class_on_expression_in_constant_expression.phpt": (
        "Fatal", 3, '(expression)::class cannot be used in constant expressions'),
    "Zend/tests/class_uses_static.phpt": (
        "Fatal", 4, 'Cannot use "static" as trait name, as it is reserved'),
    "Zend/tests/closure_use_auto_global.phpt": (
        "Fatal", 4, 'Cannot use auto-global as lexical variable'),
    "Zend/tests/constexpr/new_not_allowed_class_constant.phpt": (
        "Fatal", 10, 'New expressions are not supported in this context'),
    "Zend/tests/constexpr/new_positional_after_named.phpt": (
        "Fatal", 3, 'Cannot use positional argument after named argument'),
    "Zend/tests/constructor_abstract_grantparent.phpt": (
        "Fatal", 10, 'Declaration of C::__construct() must be compatible with A::__construct(X $x)'),
    "Zend/tests/custom_assert_forbidden.phpt": (
        "Fatal", 5, 'Defining a custom assert() function is not allowed, as the function has special '
        'semantics'),
    "Zend/tests/declare_006.phpt": (
        "Fatal", 2, 'declare(ticks) value must be a literal'),
    "Zend/tests/duplicate_label_error.phpt": (
        "Fatal", 4, "Label 'foo' already defined"),
    "Zend/tests/first_class_callable_assert2.phpt": (
        "Fatal", 4, 'Cannot create Closure as attribute argument'),
    "Zend/tests/first_class_callable_assert3.phpt": (
        "Fatal", 3, 'Cannot create Closure for new expression'),
    "Zend/tests/flexible-heredoc-error1.phpt": (
        "Parse", 4, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-heredoc-error11.phpt": (
        "Parse", 5, 'Invalid body indentation level (expecting an indentation level of at least 1)'),
    "Zend/tests/flexible-heredoc-error12.phpt": (
        "Parse", 5, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-heredoc-error13.phpt": (
        "Parse", 5, 'Invalid body indentation level (expecting an indentation level of at least 1)'),
    "Zend/tests/flexible-heredoc-error2.phpt": (
        "Parse", 4, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-heredoc-error3.phpt": (
        "Parse", 4, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-heredoc-error4.phpt": (
        "Parse", 6, 'Invalid body indentation level (expecting an indentation level of at least 5)'),
    "Zend/tests/flexible-heredoc-error5.phpt": (
        "Parse", 4, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-heredoc-error6.phpt": (
        "Parse", 4, 'syntax error, unexpected end of file'),
    "Zend/tests/flexible-heredoc-error7.phpt": (
        "Parse", 5, 'syntax error, unexpected end of file, expecting variable or heredoc end or "${" or '
        '"{$"'),
    "Zend/tests/flexible-heredoc-error8.phpt": (
        "Parse", 4, 'Invalid body indentation level (expecting an indentation level of at least 1)'),
    "Zend/tests/flexible-heredoc-error9.phpt": (
        "Parse", 6, 'Invalid body indentation level (expecting an indentation level of at least 2)'),
    "Zend/tests/flexible-nowdoc-error1.phpt": (
        "Parse", 4, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-nowdoc-error2.phpt": (
        "Parse", 4, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-nowdoc-error3.phpt": (
        "Parse", 4, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-nowdoc-error4.phpt": (
        "Parse", 6, 'Invalid body indentation level (expecting an indentation level of at least 5)'),
    "Zend/tests/flexible-nowdoc-error5.phpt": (
        "Parse", 4, 'Invalid indentation - tabs and spaces cannot be mixed'),
    "Zend/tests/flexible-nowdoc-error6.phpt": (
        "Parse", 4, 'syntax error, unexpected end of file'),
    "Zend/tests/flexible-nowdoc-error7.phpt": (
        "Parse", 5, 'syntax error, unexpected end of file, expecting variable or heredoc end or "${" or '
        '"{$"'),
    "Zend/tests/function_arguments/call_with_leading_comma_error.phpt": (
        "Parse", 2, 'syntax error, unexpected token ","'),
    "Zend/tests/function_arguments/call_with_multi_inner_comma_error.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting ")"'),
    "Zend/tests/function_arguments/call_with_multi_trailing_comma_error.phpt": (
        "Parse", 2, 'syntax error, unexpected token ",", expecting ")"'),
    "Zend/tests/function_arguments/call_with_only_comma_error.phpt": (
        "Parse", 2, 'syntax error, unexpected token ","'),
    "Zend/tests/gh10377_1.phpt": (
        "Fatal", 3, 'Cannot apply #[AllowDynamicProperties] to readonly class class@anonymous'),
    "Zend/tests/gh10377_2.phpt": (
        "Fatal", 3, 'Cannot use the abstract modifier on an anonymous class'),
    "Zend/tests/gh10377_3.phpt": (
        "Fatal", 3, 'Cannot use the final modifier on an anonymous class'),
    "Zend/tests/gh10377_4.phpt": (
        "Fatal", 3, 'Multiple readonly modifiers are not allowed'),
    "Zend/tests/gh11320_3.phpt": (
        "Fatal", 2, 'Cannot use list() as standalone expression'),
    "Zend/tests/gh9138.phpt": (
        "Fatal", 4, 'Cannot use empty array elements in arrays'),
    "Zend/tests/gh9138_2.phpt": (
        "Fatal", 4, 'Cannot use empty array elements in arrays'),
    "Zend/tests/heredoc_013.phpt": (
        "Parse", 4, 'syntax error, unexpected heredoc start "<<<"MYLABEL"'),
    "Zend/tests/heredoc_014.phpt": (
        "Parse", 3, 'syntax error, unexpected token "<<"'),
    "Zend/tests/in-de-crement/increment_function_return_error.phpt": (
        "Fatal", 7, "Can't use function return value in write context"),
    "Zend/tests/interface_extends_static.phpt": (
        "Fatal", 3, 'Cannot use "static" as interface name, as it is reserved'),
    "Zend/tests/invalid_const_class_name.phpt": (
        "Fatal", 2, 'Illegal class name'),
    "Zend/tests/jump06.phpt": (
        "Fatal", 2, "'goto' to undefined label 'L1'"),
    "Zend/tests/jump07.phpt": (
        "Fatal", 5, "'goto' into loop or switch statement is disallowed"),
    "Zend/tests/jump08.phpt": (
        "Fatal", 2, "'goto' into loop or switch statement is disallowed"),
    "Zend/tests/jump09.phpt": (
        "Fatal", 7, "'goto' into loop or switch statement is disallowed"),
    "Zend/tests/jump10.phpt": (
        "Fatal", 2, "'goto' into loop or switch statement is disallowed"),
    "Zend/tests/match/038.phpt": (
        "Fatal", 7, 'Match expressions may only contain one default arm'),
    "Zend/tests/new_without_parentheses/assign_to_new.phpt": (
        "Parse", 3, 'syntax error, unexpected token "="'),
    "Zend/tests/new_without_parentheses/new_without_ctor_arguments_parentheses_array_access.phpt": (
        "Parse", 7, 'syntax error, unexpected token "[", expecting "," or ";"'),
    "Zend/tests/new_without_parentheses/new_without_ctor_arguments_parentheses_constant.phpt": (
        "Parse", 8, 'syntax error, unexpected identifier "C", expecting variable or "$"'),
    "Zend/tests/new_without_parentheses/new_without_ctor_arguments_parentheses_method.phpt": (
        "Parse", 11, 'syntax error, unexpected token "->"'),
    "Zend/tests/new_without_parentheses/new_without_ctor_arguments_parentheses_property.phpt": (
        "Parse", 8, 'syntax error, unexpected token "->", expecting "," or ";"'),
    "Zend/tests/new_without_parentheses/new_without_ctor_arguments_parentheses_static_method.phpt": (
        "Parse", 11, 'syntax error, unexpected identifier "test", expecting variable or "$"'),
    "Zend/tests/new_without_parentheses/unset_new.phpt": (
        "Parse", 3, 'syntax error, unexpected token ")", expecting "->" or "?->" or "["'),
    "Zend/tests/nullable_types/union_nullable_property_fails.phpt": (
        "Fatal", 4, 'Default value for property of type string|int may not be null. Use the nullable type '
        'string|int|null to allow null default value'),
    "Zend/tests/nullsafe_operator/004.phpt": (
        "Fatal", 4, "Can't use nullsafe operator in write context"),
    "Zend/tests/nullsafe_operator/005.phpt": (
        "Fatal", 4, "Can't use nullsafe operator in write context"),
    "Zend/tests/nullsafe_operator/006.phpt": (
        "Fatal", 4, "Can't use nullsafe operator in write context"),
    "Zend/tests/nullsafe_operator/007.phpt": (
        "Fatal", 4, "Can't use nullsafe operator in write context"),
    "Zend/tests/nullsafe_operator/008.phpt": (
        "Fatal", 4, "Can't use nullsafe operator in write context"),
    "Zend/tests/nullsafe_operator/009.phpt": (
        "Fatal", 4, 'Cannot take reference of a nullsafe chain'),
    "Zend/tests/nullsafe_operator/010.phpt": (
        "Fatal", 4, 'Cannot take reference of a nullsafe chain'),
    "Zend/tests/nullsafe_operator/017.phpt": (
        "Fatal", 4, 'Cannot take reference of a nullsafe chain'),
    "Zend/tests/nullsafe_operator/020.phpt": (
        "Fatal", 12, "Can't use nullsafe operator in write context"),
    "Zend/tests/nullsafe_operator/021.phpt": (
        "Fatal", 14, 'Assignments can only happen to writable values'),
    "Zend/tests/nullsafe_operator/022.phpt": (
        "Fatal", 4, "Can't use nullsafe operator in write context"),
    "Zend/tests/nullsafe_operator/024.phpt": (
        "Fatal", 4, "Can't use nullsafe operator in write context"),
    "Zend/tests/object_types/invalid_default_value.phpt": (
        "Fatal", 3, 'Cannot use int as default value for parameter $obj of type object'),
    "Zend/tests/object_types/missing_return_type_inheritance_in_class.phpt": (
        "Fatal", 8, 'Declaration of Two::a() must be compatible with One::a(): object'),
    "Zend/tests/parameter_default_values/internal_declaration_error_class_const.phpt": (
        "Fatal", 4, 'Declaration of MyDateTimeZone::listIdentifiers(): array must be compatible with '
        'DateTimeZone::listIdentifiers(int $timezoneGroup = DateTimeZone::ALL, ?string $countryCode = '
        'null): array'),
    "Zend/tests/parameter_default_values/internal_declaration_error_const.phpt": (
        "Fatal", 4, 'Declaration of MyDateTimeZone::getTransitions(): array|false must be compatible with '
        'DateTimeZone::getTransitions(int $timestampBegin = PHP_INT_MIN, int $timestampEnd = '
        'PHP_INT_MAX): array|false'),
    "Zend/tests/parameter_default_values/internal_declaration_error_int.phpt": (
        "Fatal", 4, 'Declaration of MyDateTime::setTime(int $hour, int $minute, int $second = 0, bool '
        '$microsecond = false): DateTime must be compatible with DateTime::setTime(int $hour, int '
        '$minute, int $second = 0, int $microsecond = 0): DateTime'),
    "Zend/tests/parameter_default_values/internal_declaration_error_null.phpt": (
        "Fatal", 4, 'Declaration of MyDateTime::createFromFormat(): DateTime|false must be compatible with '
        'DateTime::createFromFormat(string $format, string $datetime, ?DateTimeZone $timezone = null): '
        'DateTime|false'),
    "Zend/tests/parameter_default_values/userland_declaration_error_class_const.phpt": (
        "Fatal", 17, 'Declaration of B::foo() must be compatible with A::foo($param1 = Foo\\Bar::CONSTANT, '
        '$param2 = Foo\\Bar::CONSTANT, $param3 = Foo\\Bar::CONSTANT)'),
    "Zend/tests/parameter_default_values/userland_declaration_error_const.phpt": (
        "Fatal", 17, 'Declaration of B::foo() must be compatible with A::foo($param1 = Foo\\CONSTANT, '
        '$param2 = Foo\\CONSTANT, $param3 = Foo\\CONSTANT)'),
    "Zend/tests/property_hooks/gh17234.phpt": (
        "Fatal", 6, 'Must not use parent::$0::get() in a different property ($a)'),
    "Zend/tests/type_declarations/typed_class_constants_inheritance_error1.phpt": (
        "Fatal", 6, 'Type of B::CONST1 must be compatible with A::CONST1 of type int'),
    "Zend/tests/type_declarations/typed_class_constants_inheritance_error2.phpt": (
        "Fatal", 6, 'Type of B::CONST1 must be compatible with A::CONST1 of type int'),
    "Zend/tests/type_declarations/typed_class_constants_multiple_constants.phpt": (
        "Fatal", 4, 'Cannot use string as value for class constant Test::Y of type int'),
    "Zend/tests/type_declarations/typed_class_constants_type_error1.phpt": (
        "Fatal", 3, 'Cannot use int as value for class constant A::CONST1 of type string'),
    "Zend/tests/type_declarations/typed_class_constants_type_error4.phpt": (
        "Fatal", 3, 'Class constant A::CONST1 cannot have type callable'),
    "Zend/tests/type_declarations/typed_class_constants_type_error5.phpt": (
        "Fatal", 3, 'Class constant A::CONST1 cannot have type void'),
    "Zend/tests/type_declarations/typed_class_constants_type_error6.phpt": (
        "Fatal", 3, 'Class constant A::CONST1 cannot have type never'),
    "Zend/tests/type_declarations/typed_properties_035.phpt": (
        "Fatal", 6, 'Type of Baz::$bar must not be defined (as in class Foo)'),
    "Zend/tests/type_declarations/typed_properties_049.phpt": (
        "Fatal", 3, 'Default value for property of type int may not be null. Use the nullable type ?int to '
        'allow null default value'),
    "Zend/tests/type_declarations/typed_properties_053.phpt": (
        "Fatal", 3, 'Property A::$a cannot have type callable'),
    "Zend/tests/type_declarations/typed_properties_054.phpt": (
        "Fatal", 3, 'Property A::$a cannot have type ?callable'),
    "Zend/tests/type_declarations/typed_properties_109.phpt": (
        "Fatal", 3, 'Property Foo::$int cannot have type never'),
    "Zend/tests/type_declarations/typed_properties_protected_inheritance_mismatch.phpt": (
        "Fatal", 4, 'Type of B::$x must be int (as in class A)'),
    "Zend/tests/type_declarations/typed_return_null_false_without_value.phpt": (
        "Fatal", 4, 'A function with return type must return a value (did you mean "return null;" instead '
        'of "return;"?)'),
    "Zend/tests/type_declarations/typed_return_null_without_value.phpt": (
        "Fatal", 4, 'A function with return type must return a value (did you mean "return null;" instead '
        'of "return;"?)'),
    "Zend/tests/type_declarations/typed_return_without_value.phpt": (
        "Fatal", 4, 'A function with return type must return a value'),
    "Zend/tests/type_declarations/variance/parent_in_class_failure1.phpt": (
        "Fatal", 5, 'Cannot use "parent" when current class scope has no parent'),
    "Zend/tests/type_declarations/variance/parent_in_class_failure2.phpt": (
        "Fatal", 9, 'Declaration of B4::method(A4 $x) must be compatible with A4::method(P4 $x)'),
    "Zend/tests/type_declarations/variance/return_type_will_change_class_error.phpt": (
        "Fatal", 4, 'Attribute "ReturnTypeWillChange" cannot target class (allowed targets: method)'),
    "Zend/tests/type_declarations/variance/return_type_will_change_function_error.phpt": (
        "Fatal", 4, 'Attribute "ReturnTypeWillChange" cannot target function (allowed targets: method)'),
    "Zend/tests/type_declarations/variance/return_type_will_change_property_error.phpt": (
        "Fatal", 6, 'Attribute "ReturnTypeWillChange" cannot target property (allowed targets: method)'),
    "Zend/tests/type_declarations/variance/static_variance_failure.phpt": (
        "Fatal", 7, 'Declaration of B::test(): B must be compatible with A::test(): static'),
    "ext/date/tests/ExtendDateTime.phpt": (
        "Fatal", 3, 'Method MyDateTime::__set_state() must take exactly 1 argument'),
    "ext/tokenizer/tests/PhpToken_final_constructor.phpt": (
        "Fatal", 4, 'Cannot override final method PhpToken::__construct()'),
}
