"""Compare a relocated embedded web app with the SDK's stock CLI server."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
PHPC = Path(sys.argv.pop(1)).resolve()
SDK = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve()
ENV = dict(os.environ, PATH=f"{SDK}/bin:{os.environ['PATH']}", COMPOSER_DISABLE_NETWORK="1",
           COMPOSER_ALLOW_SUPERUSER="1")
DEPLOY = {"PATH": "", "PHPC_TRACE": "1", "PHPC_VM_TRACE": "1"}


def port_of(stream):
    if not select.select([stream], [], [], 30)[0]:
        raise AssertionError("no readiness message")
    line = stream.readline()
    match = re.search(rb"http://127\.0\.0\.1:(\d+)", line)
    if not match:
        raise AssertionError(f"server failed to start: {line!r}")
    return int(match[1])


def request(port, method, target, data=None, headers=None):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        client.request(method, target, data, headers or {})
        response = client.getresponse()
        fields = {k: response.headers.get_all(k) for k in (
            "Content-Type", "Allow", "Location", "Set-Cookie", "X-List", "X-App")}
        return (response.status, fields, response.read()), response.getheader("X-Worker")
    finally:
        client.close()


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "PHPC_SERVER_LIB" not in ENV:
            # Exercise this checkout's archive even with an older CLI-only SDK.
            result = subprocess.check_output([
                "cargo", "build", "--locked", "--message-format=json",
                "--manifest-path", str(HERE.parents[2] / "server/Cargo.toml")])
            archive, = [path for line in result.splitlines()
                        for path in json.loads(line).get("filenames", [])
                        if path.endswith("/libphpc_server_v1.a")]
            ENV["PHPC_SERVER_LIB"] = archive

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.app = self.root / "source"
        self.app.mkdir()
        self.live = self.root / "empty runtime"
        self.live.mkdir()
        self.site = self.live / "moved site"

    def deploy(self, *args):
        subprocess.run([PHPC, "build", "--web", *args, "-o", "../site"],
                       env=ENV, cwd=self.app, check=True, timeout=90)
        (self.root / "site").rename(self.site)
        shutil.rmtree(self.app)
        self.assertEqual(list(self.live.iterdir()), [self.site])

    def start(self, *args, **env):
        self.log = self.live / "stderr"
        with self.log.open("wb") as log:
            self.server = subprocess.Popen([self.site, *args], env=dict(DEPLOY, **env),
                                           cwd=self.live, stdout=subprocess.PIPE, stderr=log)
        self.addCleanup(self.stop)
        return port_of(self.server.stdout)

    def stop(self):
        if self.server.poll() is None:
            self.server.terminate()
            try:
                self.assertEqual(self.server.wait(5), 0)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait()
                raise
        self.server.stdout.close()

    def install_autoloader(self):
        (self.app / "src").mkdir()
        (self.app / "src/Greeting.php").write_text(
            r'<?php namespace Example; class Greeting { static function text() { return "loaded"; }}')
        (self.app / "composer.json").write_text(json.dumps({
            "name": "example/web", "autoload": {"psr-4": {"Example\\": "src/"}}}))
        subprocess.run(["composer", "dump-autoload", "--no-scripts", "--no-plugins", "--no-dev"],
                       env=dict(ENV, COMPOSER_HOME=str(self.root / "home")), cwd=self.app, check=True)

    def check_asset(self, port, target, mime, content):
        for method in ("GET", "HEAD"):
            client = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                client.request(method, target)
                response = client.getresponse()
                self.assertEqual(response.status, 200, (method, target))
                self.assertIsNone(response.getheader("X-Worker"))
                self.assertEqual(response.getheader("Content-Type"), mime)
                self.assertEqual(response.getheader("Content-Length"), str(len(content)))
                self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
                self.assertEqual(response.read(), content if method == "GET" else b"")
            finally:
                client.close()

    def test_public_assets(self):
        public = self.app / "public"
        public.mkdir()
        shutil.copy(HERE / "assets.php", public / "index.php")
        self.install_autoloader()
        files = {
            "app.css": ("text/css", b".here { color: green }"),
            "build/assets/app-B7f5a.js": ("text/javascript", b"console.log('served');"),
            "build/images/mark blue.png": ("image/png", bytes(range(256)) * 300),
            "empty.svg": ("image/svg+xml", b""),
        }
        for name, (_, data) in files.items():
            (public / name).parent.mkdir(parents=True, exist_ok=True)
            (public / name).write_bytes(data)
        (public / "build/manifest.json").write_text('{"main":{"file":"assets/app-B7f5a.js"}}')
        (public / "build/.vite").mkdir()
        (public / "build/.vite/manifest.json").write_text('{"icon":{"file":"images/mark blue.png"}}')
        # A second PHP module in the same directory must never become a URL target.
        (public / "other.php").write_text("<?php echo 'wrong entry';")
        private = [
            ".env", ".git/config.js", ".hidden.css", "auth.json", "credentials.js", "key.pem",
            "storage/app.css", "uploads/avatar.jpg", "vendor/package/file.js", "app.js.map",
            "original.php.js", "source.phtml", "hot", "dev.js%2Fapp.css",
        ]
        for name in private:
            (public / name).parent.mkdir(parents=True, exist_ok=True)
            (public / name).write_bytes(b"excluded-from-web-binary")
        (self.app / "outside.css").write_bytes(b"excluded-from-web-binary")
        (public / "escape.css").symlink_to("../outside.css")
        (public / "linked").symlink_to("..", target_is_directory=True)
        self.deploy("--auto-extensions")
        self.assertNotIn(b"excluded-from-web-binary", self.site.read_bytes())
        (self.live / "app.css").write_text("wrong bytes")
        (self.live / "missing.js").write_text("never serve cwd")
        port = self.start("--port", "0", "--workers", "1", "--queue", "0")
        for name, (mime, data) in files.items():
            self.check_asset(port, "/" + name.replace(" ", "%20") + "?v=1&x=%2F", mime, data)
        oversized = {"Content-Length": str(8 * 1024 * 1024 + 1)}
        self.assertEqual(request(port, "GET", "/app.css", headers=oversized)[0][0], 413)
        self.assertFalse((self.live / "dispatch").exists())
        self.assertNotIn("phpc_vm ", self.log.read_text())
        result, pid = request(port, "GET", "/report.v2")
        self.assertIsNotNone(pid)
        self.assertEqual((result[0], result[2]), (200, b"assets/app-B7f5a.js images/mark blue.png"))
        self.assertEqual((self.live / "dispatch").read_bytes(), b"x")
        # Prove a static hit never reserves a worker, even with PHP blocked.
        busy = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            busy.request("GET", "/hold")
            response = busy.getresponse()
            self.assertEqual(response.read(4), b"busy")
            self.assertEqual(request(port, "GET", "/report.v2")[0][0], 503)
            self.check_asset(port, "/app.css", *files["app.css"])
            self.assertEqual((self.live / "dispatch").read_bytes(), b"xx")
            (self.live / "release").touch()
            self.assertEqual(response.read(), b"done")
        finally:
            busy.close()
        result, same = request(port, "POST", "/app.css", b"data")
        self.assertEqual((same, result[2]), (pid, b"dynamic POST"))
        for name in private + [
            "missing.js", "escape.css", "linked/outside.css", "other.php", "index.php",
            "build/manifest.json", "build/.vite/manifest.json", "composer.json",
            "__phpc__/public/app.css", "public/app.css", "build/../app.css", "%2e%2e/app.css",
            "build%2Fassets/app-B7f5a.js", "build%5cassets/app-B7f5a.js", "build//assets/app-B7f5a.js",
            "build/%2e%2e/app.css", "build%252fassets/app-B7f5a.js", "%2ehidden.css",
        ]:
            result, same = request(port, "GET", "/" + name)
            self.assertEqual((result[0], result[2], same), (404, b"missing from front controller", pid), name)

    def test_plain(self):
        (self.app / "index.php").write_text('<?php echo "plain ", $_SERVER["REQUEST_URI"];')
        (self.app / "plain.css").write_bytes(b"body{}")
        missing = subprocess.run([PHPC, "build", "--web", "-o", "site"], cwd=self.app,
                                 env=dict(ENV, PHPC_SERVER_LIB=str(self.root / "absent.a")),
                                 capture_output=True, timeout=10)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn(b"PHPC_SERVER_LIB", missing.stderr)
        self.assertFalse((self.app / "site").exists())
        self.deploy()
        port = self.start("--host", "127.0.0.1", "--port", "0", PHPC_HOST="bad", PORT="bad")
        self.check_asset(port, "/plain.css", "text/css", b"body{}")
        self.assertEqual(request(port, "GET", "/hello?a=2")[0][2], b"plain /hello?a=2")
        self.assertNotIn("phpc_native", self.log.read_text())
        for args, message in [(["--port", str(port)], b"bind"),
                              (["--port", "65536"], b"port"),
                              (["--phpc-worker"], b"inherited worker socket")]:
            result = subprocess.run([self.site, *args], cwd=self.live, env=DEPLOY,
                                    capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
            self.assertIn(message, result.stderr)

    def test_refuse_unsafe_public_inputs(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "index.php").write_text("<?php echo 'outside';")
        public = self.app / "public"
        public.symlink_to(outside, target_is_directory=True)

        def rejected(reason):
            result = subprocess.run([PHPC, "build", "--web", "-o", "site"], cwd=self.app,
                                    env=ENV, capture_output=True, timeout=90)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(reason, result.stderr)
            self.assertFalse((self.app / "site").exists())

        rejected(b"symlink")
        public.unlink()
        public.mkdir()
        entry = public / "index.php"
        entry.symlink_to(outside / "index.php")
        rejected(b"symlink")
        entry.unlink()
        entry.write_text("<?php echo 'inside';")
        (public / "styles.css").write_text("body {} <?php echo 'source';")
        rejected(b"PHP tag in web asset")

    def test_pool(self):
        (self.app / "index.php").write_text("""<?php
            header('X-Worker: '.getmypid());
            if ($_SERVER['REQUEST_URI'] === '/slow') {
                file_put_contents('busy', (string)getmypid());
                while (!file_exists('release')) usleep(10000);
            }
            echo $_SERVER['REQUEST_URI'];
        """)
        self.deploy("--auto-extensions")
        port = self.start("--workers", "2", "--queue", "0", PORT="0", PHPC_WORKERS="bad")
        with ThreadPoolExecutor(max_workers=1) as executor:
            slow = executor.submit(request, port, "GET", "/slow")
            try:
                busy = self.live / "busy"
                deadline = time.monotonic() + 5
                while not busy.exists() and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(busy.exists())
                subprocess.run([self.site, "healthcheck", "--port", str(port)],
                               cwd=self.live, env=DEPLOY, timeout=5, check=True)
                fast, other = request(port, "GET", "/healthcheck")
                self.assertEqual(fast[2], b"/healthcheck")
                self.assertIsNotNone(other)
                self.assertFalse(slow.done())
            finally:
                (self.live / "release").touch()
            actual, pid = slow.result()
            self.assertEqual(actual[2], b"/slow")
            self.assertEqual(pid, busy.read_text())
            self.assertNotEqual(pid, other)
        self.stop()
        for worker in (pid, other):
            with self.assertRaises(ProcessLookupError):
                os.kill(int(worker), 0)

    def test_worker_failure_before_readiness(self):
        (self.app / "front.php").write_text("<?php echo 'must never execute';")
        (self.app / "unused.php").write_text("<?php echo 'unused-web-image-marker';")
        (self.app / "layout.css").write_text("/* unused-css-marker */")
        self.deploy("--raw-modules", "front.php", "unused.php")
        # The worker must verify both ranges before publishing the bound port.
        original = self.site.read_bytes()
        for marker in (b"unused-web-image-marker", b"unused-css-marker"):
            with self.subTest(marker=marker):
                self.check_corrupt_image(bytearray(original), marker)

    def check_corrupt_image(self, data, marker):
        data[data.index(marker)] ^= 1
        self.site.write_bytes(data)
        if sys.platform == "darwin":
            subprocess.run(["codesign", "--force", "-s", "-", self.site], check=True)
        result = subprocess.run([self.site, "--port", "0"], cwd=self.live, env=DEPLOY,
                                capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"invalid embedded VM images", result.stderr)
        self.assertIn(b"start worker", result.stderr)

    def test_composer(self):
        public = self.app / "public"
        public.mkdir()
        shutil.copy(HERE / "front.php", public / "index.php")
        self.install_autoloader()
        cases = [
            ("GET", "/native"), ("GET", "/overflow"), ("GET", "/exit"), ("GET", "/native"),
            ("GET", "/error"), ("GET", "/"), ("GET", "/index.php"), ("GET", "/index.php/"),
            ("GET", "/index.php/a%20b/c%2Fd?x=1&x=2&q=a%2Bb"),
            ("GET", "/a/../b//plus+sign/"), ("GET", "/hello.json?"),
            ("POST", "/form?a=3", b"v%5B%5D=one&v%5B%5D=two+words",
             {"Content-Type": "application/x-www-form-urlencoded", "Cookie": "client=A"}),
            ("POST", "/json", b'{"value":12}', {"Content-Type": "application/json"}),
            ("GET", "/cookies", None, {"Cookie": "one=x%20y; two=b"}),
            ("GET", "/redirect"), ("HEAD", "/cookies"), ("GET", "/missing"),
            ("DELETE", "/method"), ("PUT", "/binary", bytes(range(256)) * 1025),
        ]
        # Only the reference uses php -S. Capture before removing all source,
        # Composer metadata, autoloaders and application classes.
        with subprocess.Popen([SDK / "bin/php", "-n", "-d", "display_errors=0",
                               "-S", "127.0.0.1:0", "-t", public, public / "index.php"],
                              cwd=self.app, stderr=subprocess.PIPE) as stock:
            try:
                port = port_of(stock.stderr)
                expected = [request(port, *case)[0] for case in cases]
            finally:
                stock.terminate()
        self.assertEqual(expected[0][2], b"42")
        self.assertIn(b"float returned", expected[1][2])
        self.assertEqual(expected[2][2], b"done")
        self.assertEqual(expected[4][0], 500)
        self.deploy("--auto-extensions")
        port = self.start(PORT="0", PHPC_WORKERS="1")
        pids = set()
        for case, reference in zip(cases, expected):
            actual, pid = request(port, *case)
            self.assertEqual(actual, reference, case[:2])
            self.assertEqual(actual[1]["X-App"], ["loaded"])
            self.assertIsNotNone(pid)
            pids.add(pid)
        pid, = pids
        self.assertNotEqual(int(pid), self.server.pid)
        trace = self.log.read_text()
        self.assertEqual([s for s in trace.splitlines() if s.startswith("phpc_native_")],
                         ["phpc_native_0 native", "phpc_native_0 fallback", "phpc_native_0 native"])
        self.assertIn("worker exception", trace)
        self.assertEqual(request(port, "POST", "/crash")[0][0], 502)
        actual, replacement = request(port, "GET", "/native")
        self.assertEqual(actual, expected[0])
        self.assertNotEqual(replacement, pid)
        self.assertEqual((self.live / "effects").read_text(), "once")
        self.stop()
        with self.assertRaises(ProcessLookupError):
            os.kill(int(replacement), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
