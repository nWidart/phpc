// The Rust archive owns the listener, re-exec and private worker protocol.
// Pass the linked SAPI explicitly so the archive also works without PHP.
#include "web.h"
#include <signal.h>
#include "integrity.h"

extern const unsigned char phpc_images[];
extern int phpc_site_main_v2(int, char **, int (*)(const char *, const phpc_callbacks *, void *),
                             const unsigned char *, size_t);

int main(int argc, char **argv)
{
    signal(SIGPIPE, SIG_IGN);
    return phpc_site_main_v2(argc, argv, phpc_web_run, phpc_images + IMAGE_SIZE, PUBLIC_SIZE);
}
