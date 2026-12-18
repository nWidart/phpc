#include <php.h>
#include <stdlib.h>
#if PHP_VERSION_ID >= 80400
#include <Zend/zend_lazy_objects.h>
#endif

static bool trace_enabled;
static bool has_intdiv;

// A file in the bundle need not have run. Only bypass a user function
// whose first call after receiving its arguments is this build's wrapper.
// No autoloading, invocation, or caching of a missing binding.
static inline bool phpc_wrapper(zend_function *fn, const char *helper, size_t size) {
    if (!fn || fn->type != ZEND_USER_FUNCTION) return false;
    const zend_op_array *body = &fn->op_array;
    if (body->last <= body->num_args) return false;
    const zend_op *op = body->opcodes + body->num_args;
    if (op->opcode != ZEND_INIT_FCALL || op->op2_type != IS_CONST) return false;
    const zval *target = RT_CONSTANT(op, op->op2);
    return Z_TYPE_P(target) == IS_STRING && Z_STRLEN_P(target) == size &&
           !memcmp(Z_STRVAL_P(target), helper, size);
}

static inline bool phpc_bound(const char *name, size_t length, const char *helper, size_t size) {
    return phpc_wrapper(zend_hash_str_find_ptr(EG(function_table), name, length), helper, size);
}

// Read the tables directly. Never trigger loading, linking or __callStatic.
static inline bool phpc_static_bound(zend_string *name, zend_string *method,
                                     const char *helper, size_t size) {
    zend_class_entry *ce = zend_hash_find_ptr(EG(class_table), name);
    if (!ce || ce->type != ZEND_USER_CLASS || !(ce->ce_flags & ZEND_ACC_LINKED) ||
        (ce->ce_flags & (ZEND_ACC_INTERFACE | ZEND_ACC_TRAIT | ZEND_ACC_ENUM)) ||
        !zend_string_equals_ci(ce->name, name)) return false;
    zend_function *fn = zend_hash_find_ptr(&ce->function_table, method);
    return fn && fn->common.scope == ce &&
           (fn->common.fn_flags & (ZEND_ACC_PPP_MASK | ZEND_ACC_STATIC | ZEND_ACC_ABSTRACT |
                                   ZEND_ACC_DEPRECATED)) == (ZEND_ACC_PUBLIC | ZEND_ACC_STATIC) &&
           zend_string_equals_ci(fn->common.function_name, method) &&
           phpc_wrapper(fn, helper, size);
}

static inline bool phpc_internal(const char *name, size_t length) {
    zend_function *fn = zend_hash_str_find_ptr(EG(function_table), name, length);
    return fn && fn->type == ZEND_INTERNAL_FUNCTION;
}

// Reading table entries directly avoids autoload, AST evaluation, visibility
// errors and deprecation callbacks before a possible replay.
static inline bool phpc_constant(zend_class_entry *ce, zend_string *name, zend_long *out) {
    if (!ZSTR_LEN(name)) return false;
    for (size_t i = 0; i < ZSTR_LEN(name); ++i) {
        unsigned char ch = ZSTR_VAL(name)[i];
        if (ch != '_' && !(ch >= 'A' && ch <= 'Z') && !(ch >= 'a' && ch <= 'z') &&
            !(i && ch >= '0' && ch <= '9')) return false;
    }
    if (ce) {
        zend_class_constant *c = zend_hash_find_ptr(&ce->constants_table, name);
        if (!c || !(ZEND_CLASS_CONST_FLAGS(c) & ZEND_ACC_PUBLIC) ||
            (ZEND_CLASS_CONST_FLAGS(c) & ZEND_ACC_DEPRECATED) ||
            Z_TYPE(c->value) != IS_LONG) return false;
        *out = Z_LVAL(c->value);
    } else {
        zend_constant *c = zend_hash_find_ptr(EG(zend_constants), name);
        if (!c || (ZEND_CONSTANT_FLAGS(c) & CONST_DEPRECATED) ||
            Z_TYPE(c->value) != IS_LONG) return false;
        *out = Z_LVAL(c->value);
    }
    return true;
}

// C integer division truncates toward zero. Leave both exceptional cases
// and installations with the builtin disabled to PHP.
static inline bool phpc_divide(zend_long a, zend_long b, zend_long *out) {
    if (!has_intdiv || b == 0 || (a == ZEND_LONG_MIN && b == -1)) {
        return false;
    }
    *out = a / b;
    return true;
}

// Read only the existing dynamic properties of an ordinary stdClass. No
// property handlers, initialization, or conversion may run before replay.
static inline const HashTable *phpc_properties(zval *row) {
    if (Z_TYPE_P(row) != IS_OBJECT ||
        Z_OBJCE_P(row) != zend_standard_class_def ||
        Z_OBJ_HT_P(row) != zend_get_std_object_handlers()) {
        return NULL;
    }
#if PHP_VERSION_ID >= 80400
    if (zend_object_is_lazy(Z_OBJ_P(row))) {
        return NULL;
    }
#endif
    return Z_OBJ_P(row)->properties;
}

// A child may redeclare a public or protected table in the same slot.
// Never apply that relaxation when a method body was inlined.
static inline zend_object *phpc_receiver(zend_execute_data *helper, zend_string *expected,
                                          bool allow_child) {
    zend_execute_data *caller = helper->prev_execute_data;
    if (!caller || !caller->func || caller->func->type != ZEND_USER_FUNCTION ||
        Z_TYPE(caller->This) != IS_OBJECT) return NULL;
    zend_object *obj = Z_OBJ(caller->This);
    zend_class_entry *scope = caller->func->common.scope;
    if (!scope || obj->handlers != zend_get_std_object_handlers() ||
        !zend_string_equals(scope->name, expected) ||
        (scope != obj->ce && (!allow_child || !instanceof_function(obj->ce, scope)))) return NULL;
#if PHP_VERSION_ID >= 80400
    if (zend_object_is_lazy(obj)) return NULL;
#endif
    return obj;
}

