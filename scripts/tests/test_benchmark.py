import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from scripts import benchmark


def response(value):
    return io.BytesIO(json.dumps(value).encode())


class BenchmarkRequestTests(unittest.TestCase):
    def test_job_post_sends_idempotency_key_and_budget_body(self):
        captured = []

        def fake_urlopen(request, timeout):
            captured.append(request)
            if request.method == "POST":
                return response({"id": "job-1"})
            return response(
                {
                    "id": "job-1",
                    "status": "completed",
                    "progress": {"completed": 2, "total": 2},
                }
            )

        environ = {
            "MODE": "offline",
            "LIMIT": "1",
            "EXPERIMENT_ID": "experiment-1",
            "IDEMPOTENCY_KEY": "known-request-key",
            "MAX_TOTAL_TOKENS": "4000",
            "MAX_PROVIDER_CALLS": "10",
            "LIVE_APPROVED": "YES",
            "HEIMDALL_BENCHMARK_ENABLED": "true",
            "HEIMDALL_OPERATOR_TOKEN": "fake-token",
        }
        with (
            patch.dict("os.environ", environ, clear=True),
            patch.object(benchmark.urllib.request, "urlopen", side_effect=fake_urlopen),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            benchmark.main()

        post = captured[0]
        headers = {name.lower(): value for name, value in post.header_items()}
        self.assertEqual(post.method, "POST")
        self.assertTrue(post.full_url.endswith("/api/v1/experiments/experiment-1/jobs"))
        self.assertEqual(headers["idempotency-key"], "known-request-key")
        self.assertEqual(
            json.loads(post.data),
            {
                "confirm_live": True,
                "mode": "offline",
                "limit": 1,
                "concurrency": 1,
                "max_total_tokens": 4000,
                "max_provider_calls": 10,
                "max_cost_usd": None,
                "seed": 42,
            },
        )

    def test_cancel_post_sends_a_single_scoped_key(self):
        captured = []

        def fake_urlopen(request, timeout):
            captured.append(request)
            return response({"id": "job-1", "status": "cancelled"})

        with (
            patch.object(benchmark.urllib.request, "urlopen", side_effect=fake_urlopen),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            benchmark.cancel_job("http://localhost", "experiment-1", "job-1", "fake-token")

        cancel = captured[0]
        headers = {name.lower(): value for name, value in cancel.header_items()}
        self.assertEqual(cancel.method, "POST")
        self.assertTrue(cancel.full_url.endswith("/api/v1/jobs/job-1/cancel"))
        self.assertTrue(headers["idempotency-key"])
        self.assertEqual(json.loads(cancel.data), {})


if __name__ == "__main__":
    unittest.main()
