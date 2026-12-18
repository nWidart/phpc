static bool phpc_http_trace;
// Source-checked Laravel Router::resolveMiddleware, restricted to short, flat,
// plain stacks. PHPC_GATHER also handles priority moves. Never call an autoloader or a user callback here.
// A NULL result lets Laravel start from its original inputs.
#define PHPC_STACK_LIMIT 64

typedef struct {
    zend_string *names[PHPC_STACK_LIMIT];
    zend_string *priority[PHPC_STACK_LIMIT];
    size_t count, priorities;
    unsigned char ranks[PHPC_STACK_LIMIT];
} phpc_stack;

static bool phpc_plain_name(zval *value)
{
    if (!value || Z_TYPE_P(value) != IS_STRING || !Z_STRLEN_P(value)) return false;
    // Exclude numeric array keys, parameter lists and ambiguous class names.
    const char *s = Z_STRVAL_P(value);
    return ((*s >= 'A' && *s <= 'Z') || (*s >= 'a' && *s <= 'z') || *s == '_')
        && !memchr(s, ':', Z_STRLEN_P(value)) && !memchr(s, 0, Z_STRLEN_P(value));
}

static size_t phpc_priority(const phpc_stack *stack, zend_string *name)
{
    for (size_t i = 0; i < stack->priorities; i++) {
        if (zend_string_equals(name, stack->priority[i])) return i + 1;
    }
    return 0;
}

static bool phpc_append(phpc_stack *stack, zval *item, HashTable *aliases)
{
    if (stack->count >= PHPC_STACK_LIMIT) return false;
    zval *alias = zend_hash_find(aliases, Z_STR_P(item));
    if (alias && !phpc_plain_name(alias)) return false;
    zend_string *name = alias ? Z_STR_P(alias) : Z_STR_P(item);
    for (size_t i = 0; i < stack->count; i++) {
        if (zend_string_equals(name, stack->names[i])) return false;
    }

    // SortedMiddleware tests the exact name, then class_implements() in
    // declaration order, then class_parents() from nearest to furthest.
    size_t rank = phpc_priority(stack, name);
    if (!rank) {
        zend_class_entry *ce = zend_lookup_class_ex(name, NULL, ZEND_FETCH_CLASS_NO_AUTOLOAD);
        if (!ce || !(ce->ce_flags & ZEND_ACC_LINKED)) return false;
        for (uint32_t i = 0; !rank && i < ce->num_interfaces; i++) {
            rank = phpc_priority(stack, ce->interfaces[i]->name);
        }
        for (ce = ce->parent; !rank && ce; ce = ce->parent) {
            rank = phpc_priority(stack, ce->name);
        }
#ifndef PHPC_GATHER
        if (rank) return false;
#endif
    }

    // The prefix is already ordered. Laravel repeatedly moves this item
    // before the preceding higher rank, carrying intervening unranked items
    // to the right. Compute the final insertion point in a single scan.
    size_t at = stack->count;
    if (rank) {
        for (size_t i = at; i > 0; i--) {
            if (!stack->ranks[i-1]) continue;
            if (stack->ranks[i-1] <= rank) break;
#ifndef PHPC_GATHER
            return false;
#else
            at = i-1;
#endif
        }
    }
    for (size_t i = stack->count; i > at; i--) {
        stack->names[i] = stack->names[i-1];
        stack->ranks[i] = stack->ranks[i-1];
    }
    stack->names[at] = name;
    stack->ranks[at] = (unsigned char)rank;
    stack->count++;
    return true;
}

ZEND_BEGIN_ARG_INFO_EX(phpc_middleware_args, 0, 0, 4)
    ZEND_ARG_INFO(0, middleware)
    ZEND_ARG_INFO(0, aliases)
    ZEND_ARG_INFO(0, groups)
    ZEND_ARG_INFO(0, priority)
ZEND_END_ARG_INFO()

PHP_FUNCTION(phpc_middleware)
{
    HashTable *items, *aliases, *groups, *priority;
    ZEND_PARSE_PARAMETERS_START_EX(ZEND_PARSE_PARAMS_QUIET, 4, 4)
        Z_PARAM_ARRAY_HT(items)
        Z_PARAM_ARRAY_HT(aliases)
        Z_PARAM_ARRAY_HT(groups)
        Z_PARAM_ARRAY_HT(priority)
    ZEND_PARSE_PARAMETERS_END_EX(RETURN_NULL());

    if (!zend_array_is_list(priority) || zend_hash_num_elements(priority) > PHPC_STACK_LIMIT ||
        zend_hash_num_elements(items) > PHPC_STACK_LIMIT) RETURN_NULL();

    phpc_stack stack = {0};
    zval *value;
    ZEND_HASH_FOREACH_VAL(priority, value) {
        if (!phpc_plain_name(value)) RETURN_NULL();
        stack.priority[stack.priorities++] = Z_STR_P(value);
    } ZEND_HASH_FOREACH_END();

    ZEND_HASH_FOREACH_VAL(items, value) {
        if (!phpc_plain_name(value)) RETURN_NULL();
        zval *group = zend_hash_find(groups, Z_STR_P(value));
        if (!group) {
            if (!phpc_append(&stack, value, aliases)) RETURN_NULL();
            continue;
        }
        if (Z_TYPE_P(group) != IS_ARRAY || zend_hash_exists(aliases, Z_STR_P(value))) RETURN_NULL();
        zval *member;
        ZEND_HASH_FOREACH_VAL(Z_ARRVAL_P(group), member) {
            if (!phpc_plain_name(member) || zend_hash_exists(groups, Z_STR_P(member)) ||
                !phpc_append(&stack, member, aliases)) RETURN_NULL();
        } ZEND_HASH_FOREACH_END();
    } ZEND_HASH_FOREACH_END();

    array_init_size(return_value, stack.count);
    for (size_t i = 0; i < stack.count; i++) {
        add_next_index_str(return_value, zend_string_copy(stack.names[i]));
    }
    if (phpc_http_trace) fprintf(stderr, "phpc_http native %zu\n", stack.count);
}
