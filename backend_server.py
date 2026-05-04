"""
Simulated backend servers for testing the load balancer.
Each server identifies itself and simulates variable response time.
"""
import threading
import time
import random
from http.server import HTTPServer, BaseHTTPRequestHandler
import json


class BackendHandler(BaseHTTPRequestHandler):
    server_id = "Server-?"
    delay_range = (0.0, 0.1)

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        delay = random.uniform(*self.delay_range)
        time.sleep(delay)

        if self.path == "/health":
            self._respond(200, {"status": "ok", "server": self.server_id})
            return

        self._respond(200, {
            "server": self.server_id,
            "path": self.path,
            "delay_ms": round(delay * 1000, 1),
            "message": f"Hello from {self.server_id}!"
        })

    def _respond(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def launch_backend(port, server_id, delay_range=(0.0, 0.1)):
    class Handler(BackendHandler):
        pass
    Handler.server_id = server_id
    Handler.delay_range = delay_range

    httpd = HTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    print(f"  ✓ {server_id} listening on port {port}")
    return httpd
