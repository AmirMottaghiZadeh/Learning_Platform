# Load-test service image: Locust + Prometheus + Grafana behind one nginx.
#
# This file exists only on the deploy-loadtest branch. Runflare builds the
# Dockerfile at the root of the branch selected for a service, so this branch
# must never be merged into main: main's root Dockerfile builds the app.
#
# The application image itself (metrics endpoint + load-test fake provider)
# comes from main; this service only drives load and draws the dashboards.

FROM python:3.11-slim

ARG GRAFANA_VERSION=11.3.1
ARG PROMETHEUS_VERSION=2.55.1
ARG TARGETARCH=amd64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx curl ca-certificates tini \
    && rm -rf /var/lib/apt/lists/*

# Prometheus: scrape storage lives on a mounted disk in production.
RUN set -eux; \
    curl -fsSL "https://github.com/prometheus/prometheus/releases/download/v${PROMETHEUS_VERSION}/prometheus-${PROMETHEUS_VERSION}.linux-${TARGETARCH}.tar.gz" -o /tmp/prometheus.tgz; \
    tar -xzf /tmp/prometheus.tgz -C /tmp; \
    mv "/tmp/prometheus-${PROMETHEUS_VERSION}.linux-${TARGETARCH}" /opt/prometheus; \
    rm /tmp/prometheus.tgz

# Grafana OSS; the tarball's top directory carries a "v" prefix.
RUN set -eux; \
    curl -fsSL "https://dl.grafana.com/oss/release/grafana-${GRAFANA_VERSION}.linux-${TARGETARCH}.tar.gz" -o /tmp/grafana.tgz; \
    tar -xzf /tmp/grafana.tgz -C /opt; \
    mv /opt/grafana-v* /opt/grafana; \
    rm /tmp/grafana.tgz

COPY loadtest/requirements.txt /tmp/loadtest-requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /tmp/loadtest-requirements.txt

COPY loadtest/ /opt/loadtest/

RUN mkdir -p /var/lib/grafana /var/lib/prometheus /etc/nginx/conf.d

EXPOSE 8080

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "/opt/loadtest/supervisor.py"]
