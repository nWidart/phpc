#ifndef PHPC_SERVER_H
#define PHPC_SERVER_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct phpc_server_v1 phpc_server_v1;

/* Zero-initialize, then set worker_path. Strings are borrowed during start. */
typedef struct {
    const char *worker_path; /* executable invoked with --phpc-worker */
    const char *address;     /* numeric IP, NULL selects 127.0.0.1 */
    uint16_t port;           /* 0 requests an ephemeral port */
    uint32_t timeout_ms;     /* 0 selects 30 seconds */
    uint64_t request_bytes;  /* 0 selects 8 MiB */
    uint64_t response_bytes; /* 0 selects 64 MiB */
} phpc_server_config_v1;

/* Returns the bound port once ready, or -1 with *out NULL. Optional error
 * buffer receives a NUL-terminated diagnostic on failure. */
int32_t phpc_server_start_v1(const phpc_server_config_v1 *config,
                             phpc_server_v1 **out, char *error, size_t capacity);

/* Call once per successful start. Cancels connections and reaps the worker. */
void phpc_server_stop_v1(phpc_server_v1 *server);

#ifdef __cplusplus
}
#endif
#endif
