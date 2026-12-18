"""Integration tests use real Alembic migrations on a fresh file per test."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from backend.database import make_engine
from backend.main import create_app
from backend.models import Base, CheckinRow, ProposalRow, SessionRow
from backend.schemas import EXAMPLES


class DatabaseTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.url = f"sqlite:///{folder}/test.sqlite3"
        self.config = Config(str(Path(__file__).with_name("alembic.ini")))
        self.config.set_main_option("sqlalchemy.url", self.url)
        command.upgrade(self.config, "head")
        self.engine = make_engine(self.url)
        self.addCleanup(self.engine.dispose)

    def client(self):
        return TestClient(create_app(self.url), raise_server_exceptions=False)

    def create(self, client):
        data = dict(EXAMPLES["intermediate"]["value"], prior_sessions=[
            {"day": "2027-01-01", "miles": 10.25}])
        response = client.post("/api/v1/plans", json=data)
        self.assertEqual(response.status_code, 201, response.text[:300])
        self.path = "/api/v1/plans/" + response.json()["plan_id"]
        return response.json()

    def checkin(self, client, week=1):
        response = client.post(self.path + "/checkins", json={
            "week": week, "actual_mileage": 30.25, "actual_long_run": 8, "notes": "hills",
            "sessions": [{"day": f"2027-01-{week * 7 + 3:02d}", "miles": 8}]})
        self.assertEqual(response.status_code, 201, response.text[:300])
        return response.json()

    def propose(self, client):
        response = client.post(self.path + "/adjustments")
        self.assertEqual(response.status_code, 201, response.text[:300])
        return self.path + "/adjustments/" + response.json()["adjustment_id"], response.json()

    def test_personalization_is_optional_and_survives_revision(self):
        labels = dict(display_name="Ari", race_name="Spring 2027",
                      race_location="Boston", motivation="My first finish")
        with self.client() as client:
            original = self.create(client)
            self.assertIsNone(original["display_name"])
            payload = dict(EXAMPLES["intermediate"]["value"], **labels)
            self.assertEqual(client.post("/api/v1/plans", json=dict(
                payload, display_name="x" * 81)).status_code, 422)
            plan = client.post("/api/v1/plans", json=payload).json()
            self.path = "/api/v1/plans/" + plan["plan_id"]
            self.checkin(client)
            url, _ = self.propose(client)
            self.assertEqual(client.post(url + "/accept").status_code, 200)
        with self.client() as client:
            saved = client.get(self.path).json()
            listed = next(row for row in client.get("/api/v1/plans").json()
                          if row["plan_id"] == saved["plan_id"])
            for key, value in labels.items():
                self.assertEqual(saved[key], value)
                self.assertEqual(listed[key], value)

    def test_learning_queries_after_acceptance(self):
        with self.client() as client:
            self.create(client)
            self.checkin(client)
            url, _ = self.propose(client)
            self.assertEqual(client.post(url + "/accept").status_code, 200)
        script = Path(__file__).parent / "examples" / "queries.sql"
        with self.engine.connect() as conn:
            weeks, reports, days, history, totals = [
                conn.exec_driver_sql(sql).all()
                for sql in script.read_text().split(";") if sql.strip()
            ]
        self.assertEqual([w.revision for w in weeks], [2] * 16)
        self.assertEqual(reports[0].revision, 1)
        self.assertEqual(len(days), 7)
        self.assertEqual([r.revision for r in history], [1, 2])
        self.assertEqual(totals[0].miles, 30.25)

    def test_full_workflow_across_restarts(self):
        with self.client() as client:
            initial = self.create(client)
            report = self.checkin(client)
        with self.client() as client:
            self.assertEqual(client.get(self.path + "/checkins").json(), [report])
            url, proposal = self.propose(client)
        with self.client() as client:
            self.assertEqual(client.get(self.path).json()["weeks"], initial["weeks"])
            accepted = client.post(url + "/accept")
            self.assertEqual(accepted.json(), proposal["proposed"])
            revisions = client.get(self.path + "/revisions").json()
            self.assertEqual(revisions[1]["adjustment_id"], proposal["adjustment_id"])
        with self.client() as client:
            current = client.get(self.path).json()
            self.assertEqual(current, accepted.json())
            self.assertEqual(current["profile"], initial["profile"])
            self.assertEqual(current["weeks"][0], initial["weeks"][0])
            self.assertNotEqual(current["weeks"][1], initial["weeks"][1])
            self.assertEqual(client.get(self.path + "/revisions").json(), revisions)
            self.assertEqual(client.post(url + "/accept").status_code, 409)
            self.assertEqual(self.checkin(client, 2)["plan_revision"], 2)
            second, change = self.propose(client)
            self.assertEqual(client.post(second + "/accept").json()["revision"], 3)
        with self.client() as client:
            self.assertEqual(client.get(self.path).json(), change["proposed"])
            self.assertEqual(len(client.get(self.path + "/revisions").json()), 3)
        with self.engine.connect() as conn:
            self.assertEqual(conn.exec_driver_sql("SELECT count(*) FROM daily_workouts").scalar(), 3 * 16 * 7)
            self.assertEqual(conn.exec_driver_sql("SELECT count(*) FROM completed_sessions").scalar(), 3)
            self.assertEqual(conn.exec_driver_sql("SELECT round(sum(training_miles), 1) FROM daily_workouts "
                                                  "WHERE revision=1 AND week=2").scalar(), 36.8)

    def test_reject_and_stale_after_restart(self):
        with self.client() as client:
            self.create(client)
            self.checkin(client)
            url, _ = self.propose(client)
            self.assertEqual(client.post(url + "/reject").status_code, 200)
            stale, _ = self.propose(client)
            self.checkin(client, 2)
        with self.client() as client:
            self.assertEqual(client.post(url + "/accept").status_code, 409)
            self.assertEqual(client.post(stale + "/accept").status_code, 409)
            self.assertEqual(client.get(self.path).json()["revision"], 1)
        with self.engine.connect() as conn:
            self.assertEqual(set(conn.scalars(select(ProposalRow.status))), {"pending", "rejected"})

    def test_foreign_keys_and_unique_reports(self):
        with self.client() as client:
            key = UUID(self.create(client)["plan_id"])
            self.checkin(client)
        with self.client() as client:
            duplicate = client.post(self.path + "/checkins", json={"week": 1, "actual_mileage": 31,
                                                                   "actual_long_run": 9})
            self.assertEqual(duplicate.status_code, 409)
        with self.engine.connect() as conn:
            self.assertEqual(conn.exec_driver_sql("PRAGMA foreign_keys").scalar(), 1)
            report = dict(conn.execute(select(CheckinRow.__table__)).mappings().one())
        with self.assertRaises(IntegrityError), self.engine.begin() as conn:
            conn.execute(CheckinRow.__table__.insert(), dict(report, id=uuid4()))
        with self.assertRaises(IntegrityError), self.engine.begin() as conn:
            conn.execute(CheckinRow.__table__.insert(), dict(report, id=uuid4(), revision=99, week=2))
        with self.assertRaises(IntegrityError), self.engine.begin() as conn:
            conn.execute(SessionRow.__table__.insert(), dict(plan_id=key, checkin_id=uuid4(), position=1,
                                                           day=date(2027, 1, 4), miles=2))

    def test_atomic_rollback_after_revision_insert(self):
        with self.client() as client:
            self.create(client)
            self.checkin(client)
            url, proposal = self.propose(client)
            # Fail the last write after the new revision and all its days were flushed.
            with self.engine.begin() as conn:
                conn.exec_driver_sql("""CREATE TRIGGER fail_decision BEFORE UPDATE ON adjustment_proposals
                    BEGIN SELECT RAISE(ABORT, 'injected failure'); END""")
            self.assertEqual(client.post(url + "/accept").status_code, 409)
        with self.engine.begin() as conn:
            self.assertEqual(conn.exec_driver_sql("SELECT count(*) FROM plan_revisions").scalar(), 1)
            self.assertEqual(conn.exec_driver_sql("SELECT count(*) FROM daily_workouts").scalar(), 112)
            self.assertEqual(conn.scalar(select(ProposalRow.status)), "pending")
            conn.exec_driver_sql("DROP TRIGGER fail_decision")
        with self.client() as client:
            self.assertEqual(client.post(url + "/accept").json(), proposal["proposed"])

    def test_concurrent_acceptance(self):
        with self.client() as a, self.client() as b:
            self.create(a)
            self.checkin(a)
            first, _ = self.propose(a)
            second, _ = self.propose(b)
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = [pool.submit(a.post, first + "/accept"), pool.submit(b.post, second + "/accept")]
                self.assertEqual(sorted(f.result().status_code for f in responses), [200, 409])
            self.assertEqual(len(a.get(self.path + "/revisions").json()), 2)

    def test_delete_cascades_for_only_one_plan(self):
        with self.client() as client:
            self.create(client)
            self.checkin(client)
            url, _ = self.propose(client)
            self.assertEqual(client.post(url + "/accept").status_code, 200)
            original = self.path
            self.create(client)
            self.assertEqual(client.delete(original).status_code, 204)
        with self.client() as client:
            self.assertEqual(client.get(original).status_code, 404)
            self.assertEqual(client.get(self.path).status_code, 200)
            self.assertEqual(client.delete(self.path).status_code, 204)
        with self.engine.connect() as conn:
            self.assertFalse(conn.exec_driver_sql("PRAGMA foreign_key_check").all())
            for table in Base.metadata.sorted_tables:
                self.assertEqual(conn.scalar(select(func.count()).select_from(table)), 0)

    def test_migrations_and_openapi(self):
        command.downgrade(self.config, "base")
        self.assertEqual(inspect(self.engine).get_table_names(), ["alembic_version"])
        command.upgrade(self.config, "head")
        self.assertEqual(set(inspect(self.engine).get_table_names()), set(Base.metadata.tables) | {"alembic_version"})
        with self.client() as client:
            spec = client.get("/openapi.json").json()
            body = spec["paths"]["/api/v1/plans/{plan_id}/checkins"]["post"]["requestBody"]
            example = body["content"]["application/json"]["examples"]["build"]["value"]
            self.assertNotIn("recovery_reduction", example)
            self.create(client)
            self.assertEqual(client.post(self.path + "/checkins", json=example).status_code, 201)
