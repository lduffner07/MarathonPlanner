"""Each HTTP test owns a fresh app, including its isolated SQLite database."""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.schemas import EXAMPLES


class ApiTests(TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(create_app("sqlite://"), raise_server_exceptions=False))
        self.base = "/api/v1/plans"

    def post(self, url, data=None, status=201):
        response = self.client.post(url, json=data)
        self.assertEqual(response.status_code, status, response.text[:500])
        return response.json()

    def create(self, level="intermediate", **changes):
        plan = self.post(self.base, dict(EXAMPLES[level]["value"], **changes))
        self.url = self.base + "/" + plan["plan_id"]
        return plan

    def report(self, week=1, status=201, **changes):
        data = dict(week=week, actual_mileage=30, actual_long_run=8)
        return self.post(self.url + "/checkins", dict(data, **changes), status)

    def propose(self):
        return self.post(self.url + "/adjustments")

    def decision(self, proposal, action="accept", status=200):
        return self.post(self.url + "/adjustments/" + proposal["adjustment_id"] + "/" + action, status=status)

    def test_health_options_and_docs(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        options = self.client.get("/api/v1/training-options").json()
        self.assertEqual(options["weekly_limits"]["beginner"]["rate"], 0.07)
        self.assertIn("Race", options["workout_types"])
        self.assertEqual(self.client.get("/docs").status_code, 200)
        spec = self.client.get("/openapi.json").json()
        self.assertEqual(len(spec["paths"][self.base]["post"]["requestBody"]["content"]
                             ["application/json"]["examples"]), 3)

    def test_examples_serialization_and_summaries(self):
        self.assertEqual(self.client.get(self.base).json(), [])
        for level in EXAMPLES:
            plan = self.create(level)
            self.assertEqual(self.client.get(self.url).json(), plan)
            self.assertEqual(plan["weeks"][0]["days"][0]["day"], "2027-01-04")
            self.assertEqual(plan["weeks"][-1]["race_miles"], 26.2)
            self.assertEqual(self.client.get(self.url + "/weeks/1").json(), plan["weeks"][0])
        self.assertEqual(len(self.client.get(self.base).json()), 3)

    def test_unreachable(self):
        plan = self.create(desired_peak_mileage=100)
        self.assertFalse(plan["weekly_goal"]["achievable"])
        self.assertTrue(any(n["code"] == "goal" for n in plan["warnings"]))

    def test_bad_profiles(self):
        for values in (dict(weeks=True), dict(weeks=3), dict(starting_mileage=True),
                       dict(long_run_day="Monday"), dict(start_date="2027-01-05"),
                       dict(desired_peak_mileage=15), dict(unknown=True)):
            with self.subTest(values=values):
                result = self.post(self.base, dict(EXAMPLES["beginner"]["value"], **values), 422)
                self.assertIn("message", result)
        self.assertEqual(self.client.get(self.base).json(), [])

    def test_conflicts(self):
        plan = self.create(race_day="Monday", long_run_day="Saturday")
        self.assertTrue(plan["conflicts"])
        self.assertEqual(plan["weeks"][-1]["unallocated_miles"], 13.8)
        body = dict(EXAMPLES["beginner"]["value"], running_days=["Sunday"])
        self.assertEqual(self.post(self.base, body, 422)["code"], "infeasible_schedule")

    def test_missing_plans_weeks_adjustments(self):
        self.assertEqual(self.client.get(self.base + "/" + str(uuid4())).status_code, 404)
        self.create()
        for number in (0, 17):
            self.assertEqual(self.client.get(f"{self.url}/weeks/{number}").status_code, 404)
        self.decision({"adjustment_id": str(uuid4())}, status=404)
        self.post(self.url + "/adjustments", status=409)

    def test_checkin_log(self):
        plan = self.create()
        report = self.report(sessions=[{"day": "2027-01-10", "miles": 8}])
        self.assertEqual(report["planned_mileage"], 35)
        self.assertEqual(report["planned_long_run"], 10)
        self.assertEqual(self.client.get(self.url + "/checkins").json(), [report])
        self.assertEqual(self.client.get(self.url).json()["weeks"], plan["weeks"])
        self.report(status=409)
        self.report(week=3)
        self.report(week=2, status=409)

    def test_invalid_checkins(self):
        self.create()
        for fields in (dict(week=17), dict(actual_long_run=None), dict(actual_long_run=50),
                       dict(sessions=[dict(day="2027-02-14", miles=2)]), dict(effort="bad"),
                       dict(actual_mileage=False), dict(actual_long_run=-1)):
            self.report(status=422, **fields)
        self.assertEqual(self.client.get(self.url + "/checkins").json(), [])

    def test_revision_acceptance(self):
        plan = self.create()
        logged = self.report()
        proposal = self.propose()
        self.assertTrue(proposal["changes"])
        self.assertEqual(self.client.get(self.url).json()["revision"], 1)
        updated = self.decision(proposal)
        self.assertEqual(updated["revision"], 2)
        self.assertEqual(updated["weeks"][0], plan["weeks"][0])
        self.assertEqual(updated["checkins"], [logged])
        self.assertEqual(updated["weeks"], proposal["proposed"]["weeks"])
        self.assertEqual(self.client.get(self.url).json(), updated)
        revisions = self.client.get(self.url + "/revisions").json()
        self.assertEqual([r["revision"] for r in revisions], [1, 2])
        self.assertEqual(revisions[1]["adjustment_id"], proposal["adjustment_id"])
        self.decision(proposal, status=409)
        self.post(self.url + "/adjustments", status=409)

    def test_rejection(self):
        initial = self.create()
        self.report()
        proposal = self.propose()
        unchanged = self.decision(proposal, "reject")
        self.assertEqual(unchanged["weeks"], initial["weeks"])
        self.assertEqual(len(unchanged["checkins"]), 1)
        self.decision(proposal, status=409)

    def test_stale_checkin_and_revision(self):
        self.create()
        self.report()
        stale = self.propose()
        self.report(2)
        self.decision(stale, status=409)
        a, b = self.propose(), self.propose()
        self.decision(a)
        self.decision(b, status=409)

    def test_health_pause(self):
        self.create()
        self.report(health="injury")
        self.assertTrue(self.client.get(self.url).json()["requires_review"])
        proposal = self.propose()
        self.assertEqual(proposal["changes"], [])
        self.assertTrue(self.decision(proposal)["requires_review"])

    def test_delete_and_isolation(self):
        self.create()
        with TestClient(create_app("sqlite://")) as other:
            self.assertEqual(other.get(self.base).json(), [])
        self.assertEqual(self.client.delete(self.url).status_code, 204)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.delete(self.url).status_code, 404)

    def test_local_cors(self):
        for origin, allowed in [("http://localhost:5173", True), ("https://other.example", False)]:
            result = self.client.options(self.base, headers={"Origin": origin,
                                         "Access-Control-Request-Method": "POST"})
            self.assertEqual("access-control-allow-origin" in result.headers, allowed)

    def test_internal_errors_are_generic(self):
        with patch("backend.services.create", side_effect=RuntimeError("private")):
            result = self.post(self.base, EXAMPLES["beginner"]["value"], 500)
            self.assertNotIn("private", str(result))
