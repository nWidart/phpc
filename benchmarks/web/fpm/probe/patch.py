"""Build disposable server variants inside the benchmark image."""
from pathlib import Path
import shutil
import subprocess


def change(path, old, new):
    text = path.read_text()
    assert text.count(old) == 1, (path, old)
    path.write_text(text.replace(old, new))


def build(name):
    subprocess.run(["cargo", "build", "--release", "--locked", "--offline"], check=True)
    shutil.copy("target/release/libphpc_server_v1.a", f"/{name}.a")


def join_frames(path, socket, prefix, suffix):
    # Preserve the frame bytes, write_all semantics and all streaming boundaries.
    first = f"{socket}.write_all(&{prefix}frame(id, kind, data.len())?){suffix}?;"
    change(path, first, f"""let head = {prefix}frame(id, kind, data.len())?;
    if !data.is_empty() && data.len() <= 1024 {{
        let mut buf = [0; 14 + 1024];
        buf[..14].copy_from_slice(&head);
        buf[14..14 + data.len()].copy_from_slice(data);
        return {socket}.write_all(&buf[..14 + data.len()]){suffix};
    }}
    {socket}.write_all(&head){suffix}?;""")


def instrument():
    lib = Path("src/lib.rs")
    lib.write_text(lib.read_text() + """
unsafe extern "C" { fn probe_stamp(stage: u32); }
fn stamp(stage: u32) {
    // The test executable links probe.c and runs one client and one worker.
    unsafe { probe_stamp(stage); }
}
""")
    http = Path("src/http.rs")
    change(http, 'worker.send(REQUEST, &metadata)', 'crate::stamp(0); worker.send(REQUEST, &metadata)')
    change(bridge, 'unsafe { request.write(input) }', 'crate::stamp(1); unsafe { request.write(input) }')
    change(bridge, 'self.head[2..4]', 'crate::stamp(2); self.head[2..4]')
    change(http, 'let suppressed = head_only', 'crate::stamp(3); let suppressed = head_only')
    change(bridge, 'host.send_head().is_ok() && send(', 'crate::stamp(4); host.send_head().is_ok() && send(')
    worker = Path("src/worker.rs")
    change(worker, 'self.lease.complete(self.worker);', 'crate::stamp(5); self.lease.complete(self.worker);')


bridge = Path("src/site/bridge.rs")
initial = {path: path.read_text() for path in Path("src").rglob("*.rs")}
instrument()
build("timed")
for path, text in initial.items():
    path.write_text(text)
join_frames(bridge, "socket", "protocol::", "")
join_frames(Path("src/protocol.rs"), "stream", "", ".await")
build("joined")
instrument()
build("timed-joined")
