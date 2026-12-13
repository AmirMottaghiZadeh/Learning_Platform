"""Expose Locust's JSON stats as Prometheus metrics.

Locust 2.x has no Prometheus endpoint of its own. This process polls its
local web API and serves a small text endpoint that Prometheus scrapes, so
the dashboard shows users, throughput and failures from the same test run.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import time
from urllib.request import urlopen

STATS_URL = "http://127.0.0.1:8089/stats/requests"
LISTEN = ("127.0.0.1", 9101)


def escape(value):
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def fetch():
    with urlopen(STATS_URL, timeout=2) as response:
        return json.loads(response.read().decode())


def render():
    lines = ["# HELP locust_up 1 when the Locust web API answered.", "# TYPE locust_up gauge"]
    try:
        data = fetch()
    except Exception:  # noqa: BLE001 - the scrape must still answer
        return "locust_up 0\n"
    lines.append("locust_up 1")
    lines.append("# HELP locust_users Currently simulated users.")
    lines.append("# TYPE locust_users gauge")
    lines.append(f"locust_users {int(data.get('user_count') or 0)}")
    lines.append("# HELP locust_state Locust run state (1 for the current state).")
    lines.append("# TYPE locust_state gauge")
    lines.append(f'locust_state{{state="{escape(data.get("state") or "unknown")}"}} 1')
    for key, name, help_text in (
            ("num_requests", "locust_requests_total", "Requests completed."),
            ("num_failures", "locust_requests_failed_total", "Requests that failed.")):
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} counter")
        for row in data.get("stats") or []:
            if not isinstance(row, dict):
                continue
            labels = f'name="{escape(row.get("name", ""))}",method="{escape(row.get("method", ""))}"'
            lines.append(f"{name}{{{labels}}} {int(row.get(key) or 0)}")
    lines.append("# HELP locust_request_avg_ms Average response time per endpoint.")
    lines.append("# TYPE locust_request_avg_ms gauge")
    for row in data.get("stats") or []:
        if not isinstance(row, dict):
            continue
        labels = f'name="{escape(row.get("name", ""))}",method="{escape(row.get("method", ""))}"'
        lines.append(f'locust_request_avg_ms{{{labels}}} {float(row.get("avg_response_time") or 0):.2f}')
    return "\n".join(lines) + "\n"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            self.send_response(404)
            self.end_headers()
            return
        body = render().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def main():
    server = ThreadingHTTPServer(LISTEN, Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
