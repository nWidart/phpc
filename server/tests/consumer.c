/* A minimal external consumer of the installed C ABI. EOF requests shutdown. */
#include "phpc_server.h"

#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    if (argc != 7) return 2;
    phpc_server_config_v1 config = {
        .worker_path = argv[1],
        .address = *argv[2] ? argv[2] : NULL,
        .port = (uint16_t)strtoul(argv[3], NULL, 10),
        .timeout_ms = (uint32_t)strtoul(argv[4], NULL, 10),
        .request_bytes = strtoull(argv[5], NULL, 10),
        .response_bytes = strtoull(argv[6], NULL, 10),
    };
    phpc_server_v1 *server = NULL;
    char error[256] = {0};
    int port = phpc_server_start_v1(&config, &server, error, sizeof error);
    if (port < 0) {
        fprintf(stderr, "%s\n", error);
        return server || !*error ? 2 : 1;
    }
    if (!server || !port) return 2;
    printf("%d\n", port);
    fflush(stdout);
    (void)getchar();
    phpc_server_stop_v1(server);
    return 0;
}
