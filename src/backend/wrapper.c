// A file in the bundle need not have run. Only bypass a user function
// whose first call after receiving its arguments is this build's wrapper.
// No autoloading, invocation, or caching of a missing binding.
static inline bool phpc_wrapper(zend_function *fn, const char *helper, size_t size) {
    if (!fn || fn->type != ZEND_USER_FUNCTION) return false;
    const zend_op_array *body = &fn->op_array;
    if (body->last <= body->num_args) return false;
    const zend_op *op = body->opcodes + body->num_args;
#if PHP_VERSION_ID >= 80400
    // Zend resolved the helper at compile time. Names compare case-insensitively.
    if (ZEND_OP_IS_FRAMELESS_ICALL(op->opcode)) {
        const zend_string *name = ZEND_FLF_FUNC(op)->common.function_name;
        return ZSTR_LEN(name) == size &&
               !zend_binary_strcasecmp(ZSTR_VAL(name), size, helper, size);
    }
#endif
    if (op->opcode != ZEND_INIT_FCALL || op->op2_type != IS_CONST) return false;
    const zval *target = RT_CONSTANT(op, op->op2);
    return Z_TYPE_P(target) == IS_STRING && Z_STRLEN_P(target) == size &&
           !memcmp(Z_STRVAL_P(target), helper, size);
}
