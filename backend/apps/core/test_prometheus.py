from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from apps.core import metrics, prometheus


def reset():
    """Other test modules share the process buffer and the cache."""
    cache.clear()
    metrics._take()


@override_settings(METRICS_ENABLED=False, METRICS_TOKEN="")
class DisabledMetricsTests(SimpleTestCase):
    def setUp(self):
        reset()

    def test_an_unconfigured_endpoint_is_invisible(self):
        self.assertEqual(self.client.get("/metrics").status_code, 404)

    @override_settings(METRICS_ENABLED=True, METRICS_TOKEN="")
    def test_enabling_without_a_token_keeps_it_invisible(self):
        self.assertEqual(self.client.get("/metrics").status_code, 404)


@override_settings(METRICS_ENABLED=True, METRICS_TOKEN="secret-token")
class MetricsEndpointTests(SimpleTestCase):
    def setUp(self):
        reset()

    def test_a_missing_or_wrong_token_is_rejected(self):
        self.assertEqual(self.client.get("/metrics").status_code, 401)
        response = self.client.get("/metrics", HTTP_AUTHORIZATION="Bearer wrong")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["WWW-Authenticate"], "Bearer")

    def test_the_scrape_contains_the_build_and_request_series(self):
        metrics.record(200, 120, "auth-login")
        metrics.record(500, 900, "ai-lab-ask")
        response = self.client.get("/metrics", HTTP_AUTHORIZATION="Bearer secret-token")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/plain; version=0.0.4"))
        body = response.content.decode()
        self.assertIn("pharmenta_up 1", body)
        self.assertIn('pharmenta_http_requests_window{route="auth-login",status="ok"} 1', body)
        self.assertIn('pharmenta_http_requests_window{route="ai-lab-ask",status="5xx"} 1', body)
        self.assertIn('pharmenta_http_duration_ms{route="ai-lab-ask",quantile="p95"}', body)
        self.assertIn('pharmenta_info{', body)
        self.assertIn('loadtest="0"', body)

    def test_the_url_is_named_for_reverse(self):
        self.assertEqual(reverse("metrics"), "/metrics")

    @override_settings(LOADTEST_FAKE_PROVIDER=True)
    def test_the_profile_announces_load_test_mode(self):
        response = self.client.get("/metrics", HTTP_AUTHORIZATION="Bearer secret-token")
        self.assertIn('loadtest="1"', response.content.decode())


class RouteSnapshotTests(SimpleTestCase):
    def setUp(self):
        reset()

    def test_routes_are_folded_into_the_window_and_reset_after_flush(self):
        metrics.record(200, 50, "drug-detail")
        metrics.record(404, 80, "drug-detail")
        metrics.flush()
        data = metrics.route_snapshot(2)
        self.assertEqual(data["drug-detail"]["total"], 2)
        self.assertEqual(data["drug-detail"]["e4"], 1)
        self.assertEqual(data["drug-detail"]["buckets"][0], 2)
        # The live buffer was taken by flush, so a second read only sees the cache.
        self.assertEqual(metrics.route_snapshot(2)["drug-detail"]["total"], 2)

    def test_the_route_table_is_bounded(self):
        for index in range(metrics.ROUTE_LIMIT + 5):
            metrics.record(200, 10, f"route-{index}")
        data = metrics.route_snapshot(1)
        self.assertLessEqual(len(data), metrics.ROUTE_LIMIT + 1)
        self.assertIn("other", data)


class ContainerStatsTests(SimpleTestCase):
    def test_missing_cgroup_files_are_omitted_instead_of_failing(self):
        original = prometheus._read
        prometheus._read = lambda path: ""
        try:
            self.assertEqual(prometheus.container_stats(), {})
        finally:
            prometheus._read = original

    def test_v2_values_are_parsed(self):
        values = {str(prometheus.CGROUP / "memory.current"): "1048576",
                  str(prometheus.CGROUP / "memory.max"): "max",
                  str(prometheus.CGROUP / "cpu.stat"): "usage_usec 2500000\n",
                  str(prometheus.CGROUP / "pids.current"): "12"}
        original = prometheus._read
        prometheus._read = lambda path: values.get(str(path), "")
        try:
            stats = prometheus.container_stats()
        finally:
            prometheus._read = original
        self.assertEqual(stats["memory_bytes"], 1048576)
        self.assertNotIn("memory_limit_bytes", stats)
        self.assertEqual(stats["cpu_seconds"], 2.5)
        self.assertEqual(stats["tasks"], 12)
