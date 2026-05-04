"""
Real HTTP Load Balancer with multiple algorithms
"""
import threading
import time
import random
import hashlib
from collections import defaultdict
from http.server import HTTPServer, BaseHTTPRequestHandler
import urllib.request
import urllib.error
import json


# ─────────────────────────────────────────────
#  Server Registry
# ─────────────────────────────────────────────
class ServerPool:
    def __init__(self, servers):
        """
        servers: list of dicts  {host, port, weight}
        """
        self.servers = []
        for s in servers:
            self.servers.append({
                "host": s["host"],
                "port": s["port"],
                "weight": s.get("weight", 1),
                "active_connections": 0,
                "total_requests": 0,
                "healthy": True,
            })
        self._lock = threading.Lock()

    def get_healthy(self):
        with self._lock:
            return [s for s in self.servers if s["healthy"]]

    def mark_unhealthy(self, host, port):
        with self._lock:
            for s in self.servers:
                if s["host"] == host and s["port"] == port:
                    s["healthy"] = False

    def mark_healthy(self, host, port):
        with self._lock:
            for s in self.servers:
                if s["host"] == host and s["port"] == port:
                    s["healthy"] = True

    def increment(self, server):
        with self._lock:
            server["active_connections"] += 1
            server["total_requests"] += 1

    def decrement(self, server):
        with self._lock:
            server["active_connections"] = max(0, server["active_connections"] - 1)


# ─────────────────────────────────────────────
#  Algorithms
# ─────────────────────────────────────────────
class RoundRobin:
    name = "Round Robin"

    def __init__(self):
        self._index = 0
        self._lock = threading.Lock()

    def pick(self, pool: ServerPool, client_ip=None):
        servers = pool.get_healthy()
        if not servers:
            return None
        with self._lock:
            server = servers[self._index % len(servers)]
            self._index += 1
        return server


class WeightedRoundRobin:
    name = "Weighted Round Robin"

    def __init__(self):
        self._index = 0
        self._lock = threading.Lock()

    def pick(self, pool: ServerPool, client_ip=None):
        servers = pool.get_healthy()
        if not servers:
            return None
        # expand pool by weight
        expanded = []
        for s in servers:
            expanded.extend([s] * s["weight"])
        with self._lock:
            server = expanded[self._index % len(expanded)]
            self._index += 1
        return server


class LeastConnections:
    name = "Least Connections"

    def pick(self, pool: ServerPool, client_ip=None):
        servers = pool.get_healthy()
        if not servers:
            return None
        return min(servers, key=lambda s: s["active_connections"])


class IPHash:
    name = "IP Hash"

    def pick(self, pool: ServerPool, client_ip=None):
        servers = pool.get_healthy()
        if not servers:
            return None
        key = (client_ip or "0.0.0.0").encode()
        idx = int(hashlib.md5(key).hexdigest(), 16) % len(servers)
        return servers[idx]


class RandomAlgorithm:
    name = "Random"

    def pick(self, pool: ServerPool, client_ip=None):
        servers = pool.get_healthy()
        if not servers:
            return None
        return random.choice(servers)


# ─────────────────────────────────────────────
#  Health Checker
# ─────────────────────────────────────────────
class HealthChecker(threading.Thread):
    def __init__(self, pool: ServerPool, interval=5, path="/health"):
        super().__init__(daemon=True)
        self.pool = pool
        self.interval = interval
        self.path = path

    def run(self):
        while True:
            for server in self.pool.servers:
                url = f"http://{server['host']}:{server['port']}{self.path}"
                try:
                    with urllib.request.urlopen(url, timeout=2) as r:
                        if r.status == 200:
                            self.pool.mark_healthy(server["host"], server["port"])
                        else:
                            self.pool.mark_unhealthy(server["host"], server["port"])
                except Exception:
                    self.pool.mark_unhealthy(server["host"], server["port"])
            time.sleep(self.interval)


# ─────────────────────────────────────────────
#  Load Balancer HTTP Handler
# ─────────────────────────────────────────────
class LoadBalancerHandler(BaseHTTPRequestHandler):
    pool: ServerPool = None
    algorithm = None
    stats = defaultdict(int)
    _stats_lock = threading.Lock()

    def log_message(self, format, *args):
        pass  # suppress default logging

    def do_GET(self):
        self._proxy()

    def do_POST(self):
        self._proxy()

    def _proxy(self):
        client_ip = self.client_address[0]
        server = self.algorithm.pick(self.pool, client_ip)

        if server is None:
            self.send_error(503, "No healthy backend servers")
            return

        self.pool.increment(server)
        try:
            target_url = f"http://{server['host']}:{server['port']}{self.path}"
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length) if content_length else None

            req = urllib.request.Request(target_url, data=body, method=self.command)
            for key, val in self.headers.items():
                if key.lower() not in ("host", "content-length"):
                    req.add_header(key, val)
            req.add_header("X-Forwarded-For", client_ip)

            with urllib.request.urlopen(req, timeout=5) as resp:
                self.send_response(resp.status)
                for key, val in resp.headers.items():
                    self.send_header(key, val)
                self.end_headers()
                self.wfile.write(resp.read())

            with self._stats_lock:
                key = f"{server['host']}:{server['port']}"
                self.stats[key] += 1

        except urllib.error.URLError:
            self.pool.mark_unhealthy(server["host"], server["port"])
            self.send_error(502, f"Backend {server['host']}:{server['port']} unreachable")
        finally:
            self.pool.decrement(server)


def make_load_balancer(servers, algorithm, lb_port=8080):
    pool = ServerPool(servers)

    class Handler(LoadBalancerHandler):
        pass

    Handler.pool = pool
    Handler.algorithm = algorithm

    server = HTTPServer(("0.0.0.0", lb_port), Handler)
    server.stats = Handler.stats

    checker = HealthChecker(pool)
    checker.start()

    return server, pool, Handler.stats
