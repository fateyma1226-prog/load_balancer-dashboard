"""
Real Load Balancer — Complete Demo
Run: python run_lb.py
Then open: http://localhost:8080
"""
import os
import threading
import time
import json
import random
import hashlib
from collections import defaultdict
from http.server import HTTPServer, BaseHTTPRequestHandler
import urllib.request
import urllib.error

# ─── Backend Server ───────────────────────────────────────────────────────────

class BackendHandler(BaseHTTPRequestHandler):
    server_name = "Server-?"
    server_color = "#888"

    def log_message(self, *a): pass

    def do_GET(self):
        if self.path == "/health":
            self._json(200, {"status": "ok"})
            return
        delay = random.uniform(0.05, 0.3)
        time.sleep(delay)
        self._json(200, {
            "handled_by": self.server_name,
            "path": self.path,
            "response_ms": round(delay * 1000),
            "message": f"Hello from {self.server_name}!"
        })

    def _json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)


def start_backend(port, name):
    class H(BackendHandler): pass
    H.server_name = name
    httpd = HTTPServer(("127.0.0.1", port), H)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    print(f"  [OK] {name} running on port {port}")
    return httpd


# ─── Load Balancer Algorithms ─────────────────────────────────────────────────

class ServerPool:
    def __init__(self, servers):
        self.servers = [dict(s) for s in servers]
        self._lock = threading.Lock()

    def healthy(self):
        with self._lock:
            return [s for s in self.servers if s["up"]]

    def set_health(self, name, up):
        with self._lock:
            for s in self.servers:
                if s["name"] == name:
                    s["up"] = up

    def inc(self, s):
        with self._lock:
            s["connections"] += 1
            s["requests"] += 1

    def dec(self, s):
        with self._lock:
            s["connections"] = max(0, s["connections"] - 1)


RR_INDEX = [0]
RR_LOCK = threading.Lock()

def pick_server(pool, algo, client_ip):
    servers = pool.healthy()
    if not servers:
        return None
    if algo == "round_robin":
        with RR_LOCK:
            s = servers[RR_INDEX[0] % len(servers)]
            RR_INDEX[0] += 1
        return s
    elif algo == "least_conn":
        return min(servers, key=lambda s: s["connections"])
    elif algo == "ip_hash":
        h = int(hashlib.md5(client_ip.encode()).hexdigest(), 16)
        return servers[h % len(servers)]
    elif algo == "weighted":
        pool_w = []
        for s in servers:
            pool_w.extend([s] * s["weight"])
        with RR_LOCK:
            s = pool_w[RR_INDEX[0] % len(pool_w)]
            RR_INDEX[0] += 1
        return s
    elif algo == "random":
        return random.choice(servers)
    return servers[0]


# ─── Dashboard HTML ───────────────────────────────────────────────────────────

