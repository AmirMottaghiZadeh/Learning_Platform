"""Run Locust, its Prometheus exporter, Prometheus, Grafana and nginx.

One container keeps the cost of the load-test stack to a single service.
Every child is supervised: if any of them dies the container exits, so the
platform can restart the whole group instead of leaving a Grafana UI that
silently stopped scraping.
"""

import base64
import hashlib
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path("/opt/loadtest")
RUNTIME = Path("/tmp/loadtest-runtime")
PROM_DATA = Path("/var/lib/prometheus")
GRAFANA_DATA = Path("/var/lib/grafana")


def log(message):
    print(f"[loadtest] {message}", flush=True)


def required(name, minimum=1):
    value = os.environ.get(name, "").strip()
    if len(value) < minimum:
        log(f"{name} is required")
        raise SystemExit(2)
    return value


def htpasswd(user, password):
    # nginx accepts {SHA} entries: base64(sha1(password)).
    digest = base64.b64encode(hashlib.sha1(password.encode("utf-8")).digest()).decode()
    return f"{user}:{{SHA}}{digest}\n"


def render(name, values):
    text = (ROOT / name).read_text()
    for key, value in values.items():
        text = text.replace(f"__{key}__", value)
    return text


def app_target(url):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        log("APP_METRICS_URL must be an http(s) URL")
        raise SystemExit(2)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return parsed.scheme, f"{parsed.hostname}:{port}", parsed.path or "/metrics"


def start(children, name, command, env=None):
    child = subprocess.Popen(command, start_new_session=True,
                             env={**os.environ, **(env or {})} if env else None)
    children.append((name, child))
    log(f"started {name} pid={child.pid}")


def stop(children):
    for _, child in children:
        if child.poll() is None:
            try:
                child.terminate()
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + 20
    for _, child in children:
        try:
            child.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
    for _, child in children:
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def main():
    port = os.environ.get("PORT", "8080")
    metrics_url = required("APP_METRICS_URL")
    token = required("METRICS_TOKEN", 16)
    locust_host = required("LOCUST_HOST")
    basic_user = os.environ.get("BASIC_AUTH_USER", "loadtest")
    basic_password = required("BASIC_AUTH_PASSWORD", 8)
    grafana_password = os.environ.get("GRAFANA_ADMIN_PASSWORD", "").strip() or basic_password
    users = os.environ.get("LOCUST_USERS", "10")
    spawn_rate = os.environ.get("LOCUST_SPAWN_RATE", "2")
    run_time = os.environ.get("LOCUST_RUN_TIME", "").strip()
    retention = os.environ.get("PROMETHEUS_RETENTION", "6h")

    scheme, target, path = app_target(metrics_url)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    PROM_DATA.mkdir(parents=True, exist_ok=True)
    GRAFANA_DATA.mkdir(parents=True, exist_ok=True)

    (RUNTIME / ".htpasswd").write_text(htpasswd(basic_user, basic_password))
    (RUNTIME / "nginx.conf").write_text(render("nginx.conf.template", {"PORT": port}))
    (RUNTIME / "prometheus.yml").write_text(render("prometheus.yml.template", {
        "APP_PATH": path, "APP_SCHEME": scheme, "APP_TARGET": target,
        "METRICS_TOKEN": token}))

    # No --host: it overrides the host of every User class, which sent the
    # public-site journeys to the API host and turned every page into a 404.
    # Each class reads LOCUST_HOST or SITE_HOST itself.
    locust_command = [sys.executable, "-m", "locust",
                      "-f", str(ROOT / "locustfile.py"),
                      "--web-host", "127.0.0.1", "--web-port", "8089",
                      "--users", users, "--spawn-rate", spawn_rate]
    if run_time:
        # --autoquit takes a number of seconds and exits the process, which
        # would stop this container. Without it the test still stops after
        # --run-time, but Locust, Grafana and Prometheus stay up for review.
        locust_command += ["--run-time", run_time, "--autostart"]

    children = []
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    previous = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        start(children, "prometheus", [
            "/opt/prometheus/prometheus",
            f"--config.file={RUNTIME / 'prometheus.yml'}",
            f"--storage.tsdb.path={PROM_DATA}",
            f"--storage.tsdb.retention.time={retention}",
            "--web.listen-address=127.0.0.1:9090",
            "--web.external-url=/prometheus/",
            "--web.route-prefix=/prometheus/"])
        start(children, "grafana", ["/opt/grafana/bin/grafana", "server", "--homepath", "/opt/grafana"], {
            "GF_SERVER_HTTP_ADDR": "127.0.0.1",
            "GF_SERVER_HTTP_PORT": "3000",
            "GF_SERVER_ROOT_URL": "%(protocol)s://%(domain)s/grafana/",
            "GF_SERVER_SERVE_FROM_SUB_PATH": "true",
            "GF_SECURITY_ADMIN_USER": "admin",
            "GF_SECURITY_ADMIN_PASSWORD": grafana_password,
            "GF_AUTH_ANONYMOUS_ENABLED": "false",
            "GF_ANALYTICS_REPORTING_ENABLED": "false",
            "GF_ANALYTICS_CHECK_FOR_UPDATES": "false",
            "GF_PATHS_DATA": str(GRAFANA_DATA),
            "GF_PATHS_LOGS": "/tmp/grafana-logs",
            "GF_PATHS_PLUGINS": str(GRAFANA_DATA / "plugins"),
            "GF_PATHS_PROVISIONING": str(ROOT / "grafana" / "provisioning"),
            "GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH": str(ROOT / "grafana" / "dashboards" / "pharmenta.json")})
        start(children, "locust", locust_command)
        start(children, "locust-exporter", [sys.executable, str(ROOT / "locust_exporter.py")])
        start(children, "nginx", ["nginx", "-c", str(RUNTIME / "nginx.conf"), "-g", "daemon off;"])
        log(f"ready on :{port}; grafana at /grafana/, locust at / (api {locust_host})")
        while not stopping:
            for name, child in children:
                code = child.poll()
                if code is not None:
                    log(f"{name} exited code={code}; stopping container")
                    return code if code > 0 else 1
            time.sleep(0.25)
        log("shutdown requested")
        return 0
    except OSError as exc:
        log(f"process start failed: {type(exc).__name__}")
        return 1
    finally:
        try:
            stop(children)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)


if __name__ == "__main__":
    raise SystemExit(main())
