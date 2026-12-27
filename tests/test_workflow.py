import asyncio
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.export import escape_ics, fold_ics
from app.gate import issues
from app.models import Plan, Profile, Review, RunRequest
from app.pipeline import RunInProgress, run
from app.providers import AnthropicProvider, FixtureProvider, ProviderFailure
from app.store import RunStore


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = RunStore(self.tmp.name + "/runs.sqlite3")

    async def exercise(self, scenario="clean", **profile):
        return await run(RunRequest(scenario=scenario, profile=Profile(**profile)), FixtureProvider(scenario), self.store)

    async def test_clean_has_two_distinct_role_steps(self):
        result = await self.exercise()
        self.assertEqual(result["status"], "ready_for_review")
        self.assertEqual(result["role_calls"], 2)
        self.assertEqual([e["step"] for e in result["trace"]], ["intake", "planner", "reviewer", "constraint_gate", "export"])
        self.assertIn("BEGIN:VCALENDAR", result["export"]["calendar"])

    async def test_reviewer_approval_cannot_override_wrong_total(self):
        result = await self.exercise("overload")
        self.assertEqual(result["status"], "ready_for_review")
        self.assertEqual(result["role_calls"], 4)
        gates = [e for e in result["trace"] if e["step"] == "constraint_gate"]
        self.assertEqual([g["status"] for g in gates], ["rejected", "passed"])
        self.assertTrue(any("TOTAL_MISMATCH" in error for error in gates[0]["artifact"]))
        self.assertTrue(any("WEEKLY_CAP" in error for error in gates[0]["artifact"]))
        self.assertEqual(result["export"]["total_minutes"], 120)

    async def test_unavailable_day_is_repaired(self):
        result = await self.exercise("unavailable_day")
        self.assertEqual(result["role_calls"], 4)
        self.assertTrue(any("AVAILABILITY" in str(e["artifact"]) for e in result["trace"]))
        self.assertIsNotNone(result["export"])

    async def test_duplicate_day_is_repaired(self):
        result = await self.exercise("duplicate_day")
        self.assertEqual(len({s["day"] for s in result["plan"]["sessions"]}), len(result["plan"]["sessions"]))
        self.assertTrue(any("DUPLICATE_DAY" in str(e["artifact"]) for e in result["trace"]))

    async def test_schema_error_goes_to_repair_before_review(self):
        result = await self.exercise("malformed")
        self.assertEqual(result["role_calls"], 3)
        self.assertEqual(result["trace"][2]["step"], "schema")
        self.assertIsNotNone(result["export"])

    async def test_exhausted_repairs_export_nothing(self):
        result = await self.exercise("repair_exhausted")
        self.assertEqual(result["status"], "blocked")
        self.assertIsNone(result["plan"])
        self.assertIsNone(result["export"])
        self.assertEqual(result["role_calls"], 4)

    async def test_reviewer_rejection_is_also_a_hard_gate(self):
        result = await self.exercise("review_rejects")
        self.assertEqual(result["status"], "blocked")
        self.assertIsNone(result["export"])

    async def test_professional_review_flag_stops_before_models(self):
        result = await self.exercise(needs_professional_review=True)
        self.assertEqual(result["role_calls"], 0)
        self.assertIsNone(result["export"])

    async def test_timeout_releases_reservation_for_retry(self):
        request = RunRequest(scenario="timeout")
        for _ in range(2):
            result = await run(request, FixtureProvider("timeout"), self.store)
            self.assertEqual(result["status"], "provider_error")
            self.assertFalse(result["cache_hit"])
            self.assertIsNone(result["export"])

    async def test_replayed_request_uses_same_receipt_without_new_model_calls(self):
        request = RunRequest(scenario="clean")
        first = await run(request, FixtureProvider("clean"), self.store)
        fresh = FixtureProvider("clean")
        second = await run(request, fresh, self.store)
        self.assertTrue(second["cache_hit"])
        self.assertEqual(second["run_id"], first["run_id"])
        self.assertEqual(second["export"], first["export"])
        self.assertEqual(fresh.calls, 0)

    async def test_changed_inputs_do_not_reuse_old_plan(self):
        first = await self.exercise()
        second = await self.exercise(weekly_minutes_cap=90)
        self.assertFalse(second["cache_hit"])
        self.assertNotEqual(first["export"]["plan_hash"], second["export"]["plan_hash"])

    async def test_all_sports_support_small_caps(self):
        for sport in ["running", "cycling", "gym"]:
            result = await self.exercise(sport=sport, available_days=[0], weekly_minutes_cap=20, session_minutes_cap=10)
            self.assertEqual(result["status"], "ready_for_review")
            self.assertLessEqual(result["export"]["total_minutes"], 20)

    async def test_calendar_dates_stay_civil_across_dst_week(self):
        result = await self.exercise(week_start=date(2027, 3, 8), timezone="America/New_York")
        calendar = result["export"]["calendar"]
        self.assertIn("DTSTART;VALUE=DATE:20270308", calendar)
        self.assertNotIn("TZID=", calendar)
        self.assertEqual(calendar.count("BEGIN:VEVENT"), 3)

    async def test_existing_reservation_is_not_run_twice(self):
        class Slow(FixtureProvider):
            async def call(inner, *args, **kwargs):
                await asyncio.sleep(0.03)
                return await super(Slow, inner).call(*args, **kwargs)
        request = RunRequest(scenario="clean")
        first = asyncio.create_task(run(request, Slow("clean"), self.store))
        await asyncio.sleep(0.01)
        with self.assertRaises(RunInProgress):
            await run(request, FixtureProvider("clean"), self.store)
        await first


