"""Exercise the migrated SQLite store through the public HTTP contract."""
from unittest import TestCase
import test_database


class ActivityTests(TestCase):
    setUp = test_database.DatabaseTests.setUp
    client = test_database.DatabaseTests.client
    create = test_database.DatabaseTests.create
    propose = test_database.DatabaseTests.propose

    def start(self, client):
        self.create(client)
        self.activities = self.path + "/activities"
        self.weeks = self.path + "/activity-weeks"
        self.payload = dict(day="2027-01-05", miles=3.25, kind="Easy", scheduled_day="2027-01-05")

    def test_crud_and_isolation(self):
        with self.client() as c:
            self.start(c)
            r = c.post(self.activities, json=dict(self.payload, duration_seconds=1560, feeling="Good"))
            self.assertEqual(r.status_code, 201, r.text)
            a = r.json()
            self.assertEqual(a["average_pace_seconds"], 480)
            self.assertEqual(a["scheduled"]["kind"], "Tempo")
            link = self.activities + "/" + a["id"]
        with self.client() as c:
            self.assertEqual(c.get(link).json(), a)
            updated = c.put(link, json=dict(self.payload, miles=2, scheduled_day=None, day="2027-01-11")).json()
            self.assertEqual(updated["week"], 2)
            self.assertIsNone(updated["average_pace_seconds"])
            self.assertGreater(updated["updated_at"], a["created_at"])
            self.assertIsNone(c.get(self.weeks).json()[0]["training_miles"])
            self.create(c)
            other = self.path + "/activities/" + a["id"]
            self.assertEqual(c.get(other).status_code, 404)
            self.assertEqual(c.put(other, json=self.payload).status_code, 404)
            self.assertEqual(c.delete(other).status_code, 404)
            self.assertEqual(c.delete(link).status_code, 204)
            self.assertEqual(c.get(link).status_code, 404)

    def test_validation_skip_and_filter(self):
        with self.client() as c:
            self.start(c)
            for patch in (dict(miles=0), dict(miles=True), dict(duration_seconds=0),
                          dict(duration_seconds=1.5), dict(kind="Rest"), dict(day="2027-01-03"),
                          dict(scheduled_day="2027-01-04"), dict(scheduled_day="2027-01-12"),
                          dict(plan_id="x"), dict(average_pace_seconds=12), dict(day="2027-04-26")):
                self.assertEqual(c.post(self.activities, json=dict(self.payload, **patch)).status_code, 422, patch)
            self.assertEqual(c.post(self.activities, content='{"day":"2027-01-05","miles":1e999,"kind":"Easy"}',
                                    headers={"content-type": "application/json"}).status_code, 422)
            skip = self.path + "/skips/2027-01-05"
            self.assertEqual(c.put(skip).status_code, 204)
            week = c.get(self.weeks).json()[0]
            self.assertEqual(week["skipped"], ["2027-01-05"])
            self.assertIsNone(week["training_miles"])
            self.assertEqual(c.post(self.activities, json=self.payload).status_code, 409)
            self.assertEqual(c.delete(skip).status_code, 204)
            self.assertEqual(c.post(self.activities, json=self.payload).status_code, 201)
            self.assertEqual(c.put(skip).status_code, 409)
            for day in ["2027-01-10", "2027-01-11"]:
                self.assertEqual(c.post(self.activities, json=dict(self.payload, day=day, scheduled_day=None)).status_code, 201)
            self.assertEqual(len(c.get(self.activities+"?week=1").json()), 2)
            self.assertEqual(len(c.get(self.activities+"?week=1&start=2027-01-10&end=2027-01-11").json()), 1)
            self.assertEqual(c.get(self.activities+"?week=17").status_code, 422)
            self.assertEqual(c.delete(self.path).status_code, 204)

    def test_identical_doubles_snapshot_pending_restart_and_locks(self):
        with self.client() as c:
            self.start(c)
            for seconds in [1560, 1950]:
                a = c.post(self.activities, json=dict(self.payload, duration_seconds=seconds)).json()
            link = self.activities + "/" + a["id"]
            w = c.get(self.weeks).json()[0]
            self.assertEqual((w["training_miles"], w["average_pace_seconds"], w["count"]), (6.5, 540, 2))
            report = dict(week=1, actual_mileage=10, actual_long_run=3.5)
            post = self.path+"/checkins"
            self.assertEqual(c.post(post, json=dict(report, sessions=[])).status_code, 409)
            self.assertEqual(c.post(post, json=dict(report, actual_mileage=5)).status_code, 422)
            saved = c.post(post, json=report)
            self.assertEqual(saved.status_code, 201, saved.text)
            self.assertEqual(saved.json()["sessions"], w["sessions"])
            self.assertEqual(c.delete(link).status_code, 409)
            self.assertEqual(c.put(link, json=self.payload).status_code, 409)
            self.assertEqual(c.post(self.activities, json=self.payload).status_code, 409)
            self.assertEqual(c.put(self.path+"/skips/2027-01-06").status_code, 409)
            after = c.get(self.weeks).json()[0]
            self.assertEqual((after["training_miles"], after["count"], after["longest"]), (10, 2, 3.5))
            url, proposal = self.propose(c)
        with self.client() as c:
            pending = self.path + "/adjustments/pending"
            self.assertEqual(c.get(pending).json(), [proposal])
            self.assertEqual(c.post(url+"/accept").json(), proposal["proposed"])
            self.assertEqual(c.get(pending).json(), [])
            self.assertEqual(c.get(link).json(), a)

    def test_legacy_and_race_exclusion(self):
        with self.client() as c:
            self.start(c)
            report = dict(week=1, actual_mileage=23, actual_long_run=8,
                          sessions=[dict(day="2027-01-04", miles=5)])
            self.assertEqual(c.post(self.path+"/checkins", json=report).status_code, 201)
            self.assertEqual(c.post(self.activities, json=self.payload).status_code, 409)
            a = c.post(self.activities, json=dict(day="2027-04-25", kind="Race", miles=26.2))
            self.assertEqual(a.status_code, 201)
            weeks = c.get(self.weeks).json()
            self.assertEqual(weeks[0]["training_miles"], 23)
            self.assertEqual(weeks[0]["count"], 1)
            self.assertEqual(weeks[-1]["race_miles"], 26.2)
            self.assertIsNone(weeks[-1]["training_miles"])
            self.assertFalse(weeks[-1]["sessions"])

    def test_stale_deleted_log_and_weighted_sql(self):
        from pathlib import Path
        with self.client() as c:
            self.start(c)
            run = c.post(self.activities, json=self.payload).json()
            report = dict(week=1, actual_mileage=3.25, actual_long_run=3.25,
                          sessions=[dict(day=run["day"], miles=run["miles"])], activity_ids=[run["id"]])
            c.delete(self.activities + "/" + run["id"])
            self.assertEqual(c.post(self.path + "/checkins", json=report).status_code, 409)
            for miles, seconds in [(2, 900), (3, 1800), (1, None)]:
                data = dict(self.payload, miles=miles, duration_seconds=seconds)
                self.assertEqual(c.post(self.activities, json=data).status_code, 201)
            self.assertEqual(c.get(self.weeks).json()[0]["average_pace_seconds"], 540)
            self.assertEqual(c.put(self.path+"/skips/2027-01-06").status_code, 204)
            final = dict(week=1, actual_mileage=7, actual_long_run=3, health="injury")
            self.assertEqual(c.post(self.path+"/checkins", json=final).status_code, 201)
            self.assertTrue(c.get(self.path).json()["requires_review"])
            self.assertEqual(c.get(self.path).json()["revision"], 1)
        queries = Path(__file__).parent / "examples" / "activity_queries.sql"
        with self.engine.connect() as conn:
            runs, weeks, skips = [conn.exec_driver_sql(s).all()
                                  for s in queries.read_text().split(";") if s.strip()]
            self.assertEqual((len(runs), len(weeks), len(skips)), (3, 16, 1))
            self.assertEqual(weeks[0].training_miles, 7)
            self.assertEqual(weeks[0].seconds_per_mile, 540)
            self.assertIsNone(weeks[1].training_miles)

    def test_upgrade_with_prior_snapshot(self):
        from alembic import command
        with self.client() as c:
            self.start(c)
            report = dict(week=1, actual_mileage=30, actual_long_run=9,
                          sessions=[dict(day="2027-01-07", miles=9)])
            self.assertEqual(c.post(self.path+"/checkins", json=report).status_code, 201)
            before = c.get(self.path).json()
        command.downgrade(self.config, "d4fb762897fa")
        command.upgrade(self.config, "head")
        with self.client() as c:
            self.assertEqual(c.get(self.path).json(), before)
            self.assertEqual(c.get(self.activities).json(), [])
            self.assertEqual(c.get(self.weeks).json()[0]["training_miles"], 30)
