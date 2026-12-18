// Diagnostic for the synchronous CLI fixtures. Only definition metadata and
// aggregate counters leave the process. Keep the keys in sync with observer.c.
#include <php.h>
#include <Zend/zend_hrtime.h>
#include <Zend/zend_observer.h>
#include <inttypes.h>

#if defined(ZTS) || !ZEND_HRTIME_AVAILABLE
#error "Timing requires NTS PHP and a monotonic clock"
#endif

typedef struct {
    uint64_t calls, inclusive_ns, self_ns;
    bool loop;
} totals;

typedef struct {
    zend_execute_data *frame;
    totals *row;
    uint64_t resumed, self_ns, children_ns;
} invocation;

static HashTable rows;
static invocation stack[1024];
static size_t depth;
static bool invalid;

// Static evidence only. A backward jump might be a goto and the path might
// never execute. FE_FETCH marks foreach even if the body always returns.
static bool has_loop(const zend_op_array *fn) {
    for (uint32_t i = 0; i < fn->last; ++i) {
        const zend_op *op = &fn->opcodes[i];
        switch (op->opcode) {
            case ZEND_FE_FETCH_R:
            case ZEND_FE_FETCH_RW:
                return true;
            case ZEND_JMP:
                if (OP_JMP_ADDR(op, op->op1) <= op) return true;
                break;
            case ZEND_JMPZ:
            case ZEND_JMPNZ:
                if (OP_JMP_ADDR(op, op->op2) <= op) return true;
                break;
        }
    }
    return false;
}

static bool valid_field(const zend_string *s) {
    return strcspn(ZSTR_VAL(s), "\t\r\n") == ZSTR_LEN(s);
}

static totals *definition(const zend_op_array *fn) {
    if (!valid_field(fn->filename) || !valid_field(fn->function_name)
        || (fn->scope && !valid_field(fn->scope->name))) return NULL;
    const char *name = (fn->fn_flags & ZEND_ACC_CLOSURE)
        ? "{closure}" : ZSTR_VAL(fn->function_name);
    zend_string *key = strpprintf(0, "%s\t%u\t%s%s%s",
        ZSTR_VAL(fn->filename), fn->line_start,
        fn->scope ? ZSTR_VAL(fn->scope->name) : "", fn->scope ? "::" : "", name);
    totals *row = zend_hash_find_ptr(&rows, key);
    if (!row) {
        totals initial = {.loop = has_loop(fn)};
        row = zend_hash_add_mem(&rows, key, &initial, sizeof(initial));
    } else if (fn->fn_flags & ZEND_ACC_CLOSURE) {
        // Distinct closures can share a scope and source line.
        row->loop = row->loop || has_loop(fn);
    }
    zend_string_release(key);
    return row;
}

// Pause the caller while we account for a child. Exclude our own lookup and
// accumulation work. Zend dispatch, internal calls and includes remain in self.
static void pause_frame(invocation *call) {
    uint64_t end = zend_hrtime();
    if (!call->resumed || end < call->resumed) {
        invalid = true;
        return;
    }
    call->self_ns += end - call->resumed;
}

static void begin_call(zend_execute_data *frame) {
    if (invalid) return;
    if (depth) pause_frame(&stack[depth - 1]);
    if (depth == sizeof(stack) / sizeof(*stack) || (frame->func->common.fn_flags & ZEND_ACC_GENERATOR)) {
        invalid = true;
        return;
    }
    totals *row = definition(&frame->func->op_array);
    if (!row) {
        invalid = true;
        return;
    }
    stack[depth++] = (invocation){.frame = frame, .row = row, .resumed = zend_hrtime()};
}

static void end_call(zend_execute_data *frame, zval *result) {
    (void) result;
    if (invalid) return;
    if (!depth || stack[depth - 1].frame != frame) {
        invalid = true;
        return;
    }
    invocation *call = &stack[--depth];
    pause_frame(call);
    uint64_t elapsed = call->self_ns + call->children_ns;
    call->row->calls++;
    call->row->inclusive_ns += elapsed;
    call->row->self_ns += call->self_ns;
    if (depth) {
        stack[depth - 1].children_ns += elapsed;
        stack[depth - 1].resumed = zend_hrtime();
    }
}

static zend_observer_fcall_handlers observe(zend_execute_data *frame) {
    const zend_function *fn = frame->func;
    if (fn->type != ZEND_USER_FUNCTION || !fn->common.function_name) {
        return (zend_observer_fcall_handlers){NULL, NULL};
    }
    return (zend_observer_fcall_handlers){begin_call, end_call};
}

static void switched(zend_fiber_context *from, zend_fiber_context *to) {
    (void) from;
    (void) to;
    invalid = true;
}

PHP_MINIT_FUNCTION(phpc_vendor_time) {
    (void) type;
    (void) module_number;
    zend_observer_fcall_register(observe);
    zend_observer_fiber_switch_register(switched);
    return SUCCESS;
}

PHP_RINIT_FUNCTION(phpc_vendor_time) {
    (void) type;
    (void) module_number;
    depth = 0;
    invalid = false;
    zend_hash_init(&rows, 128, NULL, NULL, 0);
    return SUCCESS;
}

PHP_RSHUTDOWN_FUNCTION(phpc_vendor_time) {
    (void) type;
    (void) module_number;
    invalid |= depth != 0;
    if (invalid) fprintf(stderr, "invalid or unsupported timing trace\n");
    zend_string *key;
    totals *row;
    ZEND_HASH_FOREACH_STR_KEY_PTR(&rows, key, row) {
        if (!invalid) {
            fprintf(stderr, "timing\t%s\t%" PRIu64 "\t%" PRIu64 "\t%" PRIu64 "\t%d\n",
                ZSTR_VAL(key), row->calls, row->inclusive_ns, row->self_ns, row->loop);
        }
        efree(row);
    } ZEND_HASH_FOREACH_END();
    zend_hash_destroy(&rows);
    invalid = true;
    return SUCCESS;
}

zend_module_entry phpc_vendor_time_module_entry = {
    STANDARD_MODULE_HEADER,
    "phpc_vendor_time", NULL, PHP_MINIT(phpc_vendor_time), NULL,
    PHP_RINIT(phpc_vendor_time), PHP_RSHUTDOWN(phpc_vendor_time), NULL,
    "1.0", STANDARD_MODULE_PROPERTIES
};
ZEND_GET_MODULE(phpc_vendor_time)