class ContractTests(unittest.TestCase):
    def test_monday_is_required(self):
        with self.assertRaises(ValidationError):
            Profile(week_start=date(2027, 1, 5))

    def test_invalid_timezone_and_duplicate_weekdays_rejected(self):
        for value in [{"timezone": "not/a/zone"}, {"available_days": [1, 1]}, {"available_days": [7]}]:
            with self.assertRaises(ValidationError):
                Profile(**value)

    def test_reviewer_boolean_cannot_be_string(self):
        with self.assertRaises(ValidationError):
            Review(accepted="yes")

    def test_unknown_plan_keys_rejected(self):
        with self.assertRaises(ValidationError):
            Plan(sport="running", reported_total_minutes=0, rationale="x", sessions=[], secretly_send=True)

    def test_calendar_injection_and_utf8_line_folding(self):
        self.assertNotIn("\n", escape_ics("Test\r\nBEGIN:VEVENT"))
        folded = fold_ics("DESCRIPTION:" + "健康🏃" * 40)
        self.assertTrue(all(len(line.encode("utf-8")) <= 75 for line in folded))
        self.assertEqual(folded[0] + "".join(s[1:] for s in folded[1:]), "DESCRIPTION:" + "健康🏃" * 40)

    def test_concurrent_store_claim_has_one_winner(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RunStore(directory + "/runs.sqlite3")
            with ThreadPoolExecutor(max_workers=10) as pool:
                results = list(pool.map(lambda i: store.claim("same", str(i))[0], range(20)))
            self.assertEqual(results.count("claimed"), 1)
            self.assertEqual(results.count("running"), 19)


class HttpTests(unittest.TestCase):
    def setUp(self):
        from app import main
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        main.store = RunStore(self.tmp.name + "/runs.sqlite3")
        self.client = TestClient(main.app)

    def test_real_http_path_overload_to_repaired_export(self):
        response = self.client.post("/api/run", json={"scenario": "overload"})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["status"], "ready_for_review")
        self.assertEqual(result["role_calls"], 4)
        self.assertIn("no-store", response.headers["cache-control"])

    def test_home_and_invalid_input(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.post("/api/run", json={"profile": {"week_start": "2027-01-05"}}).status_code, 422)

    def test_unknown_host_and_cross_origin_post_are_refused(self):
        self.assertEqual(self.client.get("/", headers={"host": "attacker.example"}).status_code, 403)
        self.assertEqual(self.client.post("/api/run", json={}, headers={"origin": "https://attacker.example"}).status_code, 403)

    def test_no_live_key_has_clear_error(self):
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "", "ANTHROPIC_MODEL": ""}):
            self.assertFalse(self.client.get("/api/capabilities").json()["live_available"])
            self.assertEqual(self.client.post("/api/run", json={"mode": "live"}).status_code, 503)


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_provider_contract_and_transient_retry_without_real_network(self):
        requests = []
        class Client:
            def __init__(self, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
            async def post(self, url, **kwargs):
                requests.append((url, kwargs))
                if len(requests) == 1:
                    return httpx.Response(429)
                return httpx.Response(200, json={"content": [{"type": "tool_use", "name": "submit_result", "input": {"accepted": True, "reasons": []}}]})
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-only-placeholder", "ANTHROPIC_MODEL": "test-model"}), patch("app.providers.httpx.AsyncClient", Client), patch("app.providers.asyncio.sleep", new_callable=AsyncMock):
            provider = AnthropicProvider()
            result = await provider.call("reviewer", Profile(), candidate={})
        self.assertTrue(result["accepted"])
        self.assertEqual(len(requests), 2)
        body = requests[-1][1]["json"]
        self.assertEqual(body["tool_choice"], {"type": "auto"})
        self.assertEqual(body["tools"][0]["name"], "submit_result")
        self.assertNotIn("test-only-placeholder", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
