import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock, patch

from jsonschema.exceptions import ValidationError
import benchmark as bench
from benchmark_summary import paired, distribution
import planner
from app import compiled_validator
from agent import respond


class ProviderError(Exception):
    def __init__(self, code, delay="0"):
        self.code = code
        self.response = Obj(headers={"Retry-After": delay})


class Provider(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(os.environ, LLM_ENABLED="true", LLM_PROVIDER="gemini",
                         GEMINI_API_KEY="synthetic", LLM_TIMEOUT_SECONDS="1",
                         LLM_MAX_RETRIES="2")
        env.start()
        self.addCleanup(env.stop)
        self.addAsyncCleanup(planner.close_client)

    async def attempt(self, effects):
        report = AsyncMock()
        with patch("planner.generate", side_effect=effects) as generate:
            decision = await planner.plan("find a tasty dinner", 0, report)
        return decision, report.await_args.args[0]["planner"], generate.await_count

    async def test_shared_initialization(self):
        client = Mock()
        client.aio.aclose = AsyncMock()
        client.aio.models.generate_content = AsyncMock(return_value="ok")
        with patch("planner.build_client", return_value=client) as build:
            await asyncio.gather(*(planner.generate("dummy", "model", "{}", 1, 0) for _ in range(4)))
        build.assert_called_once()
        self.assertEqual(client.aio.models.generate_content.await_count, 4)

    async def test_shutdown_once(self):
        client = Mock()
        client.aio.aclose = AsyncMock()
        client.aio.models.generate_content = AsyncMock()
        with patch("planner.build_client", return_value=client):
            await planner.generate("dummy", "model", "{}", 1, 0)
        await planner.close_client()
        await planner.close_client()
        client.close.assert_called_once()
        client.aio.aclose.assert_awaited_once()

    async def test_actual_deadline(self):
        async def stall(*args):
            await asyncio.sleep(20)
        result, info, count = await self.attempt(stall)
        self.assertEqual((result, count, info["reason"]), ((None, {}), 1, "TimeoutError"))

    async def test_quota_no_retry(self):
        _, info, count = await self.attempt(ProviderError(429, "60"))
        self.assertEqual((info["status"], count, info["retry_after_seconds"]), (429, 1, 60))

    async def test_retry_cap(self):
        result, info, count = await self.attempt(ProviderError(503))
        self.assertEqual((result, info["retries"], count), ((None, {}), 2, 3))

    async def test_retry_then_valid(self):
        response = Obj(function_calls=[Obj(name="clarify", args={})], usage_metadata=None)
        result, info, count = await self.attempt([ProviderError(502), response])
        self.assertEqual((result, info["retries"], count), (("clarify", {}), 1, 2))

    async def test_invalid_multiple_calls(self):
        call = Obj(name="preview_order", args={})
        result, info, count = await self.attempt([Obj(function_calls=[call, call], usage_metadata=None)])
        self.assertEqual((result, info["reason"], count), ((None, {}), "ValueError", 1))

    async def test_sensitive_request(self):
        report = AsyncMock()
        with patch("planner.generate") as generate:
            await planner.plan("my address is private", 0, report)
            info = report.await_args.args[0]
            generate.assert_not_called()
        self.assertNotIn("synthetic", json.dumps(info))

    async def test_direct_order_avoids_model(self):
        async def call(name, **kwargs):
            if name == "view_cart":
                return dict(items=[], total=0, budget=500)
            return dict(restaurants=[])
        with patch("agent.plan") as model:
            await respond("chicken biryani for two", call, {}, [])
            model.assert_not_called()


class Measurements(unittest.TestCase):
    def test_paired_excludes_local_and_failed_plans(self):
        row = dict(id=1, route="live", model="model", input_tokens=100, planner_ms=30)
        before = [row, dict(row, id=2), dict(row, id=3)]
        after = [dict(row, input_tokens=75), dict(row, id=2, route="local"),
                 dict(row, id=3, route="fallback")]
        result = paired(before, after)
        self.assertEqual(result["ids"], [1])
        self.assertEqual(result["input_reduction_pct"], 25)

    def test_percentile_sample_threshold(self):
        self.assertNotIn("p95", distribution([2, 3]))
        self.assertEqual(distribution(range(1, 21))["p95"], 19)

    def test_delayed_retry(self):
        self.assertEqual(planner.retry_delay(ProviderError(503, "23"), 0), 23)
        self.assertEqual(planner.retry_delay(Exception(), 1), 1)

    def test_accounting(self):
        p = dict(attempted=True, decision="search_restaurants", model_attempts=1,
                 latency_ms=43, input_tokens=30, output_tokens=5, total_tokens=35)
        info = bench.telemetry([p], "live")
        self.assertEqual((info["total_tokens"], info["planner_ms"], info["invocations"]), (35, 43, 1))
        self.assertIsNone(info["cost_usd"])

    def test_fallback_is_not_model_success(self):
        p = dict(attempted=True, decision="fallback", model_attempts=1,
                 latency_ms=25, status=429, reason="ClientError")
        info = bench.telemetry([p], "live")
        self.assertEqual((info["route"], info["http_error"]), ("fallback", "quota"))
        self.assertIsNone(info["total_tokens"])

    def test_redaction(self):
        p = dict(attempted=False, decision="fallback", latency_ms=0,
                 model="private value", reason="private value", token="private value")
        self.assertNotIn("private", json.dumps(bench.telemetry([p], "live")))

    def test_cached_schema_still_rejects_bad_results(self):
        schema = '{"type":"object","required":["items"]}'
        check = compiled_validator(schema)
        self.assertIs(check, compiled_validator(schema))
        with self.assertRaises(ValidationError):
            check.validate({"total": 20})

    def test_interrupted_publish(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"run.json"
            bench.save(path, [{"id": 1}])
            rows = [{"id": 1}, {"id": 2}]
            path.with_suffix(".tmp").write_text(json.dumps(rows))
            self.assertEqual(bench.checkpoint(path), rows)
            self.assertEqual(json.loads(path.read_text()), rows)

    def test_checkpoint_resume(self):
        ev = Obj(data=[dict(id=1), dict(id=2)])
        with tempfile.TemporaryDirectory() as folder, patch("benchmark.scenario") as scenario:
            scenario.side_effect = lambda ev,c,m: dict(id=c["id"], mode=m, success=True,
                route="local", reason=None, http_status=None)
            bench.run(ev, "mock", "optimized", 0, 1, Path(folder))
            bench.run(ev, "mock", "optimized", 0, 2, Path(folder))
            self.assertEqual([x.args[1]["id"] for x in scenario.call_args_list], [1, 2])

    def test_quota_checkpoint(self):
        ev = Obj(data=[dict(id=1), dict(id=2)])
        row = dict(id=1, mode="live", success=True, route="fallback",
                   reason="ClientError", http_status=429, retry_after_seconds=120)
        with tempfile.TemporaryDirectory() as folder, patch("benchmark.scenario", return_value=row) as scenario:
            for _ in range(2):
                self.assertEqual(bench.run(ev, "live", "optimized", 0, 2, Path(folder)), [row])
            scenario.assert_called_once()