DASHBOARD = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Load Balancer Dashboard</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: system-ui, sans-serif; background: #f5f5f5; color: #222; padding: 24px; }
h1 { font-size: 20px; font-weight: 600; margin-bottom: 20px; }
.grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 24px; }
.card { background: white; border-radius: 12px; padding: 16px; border: 1px solid #e5e5e5; transition: border-color 0.3s; }
.card.active { border-color: #22c55e; background: #f0fdf4; }
.card.down { border-color: #ef4444; background: #fef2f2; opacity: 0.7; }
.card h2 { font-size: 15px; font-weight: 600; margin-bottom: 8px; }
.badge { display: inline-block; font-size: 11px; padding: 2px 8px; border-radius: 20px; font-weight: 600; margin-left: 6px; }
.badge-up { background: #dcfce7; color: #166534; }
.badge-down { background: #fee2e2; color: #991b1b; }
.req-count { font-size: 32px; font-weight: 700; margin: 8px 0 4px; }
.bar-bg { background: #e5e5e5; border-radius: 4px; height: 8px; margin: 8px 0; }
.bar-fill { height: 8px; border-radius: 4px; background: #22c55e; transition: width 0.5s; }
.bar-fill.dead { background: #ef4444; }
.meta { font-size: 12px; color: #666; }
.controls { background: white; border-radius: 12px; padding: 16px; border: 1px solid #e5e5e5; margin-bottom: 16px; }
.controls h2 { font-size: 15px; font-weight: 600; margin-bottom: 12px; }
.btn-row { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
button { padding: 8px 16px; border-radius: 8px; border: 1px solid #d4d4d4; background: white; cursor: pointer; font-size: 13px; font-weight: 500; }
button:hover { background: #f5f5f5; }
button.danger { border-color: #ef4444; color: #991b1b; }
button.primary { background: #2563eb; color: white; border-color: #2563eb; }
button.primary:hover { background: #1d4ed8; }
.algo-row { display: flex; gap: 6px; flex-wrap: wrap; }
.algo-btn { font-size: 12px; padding: 5px 12px; border-radius: 20px; }
.algo-btn.active { background: #ede9fe; color: #4c1d95; border-color: #a78bfa; }
.log { background: #111; color: #d1fae5; border-radius: 12px; padding: 16px; font-family: monospace; font-size: 12px; height: 200px; overflow-y: auto; }
.log .err { color: #fca5a5; }
.stats-row { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px; margin-bottom: 16px; }
.stat { background: white; border-radius: 10px; padding: 12px 16px; border: 1px solid #e5e5e5; }
.stat .num { font-size: 24px; font-weight: 700; }
.stat .lbl { font-size: 12px; color: #666; }
</style>
</head>
<body>
<h1>Load Balancer — Live Dashboard</h1>

<div class="stats-row">
  <div class="stat"><div class="num" id="total">0</div><div class="lbl">Total requests</div></div>
  <div class="stat"><div class="num" id="healthy-count">3/3</div><div class="lbl">Healthy servers</div></div>
  <div class="stat"><div class="num" id="algo-label">Round Robin</div><div class="lbl">Current algorithm</div></div>
</div>

<div class="controls">
  <h2>Controls</h2>
  <div class="btn-row">
    <button class="primary" onclick="sendRequests(1)">Send 1 request</button>
    <button onclick="sendRequests(10)">Send 10 requests</button>
    <button onclick="sendRequests(50)">Send 50 requests</button>
    <button class="danger" onclick="resetStats()">Reset stats</button>
  </div>
  <div style="font-size:13px; color:#666; margin-bottom:8px;">Algorithm:</div>
  <div class="algo-row" id="algo-row">
    <button class="algo-btn active" onclick="setAlgo('round_robin','Round Robin',this)">Round Robin</button>
    <button class="algo-btn" onclick="setAlgo('least_conn','Least Connections',this)">Least Connections</button>
    <button class="algo-btn" onclick="setAlgo('ip_hash','IP Hash',this)">IP Hash</button>
    <button class="algo-btn" onclick="setAlgo('weighted','Weighted',this)">Weighted</button>
    <button class="algo-btn" onclick="setAlgo('random','Random',this)">Random</button>
  </div>
</div>

<div class="grid" id="server-grid"></div>

<div class="log" id="log"><span style="color:#666">Waiting for requests...</span></div>

<script>
let logs = [];
const IPS = ['192.168.1.10','10.0.0.5','172.16.0.3','192.168.2.7','10.10.10.20'];
let ipIdx = 0;

function log(msg, err) {
  const d = new Date().toLocaleTimeString();
  logs.unshift({t: d, msg, err});
  if(logs.length > 100) logs.pop();
  document.getElementById('log').innerHTML = logs.map(l =>
    `<div class="${l.err?'err':''}">[${l.t}] ${l.msg}</div>`).join('');
}

function setAlgo(algo, label, btn) {
  fetch('/api/set_algo?algo=' + algo).then(() => {
    document.querySelectorAll('.algo-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('algo-label').textContent = label;
    log('Algorithm set to: ' + label);
  });
}

function sendRequests(n) {
  for(let i=0; i<n; i++) {
    setTimeout(() => {
      const ip = IPS[ipIdx++ % IPS.length];
      fetch('/api/request?client_ip=' + ip)
        .then(r => r.json())
        .then(d => {
          if(d.error) { log('ERROR: ' + d.error, true); }
          else { log(ip + ' → ' + d.handled_by + ' (' + d.response_ms + 'ms)'); }
          refreshStats();
        }).catch(() => { log('Connection error', true); refreshStats(); });
    }, i * 60);
  }
}

function toggleServer(name) {
  fetch('/api/toggle?name=' + name)
    .then(r => r.json())
    .then(d => {
      log(name + ' is now ' + (d.up ? 'UP' : 'DOWN'));
      refreshStats();
    });
}

function resetStats() {
  fetch('/api/reset').then(() => { log('Stats reset'); refreshStats(); });
}

function refreshStats() {
  fetch('/api/stats').then(r=>r.json()).then(data => {
    document.getElementById('total').textContent = data.total;
    const up = data.servers.filter(s=>s.up).length;
    document.getElementById('healthy-count').textContent = up + '/' + data.servers.length;
    const total = data.servers.reduce((a,s)=>a+s.requests,0)||1;
    document.getElementById('server-grid').innerHTML = data.servers.map(s => {
      const pct = Math.round(s.requests/total*100);
      return `<div class="card ${s.up?'':'down'}" id="card-${s.name}">
        <h2>${s.name} <span class="badge ${s.up?'badge-up':'badge-down'}">${s.up?'UP':'DOWN'}</span></h2>
        <div class="meta">Port: ${s.port} &nbsp;|&nbsp; Weight: ${s.weight} &nbsp;|&nbsp; Active: ${s.connections}</div>
        <div class="req-count">${s.requests}</div>
        <div class="meta">${pct}% of traffic</div>
        <div class="bar-bg"><div class="bar-fill${s.up?'':' dead'}" style="width:${pct}%"></div></div>
        <button onclick="toggleServer('${s.name}')" style="margin-top:10px; font-size:12px; width:100%;">
          ${s.up ? 'Crash this server' : 'Bring back online'}
        </button>
      </div>`;
    }).join('');
  });
}

refreshStats();
setInterval(refreshStats, 1500);
</script>
</body>
</html>"""


# ─── Main LB + API Server ─────────────────────────────────────────────────────

POOL = None
CURRENT_ALGO = ["round_robin"]
TOTAL = [0]

class LBHandler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self._html(DASHBOARD)
        elif self.path.startswith("/api/request"):
            self._handle_request()
        elif self.path.startswith("/api/set_algo"):
            algo = self.path.split("algo=")[-1]
            CURRENT_ALGO[0] = algo
            RR_INDEX[0] = 0
            self._json({"ok": True})
        elif self.path.startswith("/api/toggle"):
            name = self.path.split("name=")[-1]
            for s in POOL.servers:
                if s["name"] == name:
                    s["up"] = not s["up"]
                    self._json({"up": s["up"]})
                    return
            self._json({"error": "not found"})
        elif self.path == "/api/reset":
            for s in POOL.servers:
                s["requests"] = 0
                s["connections"] = 0
            TOTAL[0] = 0
            RR_INDEX[0] = 0
            self._json({"ok": True})
        elif self.path == "/api/stats":
            self._json({
                "total": TOTAL[0],
                "servers": [{
                    "name": s["name"],
                    "port": s["port"],
                    "weight": s["weight"],
                    "up": s["up"],
                    "requests": s["requests"],
                    "connections": s["connections"],
                } for s in POOL.servers]
            })
        else:
            self.send_error(404)

    def _handle_request(self):
        from urllib.parse import urlparse, parse_qs
        qs = parse_qs(urlparse(self.path).query)
        client_ip = qs.get("client_ip", ["127.0.0.1"])[0]
        server = pick_server(POOL, CURRENT_ALGO[0], client_ip)
        if not server:
            self._json({"error": "No healthy servers available"})
            return
        POOL.inc(server)
        TOTAL[0] += 1
        try:
            url = f"http://127.0.0.1:{server['port']}/test"
            with urllib.request.urlopen(url, timeout=3) as r:
                data = json.loads(r.read())
            POOL.dec(server)
            self._json(data)
        except Exception as e:
            POOL.dec(server)
            server["up"] = False
            self._json({"error": str(e), "server": server["name"]})

    def _json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _html(self, html):
        body = html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)


# ─── Entry Point ──────────────────────────────────────────────────────────────

def main():
    global POOL

    SERVERS_CONFIG = [
        {"name": "Server-A", "port": 9001, "weight": 1, "up": True, "requests": 0, "connections": 0},
        {"name": "Server-B", "port": 9002, "weight": 2, "up": True, "requests": 0, "connections": 0},
        {"name": "Server-C", "port": 9003, "weight": 3, "up": True, "requests": 0, "connections": 0},
    ]

    print("\n" + "="*50)
    print("   LOAD BALANCER — REAL HTTP SERVER")
    print("="*50)
    print("\nStarting backend servers...")
    for cfg in SERVERS_CONFIG:
        start_backend(cfg["port"], cfg["name"])

    time.sleep(0.5)
    POOL = ServerPool(SERVERS_CONFIG)

    port = int(os.environ.get("PORT", 8080))
    print(f"\nStarting Load Balancer on port {port}...")
    lb = HTTPServer(("0.0.0.0", port), LBHandler)

    print("\n" + "="*50)
    print(f"  Dashboard: http://localhost:{port}")
    print("  Press Ctrl+C to stop")
    print("="*50 + "\n")

    try:
        lb.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
