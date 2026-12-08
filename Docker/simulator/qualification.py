"""Smoke test for the dedicated PyNab lab. Run inside the lab container."""
import argparse
import hashlib
import json
import re
import secrets
import socket
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import build_opener, ProxyHandler


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def native(packet):
    with socket.create_connection(("127.0.0.1", 10543), timeout=5) as conn:
        with conn.makefile("rb") as stream:
            first = json.loads(stream.readline())
            require(first.get("type") == "state", first)
            conn.sendall(json.dumps(packet).encode() + b"\r\n")
            for line in stream:
                response = json.loads(line)
                if response.get("request_id") == packet["request_id"]:
                    return response
    raise RuntimeError("Nabd closed before responding")


def wait_ready(web_port):
    opener = build_opener(ProxyHandler({}))
    for _ in range(90):
        try:
            with socket.create_connection(("127.0.0.1", 10543), timeout=1) as conn:
                require(b'"state"' in conn.makefile("rb").readline(), "No Nabd state")
            with opener.open(f"http://127.0.0.1:{web_port}/", timeout=2) as page:
                require(page.status == 200 and b"Nabaztag" in page.read(), "No NabWeb homepage")
            print("NabWeb / HTTP 200", flush=True)
            return opener
        except OSError:
            time.sleep(1)
    raise RuntimeError("Nabd or NabWeb did not become ready")


def adapter(script, request, report=True):
    result = subprocess.run(
        [sys.executable, script], input=json.dumps(request) + "\n",
        capture_output=True, text=True, timeout=30, check=True,
    )
    reply = json.loads(result.stdout)
    if report:
        print(request["operation"], json.dumps(reply), flush=True)
    return reply


def wait_idle(script):
    deadline = time.monotonic() + 30
    expected = {"status": "ok", "state": "idle"}
    while time.monotonic() < deadline:
        reply = adapter(script, {"operation": "state"}, report=False)
        if reply == expected:
            print("state", json.dumps(reply), flush=True)
            return
        time.sleep(0.3)
    raise RuntimeError(f"Nabd did not become idle: {reply}")


def ascii_capture(conn):
    data = b""
    deadline = time.monotonic() + 0.6
    while time.monotonic() < deadline:
        conn.settimeout(max(0.01, deadline - time.monotonic()))
        try:
            chunk = conn.recv(65536)
            require(chunk, "NabIOVirtual closed the ASCII port")
            data += chunk
        except socket.timeout:
            break
    return data


def choreography(script, request, seen):
    wait_idle(script)
    with socket.create_connection(("127.0.0.1", 10544), timeout=5) as conn:
        initial = ascii_capture(conn)
        require(b"\x1b[2J\x1b[H" in initial and "▊".encode() in initial,
                "No ANSI rabbit on port 10544")
        reply = adapter(script, request)
        require(reply.get("status") == "completed" and
                reply.get("request_id", "").startswith("enki-"), reply)
        frames = ascii_capture(conn)
        require(seen(frames), f"No expected ASCII frame for {request['operation']}")
    print(f"ASCII {request['operation']} observed", flush=True)
    return reply


def ordered_red_green(data):
    red = False
    for frame in data.split(b"\x1b[2J\x1b[H"):
        if frame.count(b"\x1b[41m") >= 7:
            red = True
        if red and frame.count(b"\x1b[42m") >= 7:
            return True
    return False

def verified_audio(script, fixture):
    spool = Path("/dev/shm/enki-audio")
    config = Path("/opt/enki-adapter/audio-origin")
    payload = Path(fixture).read_bytes()
    require(0 < len(payload) <= 2 * 1024 * 1024, "Invalid MP3 fixture size")
    token = secrets.token_urlsafe(32)
    route = f"/audio/{token}.mp3"

    class AudioHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != route:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt, *args):
            pass

    address = socket.gethostbyname(socket.gethostname())
    with ThreadingHTTPServer((address, 0), AudioHandler) as server:
        spool.mkdir(mode=0o700)
        try:
            with config.open("x", encoding="ascii") as output:
                output.write(f"http://{address}:{server.server_port}\n")
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                wait_idle(script)
                request = {"operation": "verified_audio", "token": token,
                           "duration": 3, "size": len(payload),
                           "sha256": hashlib.sha256(payload).hexdigest()}
                bad = dict(request, sha256="0" * 64)
                require(adapter(script, bad) ==
                        {"status": "rejected", "error": "audio_preparation_failed"},
                        "Wrong SHA-256 accepted")
                require(not any(spool.iterdir()), "Rejected audio left a spool file")
                reply = choreography(
                    script, request,
                    lambda frames: "🔊 /dev/shm/enki-audio/enki-".encode() in frames,
                )
                require(reply.get("audio_verified") is True, reply)
                require(not any(spool.iterdir()), "Completed audio left a spool file")
            finally:
                server.shutdown()
                worker.join()
                config.unlink()
        finally:
            if not any(spool.iterdir()):
                spool.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter")
    parser.add_argument("--web-port", type=int, default=8000)
    parser.add_argument("--skip-linux-gestalt", action="store_true")
    parser.add_argument("--verified-audio", metavar="MP3", help="Run inside the lab container")
    args = parser.parse_args()
    opener = wait_ready(args.web_port)
    if not args.skip_linux_gestalt:
        result = native({"type": "gestalt", "request_id": "phase01"})
        hardware = result["hardware"]
        require(hardware["model"] == "Virtual nab", result)
        require(not hardware["sound_input"] and not hardware["rfid"], result)
        print("Nabd gestalt", json.dumps(result), flush=True)
        with opener.open(f"http://127.0.0.1:{args.web_port}/system-info/", timeout=5) as page:
            require(page.status == 200 and b"Virtual nab" in page.read(),
                    "NabWeb system-info did not show Virtual nab")
        print("NabWeb /system-info/ HTTP 200, Virtual nab", flush=True)
    choreography(
        args.adapter,
        {"operation": "leds", "duration": 1,
         "colors": dict.fromkeys(("nose", "left", "center", "right", "bottom"), "#0000FF")},
        lambda frames: b"\x1b[44m" in frames,
    )
    # ASCII shows the observer’s left first, which is the rabbit’s right.
    choreography(
        args.adapter, {"operation": "ears", "left": 45, "right": 90, "duration": 1},
        lambda frames: any(re.match(rb"^ 8.{10,} 4$", frame.splitlines()[0])
                           for frame in frames.split(b"\x1b[2J\x1b[H") if frame),
    )
    choreography(
        args.adapter,
        {"operation": "animate", "duration": 2,
         "animation": [{"at": 0, "leds": {"all": "#FF0000"}},
                       {"at": 1, "leds": {"all": "#00FF00"}}]},
        ordered_red_green,
    )
    if args.verified_audio:
        verified_audio(args.adapter, args.verified_audio)
    wait_idle(args.adapter)


if __name__ == "__main__":
    main()