// Resolve both declarations without invoking hooks or __get. Require the
// slot visible to the original method to agree with the live object layout.
static inline bool phpc_plain_slot(zend_property_info *info, uint32_t type) {
    if (!info || (info->flags & ZEND_ACC_STATIC) ||
        ZEND_TYPE_FULL_MASK(info->type) != type) return false;
#if PHP_VERSION_ID >= 80400
    if (info->hooks || (info->flags & ZEND_ACC_VIRTUAL)) return false;
#endif
    return true;
}

static inline zval *phpc_slot(zend_object *obj, zend_class_entry *scope,
                              zend_string *name, uint32_t type) {
    zend_property_info *info = zend_hash_find_ptr(&scope->properties_info, name);
    if (!phpc_plain_slot(info, type) || info->ce != scope) return NULL;
    if (obj->ce != scope) {
        zend_property_info *live = zend_hash_find_ptr(&obj->ce->properties_info, name);
        if (!phpc_plain_slot(live, type) || info->offset != live->offset ||
            ((info->flags | live->flags) & ZEND_ACC_PRIVATE)) return NULL;
    }
    return OBJ_PROP(obj, info->offset);
}


// Keep immutable key strings for the module lifetime. Zend still does the
// full lookup and key comparison, regardless of row layout or key order.
static const char *const phpc_names[] = {
    /* field names */
    NULL
};
static zend_string *phpc_keys[sizeof(phpc_names) / sizeof(*phpc_names)];

#ifdef PHPC_EMBEDDED
#include <Zend/zend_extensions.h>
extern zend_extension zend_extension_entry;
#endif

PHP_MINIT_FUNCTION(phpc)
{
#ifdef PHPC_EMBEDDED
    zend_register_extension(&zend_extension_entry, NULL);
#endif
    for (size_t i = 0; phpc_names[i]; ++i) {
        phpc_keys[i] = zend_string_init(phpc_names[i], strlen(phpc_names[i]), true);
        zend_string_hash_val(phpc_keys[i]);
    }
    return SUCCESS;
}

PHP_MSHUTDOWN_FUNCTION(phpc)
{
    for (size_t i = 0; phpc_names[i]; ++i) {
        zend_string_release(phpc_keys[i]);
    }
    return SUCCESS;
}

/* json reader */
/* kernels */
/* vm loader */

static const zend_function_entry functions[] = {
    /* entries */
    PHP_FE_END
};

#ifdef PHPC_RUN_SOURCE
static zend_op_array *(*previous_compile_file)(zend_file_handle *, int);

static zend_op_array *phpc_compile_file(zend_file_handle *file, int type)
{
    if (!file->primary_script) {
        return previous_compile_file(file, type);
    }
    zend_compile_file = previous_compile_file;
    if (file->buf != NULL) {
        // Leave an already buffered entry to its original compiler.
        return previous_compile_file(file, type);
    }

    // Keep the CLI handle's filename, opened_path and include-once identity.
    // Transfer only the scanner buffer, including Zend's required read-ahead.
    zend_file_handle snapshot;
    zend_stream_init_filename(&snapshot, PHPC_RUN_SOURCE);
    char *buf;
    size_t len;
    if (zend_stream_fixup(&snapshot, &buf, &len) == FAILURE) {
        zend_destroy_file_handle(&snapshot);
        zend_error(E_ERROR, "phpc: failed to load rewritten entry script");
        return NULL;
    }
    file->buf = buf;
    file->len = len;
    snapshot.buf = NULL;
    zend_destroy_file_handle(&snapshot);
    return previous_compile_file(file, type);
}

#endif

PHP_RINIT_FUNCTION(phpc)
{
    // PHP can continue after a startup warning about a missing shared module.
    zval *required = cfg_get_entry(ZEND_STRL("phpc.required"));
    if (required && Z_TYPE_P(required) == IS_ARRAY) {
        zend_string *name;
        ZEND_HASH_FOREACH_STR_KEY(Z_ARRVAL_P(required), name) {
            if (name && !zend_hash_exists(&module_registry, name)) {
                zend_error(E_ERROR, "phpc: required PHP extension unavailable: %s", ZSTR_VAL(name));
            }
        } ZEND_HASH_FOREACH_END();
    }
    /* vm startup */
    /* json startup */
    /* envelope startup */
    /* wire startup */
    /* http startup */
    trace_enabled = getenv("PHPC_TRACE") != NULL;
    zend_function *divide = zend_hash_str_find_ptr(EG(function_table), ZEND_STRL("intdiv"));
    has_intdiv = divide && divide->type == ZEND_INTERNAL_FUNCTION;
#ifdef PHPC_RUN_SOURCE
    previous_compile_file = zend_compile_file;
    zend_compile_file = phpc_compile_file;
#endif
    return SUCCESS;
}

zend_module_entry phpc_module_entry = {
    STANDARD_MODULE_HEADER,
    "phpc", functions,
    PHP_MINIT(phpc), PHP_MSHUTDOWN(phpc), PHP_RINIT(phpc),
#ifdef PHPC_VM_LOADER
    PHP_RSHUTDOWN(phpc_vm),
#else
    NULL,
#endif
    NULL,
    "0.1.0", STANDARD_MODULE_PROPERTIES
};

ZEND_GET_MODULE(phpc)
