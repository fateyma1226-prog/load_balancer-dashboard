"""
Load Balancer Demo
Tests all 5 algorithms against 3 backend servers and prints a report.
"""
import threading
import time
import urllib.request
import json
from collections import Counter, defaultdict

from backend_server import launch_backend
from load_balancer import (
    ServerPool, make_load_balancer,
    RoundRobin, WeightedRoundRobin, LeastConnections, IPHash, RandomAlgorithm
)
from http.server import HTTPServer


# ── Config ────────────────────────────────────────────────────────────────────
BACKEND_CONFIGS = [
    {"port": 9001, "id": "Server-A", "weight": 1, "delay": (0.01, 0.05)},
    {"port": 9002, "id": "Server-B", "weight": 2, "delay": (0.01, 0.03)},
    {"port": 9003, "id": "Server-C", "weight": 3, "delay": (0.00, 0.02)},
]
LB_PORT = 8080
NUM_REQUESTS = 30
CLIENT_IPS = ["192.168.1.1", "10.0.0.5", "172.16.0.3", "192.168.2.7", "10.10.10.10"]


# ── Start backends ────────────────────────────────────────────────────────────
def start_backends():
    print("\n🚀 Starting backend servers...")
    servers = []
    for cfg in BACKEND_CONFIGS:
        launch_backend(cfg["port"], cfg["id"], cfg["delay"])
        servers.append({
            "host": "127.0.0.1",
            "port": cfg["port"],
            "weight": cfg["weight"]
        })
    time.sleep(0.3)
    return servers


# ── Send test requests ────────────────────────────────────────────────────────
def send_requests(lb_port, n, client_ips=None):
    hits = Counter()
    errors = 0
    for i in range(n):
        ip = client_ips[i % len(client_ips)] if client_ips else "127.0.0.1"
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{lb_port}/test",
                headers={"X-Client-IP": ip}
            )
            with urllib.request.urlopen(req, timeout=3) as r:
                data = json.loads(r.read())
                hits[data.get("server", "unknown")] += 1
        except Exception as e:
            errors += 1
    return hits, errors


# ── Run one algorithm test ────────────────────────────────────────────────────
def test_algorithm(algo, servers, lb_port):
    pool = ServerPool(servers)

    from load_balancer import LoadBalancerHandler, HealthChecker
    from collections import defaultdict

    class Handler(LoadBalancerHandler):
        pass

    Handler.pool = pool
    Handler.algorithm = algo
    Handler.stats = defaultdict(int)

    httpd = HTTPServer(("127.0.0.1", lb_port), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    time.sleep(0.1)

    hits, errors = send_requests(lb_port, NUM_REQUESTS, CLIENT_IPS)

    httpd.shutdown()
    time.sleep(0.1)
    return hits, errors


# ── Pretty print ──────────────────────────────────────────────────────────────
def bar(count, total, width=30):
    filled = int(width * count / total) if total else 0
    return "█" * filled + "░" * (width - filled)


def print_report(algo_name, hits, errors, total):
    print(f"\n{'─'*55}")
    print(f"  📊  {algo_name}")
    print(f"{'─'*55}")
    for server_id in sorted(hits.keys()):
        count = hits[server_id]
        pct = count / total * 100
        print(f"  {server_id}  {bar(count, total)}  {count:3d} reqs  ({pct:.1f}%)")
    if errors:
        print(f"  ⚠️  Errors: {errors}")
    print()


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    print("=" * 55)
    print("   🔄  LOAD BALANCER — ALL ALGORITHMS DEMO")
    print("=" * 55)

    servers = start_backends()

    algorithms = [
        (RoundRobin(),         8081),
        (WeightedRoundRobin(), 8082),
        (LeastConnections(),   8083),
        (IPHash(),             8084),
        (RandomAlgorithm(),    8085),
    ]

    print(f"\n📤 Sending {NUM_REQUESTS} requests per algorithm...\n")

    for algo, port in algorithms:
        hits, errors = test_algorithm(algo, servers, port)
        print_report(algo.name, hits, errors, NUM_REQUESTS)

    print("=" * 55)
    print("  ✅  Demo complete!")
    print()
    print("  Backend weights:  A=1  B=2  C=3")
    print("  Expected Weighted RR distribution: ~17% / ~33% / ~50%")
    print("  IP Hash: same client IP always hits same server")
    print("=" * 55)


if __name__ == "__main__":
    main()
