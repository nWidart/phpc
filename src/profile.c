// One trusted NTS CLI request. Resolve each observed op array once. The
// runtime cache slot is private to this extension, not an argument slot.
#include <php.h>
#include <Zend/zend_extensions.h>
#include <Zend/zend_observer.h>
#include <inttypes.h>
#include <unistd.h>

typedef struct {
    const char *file, *scope, *name;
    uint32_t line, calls;
} candidate;

#include "candidates.h"

static int slot;
static pid_t owner;
static bool overflow;

static void enter(zend_execute_data *frame) {
    candidate *entry = ZEND_OP_ARRAY_EXTENSION(&frame->func->op_array, slot);
    if (entry->calls == UINT32_MAX) overflow = true;
    else ++entry->calls;
}

static zend_observer_fcall_handlers observe(zend_execute_data *frame) {
    zend_function *f = frame->func;
    // First-class callables share the named function's runtime cache.
    // Anonymous closures have no match in the declaration table.
    if (f->type == ZEND_USER_FUNCTION && f->common.function_name) {
        const char *scope = f->common.scope ? ZSTR_VAL(f->common.scope->name) : "";
        for (candidate *c = candidates; c->file; ++c) {
            if (c->line == f->op_array.line_start &&
                !strcmp(c->name, ZSTR_VAL(f->common.function_name)) &&
                !strcmp(c->scope, scope) &&
                !strcmp(c->file, ZSTR_VAL(f->op_array.filename))) {
                ZEND_OP_ARRAY_EXTENSION(&f->op_array, slot) = c;
                return (zend_observer_fcall_handlers){enter, NULL};
            }
        }
    }
    return (zend_observer_fcall_handlers){NULL, NULL};
}

PHP_MINIT_FUNCTION(phpc_profile) {
    owner = getpid();
    slot = zend_get_op_array_extension_handle("phpc_profile");
    if (slot < 0) return FAILURE;
    zend_observer_fcall_register(observe);
    return SUCCESS;
}

PHP_RSHUTDOWN_FUNCTION(phpc_profile) {
    if (getpid() != owner || overflow) return SUCCESS;
    FILE *out = fopen(counts_path, "wb");
    if (out) {
        for (candidate *c = candidates; c->file; ++c) {
            fprintf(out, "%" PRIu32 "\n", c->calls);
        }
        fputs("done\n", out);
        fclose(out);
    }
    return SUCCESS;
}

zend_module_entry phpc_profile_module_entry = {
    STANDARD_MODULE_HEADER, "phpc_profile", NULL, PHP_MINIT(phpc_profile), NULL, NULL,
    PHP_RSHUTDOWN(phpc_profile), NULL, "1.0", STANDARD_MODULE_PROPERTIES
};
ZEND_GET_MODULE(phpc_profile)
