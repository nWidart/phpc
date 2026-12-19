---
title: Operate a web executable behind one proxy
---

Start with the [Docker starter](../docker-builds/) and its private network override. Expose only the proxy. The executable speaks cleartext HTTP/1.1 with one request per connection. Terminate TLS at the proxy, validate the public host there and restrict backend access to that proxy. Protect the backend connection separately if it crosses a trust boundary. Configure certificates, renewal, HTTPS redirects and secure session cookies for the public origin.

## Establish the public origin

Assign the proxy a stable private address. For example, if the application sees connections from a dedicated proxy at `172.30.0.2`, add this to its Compose service. Keep the listener settings in the starter environment so probes use the same address.

```yaml
command: ["--trusted-proxy", "172.30.0.2", "--workers", "2", "--queue", "4",
          "--queue-timeout-ms", "500", "--timeout-ms", "30000",
          "--drain-timeout-ms", "5000"]
stop_grace_period: 10s
```

Trust only the immediate TCP peer. Never trust a shared NAT gateway or an address other clients can acquire. One exact IPv4 or IPv6 address is supported. If the address changes, update the setting before routing requests. For more hops, have the last proxy authenticate its upstream and produce a single verified set of values.

For an Nginx HTTPS virtual host serving only `inbox.example`, overwrite all three fields. Reject other hosts in the virtual host configuration. Set an explicit public port on the forwarded host if it differs from 443.

```nginx
location / {
    proxy_pass http://app:8080;
    proxy_http_version 1.1;
    proxy_set_header Connection close;
    proxy_set_header Host app;
    proxy_set_header X-Forwarded-Host inbox.example;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_next_upstream off;
    client_max_body_size 8m;
    proxy_read_timeout 35s;
}
```

- From the trusted peer, missing, duplicate, malformed and comma-separated values get 400 before dispatch. Send one host, `http` or `https` and one numeric client IP. PHP sees the public `HTTP_HOST`, `SERVER_NAME`, `SERVER_PORT`, `REQUEST_SCHEME` and `REMOTE_ADDR`. HTTPS sets `HTTPS=on`. The client port is unknown (`REMOTE_PORT=0`). The server address stays local.
- By default and for all other peers, PHP uses Host, HTTP and the socket endpoints. Web executables remove `Forwarded`, `X-Forwarded-*` and `X-Real-IP` before PHP in both cases. This changes applications that previously read those headers directly. Configure the executable as the only forwarding interpreter. Check redirects, absolute links, client logging and cookie flags through the real TLS endpoint.

## Bound work and state

- Size CPU, memory, process and temporary storage limits for the application. Each worker runs one PHP request at a time with normal request startup and shutdown. Budget for each PHP heap, native allocations, up to 8 MiB decoded input per worker, socket buffers and tmpfs. Set PHP upload and POST limits consistently with the proxy. The HTTP head limit is 32 KiB and 100 fields. Dynamic output streams up to 64 MiB. Disable proxy buffering on routes that need prompt incremental output.
- The [connection deadline](../web-builds/#run-the-executable) includes queuing, upload and slow response writes. Bound client header and body timeouts, concurrent connections and request rates at the edge too. The supervisor accepts up to the larger of 64 and workers + queue + 1 connections. Further connections can wait in the OS backlog. The dynamic queue is FIFO. A full or expired queue returns 503 before dispatch.
- Use `--max-requests N` to replace each worker after N completed exchanges. The default has no count limit. Replacement temporarily reduces capacity and can make the pool unready. Allow for simultaneous replacements and the [restart delay](https://github.com/nWidart/phpc/blob/main/server/README.md#capacity-and-failure-behavior). Check the application's memory under sustained traffic before choosing a limit.
- Mount a writable, bounded temporary filesystem. Each worker has a private multipart directory under the system temporary directory. PHP cleans up normal requests. After cancellation the supervisor reaps the worker and removes that directory. A hard kill of the supervisor can bypass cleanup. Use ephemeral scratch space and keep persistent uploads elsewhere.
- Store sessions in a shared database or session service with expiry and appropriate locking. Use shared object or file storage for completed uploads, stable encryption keys and compatible session formats across replicas. The fixture's SQLite file and named volume cover one host. A replica-local volume cannot provide session continuity across hosts.

## Handle failure and roll back

Check `/app/site healthcheck` as the application user. Busy workers count as ready. Replacement fails readiness until the pool recovers. Also probe an application URL for its dependencies. Avoid restart loops on a single failed readiness check. Remove the replica from routing, send SIGTERM and allow longer than the drain deadline before forcing exit. Waiting requests receive 503. Active responses can finish until their own deadline or the drain deadline, whichever comes first.

Collect proxy status, request ID, elapsed time and upstream failures alongside container stdout and stderr. Exclude credentials, cookies, tokens, bodies and sensitive query strings. Alert on queue rejection, repeated worker retirement, memory pressure, OOM events and drain expiry. A 502, 504 or broken stream can follow a committed write. The supervisor never replays it. Disable automatic upstream retries and reconcile uncertain writes using application idempotency keys or a durable transaction record.

Keep the previous app digest, runtime configuration, key and a tested backup. Check schema compatibility in both directions. Drain the new version and restore the previous image and its matching flags on compatible state. Restore data separately if a migration prevents rollback. Check readiness, an existing session and an uploaded file before reopening traffic.

See the [deployment checks and coverage limits](https://github.com/nWidart/phpc/blob/main/tests/web_release/README.md#exercise-the-deployment-image) before relying on this setup.
