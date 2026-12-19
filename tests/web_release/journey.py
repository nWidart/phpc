"""One loopback HTTP contract for every deployment of the inbox fixtures."""
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
import re
from time import monotonic, sleep
from urllib.parse import urljoin


def request(port, path, jar, status=200, data=None, extra=None):
    headers = {"Cookie": "; ".join(f"{key}={value}" for key, value in jar.items())}
    if data:
        headers["Content-Type"] = "multipart/form-data; boundary=example"
    headers.update(extra or {})
    client = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        client.request("POST" if data else "GET", path, data, headers)
        res = client.getresponse()
        body = res.read()
        assert res.status == status, (path, status, res.status, body[:200])
        for cookie in res.headers.get_all("Set-Cookie", []):
            jar.update({k: v.value for k, v in SimpleCookie(cookie).items()})
        return res.headers, body
    finally:
        client.close()


def page(port, jar, version):
    # Docker can bind the host port before the listener starts.
    deadline = monotonic() + 30
    while True:
        try:
            headers, html = request(port, "/", jar)
            break
        except (ConnectionRefusedError, ConnectionResetError):
            if monotonic() >= deadline:
                raise
            sleep(.05)
    assert headers.get_content_type() == "text/html"
    assert f"<h1>Inbox {version}</h1>".encode() in html, html[:200]
    assert b'<form action="/save" method="post" enctype="multipart/form-data">' in html
    origin = f"http://127.0.0.1:{port}"
    for tag, attr, mime, marker in [
        ("link rel=\"stylesheet\"", "href", "text/css", b"--inbox"),
        ("script", "src", "javascript", b"inboxReady"),
    ]:
        link = re.search(fr'<{tag}[^>]* {attr}="([^"]+)"', html.decode())[1]
        url = urljoin(origin, link)
        assert url.startswith(origin + "/"), url
        headers, body = request(port, url[len(origin):], jar)
        assert mime in headers.get_content_type() and marker in body, (url, headers, body[:100])
    return re.search(rb'name="_token" value="([^"]+)"', html)[1].decode()


def multipart(token, name):
    return (
        f'--example\r\nContent-Disposition: form-data; name="_token"\r\n\r\n{token}\r\n'
        f'--example\r\nContent-Disposition: form-data; name="name"\r\n\r\n{name}\r\n'
        '--example\r\nContent-Disposition: form-data; name="file"; filename="note.txt"\r\n'
        f'Content-Type: text/plain\r\n\r\nhello {name}\r\n--example--\r\n'
    ).encode()


def submit(port, jar, token, name, status):
    headers, _ = request(port, "/save", jar, status, multipart(token, name))
    if status == 302:
        assert headers["Location"] in ("/result", f"http://127.0.0.1:{port}/result"), headers


def returning(port, clients):
    for name, jar in clients.items():
        headers, body = request(port, "/result", jar)
        assert headers.get_content_type() == "application/json"
        assert json.loads(body) == {"name": name, "file": f"hello {name}"}, body


def register(port, version="A"):
    clients = {f"Alice-{version}": {}, f"Bob-{version}": {}}
    alice, bob = clients.values()
    a, b = page(port, alice, version), page(port, bob, version)
    assert a != b
    request(port, "/missing", {}, 404)
    submit(port, bob, a, "Mallory", 419)
    assert json.loads(request(port, "/result", bob)[1]) == {"name": None, "file": None}
    for (name, jar), token in zip(clients.items(), (a, b)):
        submit(port, jar, token, name, 302)
    returning(port, clients)
    return clients
