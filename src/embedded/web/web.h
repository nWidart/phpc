#ifndef PHPC_WEB_H
#define PHPC_WEB_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Borrowed, NUL-terminated HTTP metadata and a binary body. The host supplies
// a raw target (including ?query), protocol such as HTTP/1.1 and validated
// fields with transport framing removed. Keep inputs alive until complete()
// or worker failure. All pointers are required except an empty body or list.
typedef struct { const char *name, *value; } phpc_header;
typedef struct { const char *address; uint16_t port; } phpc_endpoint;
typedef struct {
    const char *method, *target, *protocol, *scheme, *server_name;
    phpc_endpoint server, peer;
    const phpc_header *headers;
    size_t header_count;
    const unsigned char *body;
    size_t body_size;
} phpc_request;

// After ready(), next() returns 1 for a request, 0 to stop, -1 on failure.
// Deliver status, ordered header pairs, body chunks, then complete after PHP
// shutdown. Each response slice is borrowed for one callback only. Callbacks
// must return normally and must not re-enter PHP. False stops the worker.
typedef struct {
    bool (*ready)(void *);
    int (*next)(void *, phpc_request *);
    bool (*status)(void *, int);
    bool (*header)(void *, const char *, size_t, const char *, size_t);
    bool (*chunk)(void *, const char *, size_t);
    bool (*complete)(void *, int exit_status);
} phpc_callbacks;

// One invocation per dedicated NTS worker process. Exit with the result.
// An unrecoverable PHP startup or shutdown bailout terminates the worker.
int phpc_web_run(const char *executable, const phpc_callbacks *callbacks, void *host);
#endif
