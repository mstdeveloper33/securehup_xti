"""P08 dark-web source record retention and schema 103 acceptance."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from tests.retention_legacy_fixture import retention_layout_v102
from xti.adapters.schema import SCHEMA_VERSION
from xti.adapters.sqlite import SQLiteAssetRepository
from xti.adapters.sqlite_darkweb_monitoring import source_record_in
from xti.adapters.sqlite_data_retention import SQLiteDataRetentionRepository
from xti.adapters.sqlite_organizations import SQLiteOrganizationRepository
from xti.application.data_retention import DataRetentionService
from xti.domain.content_monitoring import canonical, digest
from xti.domain.data_retention import DARKWEB_SOURCE_FAMILY, PREFIX


AT = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
SEEN = AT.isoformat()


class DarkwebRetentionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "xti.db"
        self.storage = SQLiteAssetRepository(self.path); self.storage.initialize()
        self.storage.add("example.com")
        organizations = SQLiteOrganizationRepository(self.path)
        self.organization = organizations.add(
            name_key="darkweb retention", display_name="Darkweb Retention",
            reason="P08 dark-web retention fixture", recorded_at=SEEN,
        ).organization
        self.other = organizations.add(
            name_key="darkweb other", display_name="Darkweb Other",
            reason="P08 dark-web tenant isolation", recorded_at=SEEN,
        ).organization
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            self.run_id = self._insert_source_run(connection, self.organization, "example.com")
            self.other_run = self._insert_source_run(connection, self.other, "other.example")
            self.inactive, self.inactive_body = self._insert_record(
                connection, self.organization, self.run_id, "inactive", active=0, padding="I",
            )
            self.active, self.active_body = self._insert_record(
                connection, self.organization, self.run_id, "active", active=1, padding="A",
            )
            self.foreign, self.foreign_body = self._insert_record(
                connection, self.other, self.other_run, "foreign", active=0, padding="F",
            )
            connection.commit()
        self.retention_clock = AT + timedelta(days=200)
        self.retention = DataRetentionService(
            SQLiteDataRetentionRepository(self.path),
            now=lambda: self.retention_clock.isoformat(),
        )
        self.policy = self.retention.execute(
            PREFIX + "policy.add", name="Dark web retention policy",
            organization_id=self.organization.id, families=[DARKWEB_SOURCE_FAMILY],
            archive_after_days=90, batch_limit=100,
            purpose="Dark-web source evidence lifecycle",
            retention_basis="Approved dark-web retention policy",
            actor="privacy@example.test", reason="P08 dark-web retention policy.",
            idempotency_key="darkweb-retention-policy",
        )

    @staticmethod
    def _insert_source_run(connection, organization, target):
        profile_id = str(uuid4())
        run_id = str(uuid4())
        definition = canonical({})
        connection.execute(
            "INSERT INTO darkweb_profiles (id,organization_id,name_key,revision,enabled,"
            "definition_json,definition_sha256,created_at,updated_at,last_started_at,last_run_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,NULL,NULL)",
            (profile_id, organization.id, "retention " + organization.id, 1, 1,
             definition, digest({}), SEEN, SEEN),
        )
        connection.execute(
            "INSERT INTO darkweb_source_runs (id,profile_id,organization_id,provider,mode,"
            "target,request_key,request_sha256,source_reference,status,record_count,"
            "added_count,updated_count,unchanged_count,removed_count,started_at,finished_at,"
            "fetched_at) VALUES (?,?,?,'lunar_domain','snapshot',?,?,?,?,'complete',0,0,0,0,0,?,?,?)",
            (run_id, profile_id, organization.id, target, str(uuid4()),
             digest({"request": run_id}), "https://lunar.example/report", SEEN, SEEN, SEEN),
        )
        return run_id

    @staticmethod
    def _insert_record(connection, organization, run_id, label, *, active, padding):
        record_id = str(uuid4())
        body = {"period_to": "2026-10-31", "padding": padding * 2048}
        body_json = canonical(body)
        checksum = digest(body)
        connection.execute(
            "INSERT INTO darkweb_source_records (id,organization_id,provider,external_key,"
            "record_kind,target_domain,title,body_json,body_sha256,state_sha256,active,"
            "first_run_id,last_run_id,first_seen,last_seen) "
            "VALUES (?,?,'lunar_domain',?,'domain_exposure',?,?,?,?,?,?,?,?,?,?)",
            (record_id, organization.id, digest({"label": label, "org": organization.id}),
             "example.com" if organization.id != getattr(organization, "other_id", None)
             else "other.example", "Source " + label, body_json, checksum, checksum,
             active, run_id, run_id, SEEN, SEEN),
        )
        return record_id, body

    def plan(self, policy=None):
        return self.retention.execute(PREFIX + "plan", identifier=(policy or self.policy)["id"])

    def source(self, record_id):
        with self.storage._connection(readonly=True) as connection:
            return source_record_in(connection, record_id)

    def raw(self, record_id):
        with closing(sqlite3.connect(self.path)) as connection:
            return connection.execute(
                "SELECT body_json,active FROM darkweb_source_records WHERE id=?",
                (record_id,),
            ).fetchone()

    def test_only_inactive_source_bodies_are_archived_and_restored(self):
        plan = self.plan()
        self.assertEqual(plan["selected_count"], 1, plan)
        self.assertEqual(plan["items"][0]["family"], DARKWEB_SOURCE_FAMILY)
        self.assertEqual(plan["items"][0]["record_id"], self.inactive)
        applied = self.retention.execute(
            PREFIX + "apply", identifier=self.policy["id"],
            expected_revision=self.policy["revision"], token=plan["token"],
            actor="privacy@example.test", reason="P08 dark-web archive.",
            idempotency_key="darkweb-retention-apply",
        )
        self.assertEqual(applied["status"], "complete")
        marker_body = self.raw(self.inactive)
        self.assertTrue(marker_body[0].startswith("XTI-RETENTION-V1:"))
        self.assertEqual(marker_body[1], 0)
        self.assertEqual(self.source(self.inactive)["body"], self.inactive_body)
        self.assertEqual(self.raw(self.active)[0], canonical(self.active_body))
        self.assertEqual(self.source(self.active)["body"], self.active_body)
        self.assertEqual(self.source(self.foreign)["body"], self.foreign_body)
        restored = self.retention.execute(
            PREFIX + "restore", identifier=applied["id"],
            actor="privacy@example.test", reason="P08 dark-web restore.",
            idempotency_key="darkweb-retention-restore",
        )
        self.assertEqual(restored["status"], "complete")
        self.assertEqual(self.raw(self.inactive)[0], canonical(self.inactive_body))
        self.assertEqual(self.source(self.inactive)["body"], self.inactive_body)

    def test_active_record_and_hold_are_not_archived(self):
        hold = self.retention.execute(
            PREFIX + "hold.add", organization_id=self.organization.id,
            family=DARKWEB_SOURCE_FAMILY, record_id=self.inactive, kind="investigation",
            actor="analyst@example.test", reason="Inactive source remains under review.",
            idempotency_key="darkweb-retention-hold",
        )
        self.assertTrue(hold["active"])
        plan = self.plan()
        self.assertEqual(plan["selected_count"], 0, plan)
        self.assertEqual(plan["explicit_hold_count"], 1)
        self.assertEqual(plan["recent_count"], 0)
        self.assertEqual(self.raw(self.active)[0], canonical(self.active_body))

    def test_batch_capacity_keeps_inactive_tenant_rows_separate(self):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            for index in range(150):
                self._insert_record(
                    connection, self.organization, self.run_id, f"cap-{index}",
                    active=0, padding="C",
                )
            for index in range(30):
                self._insert_record(
                    connection, self.other, self.other_run, f"other-{index}",
                    active=0, padding="O",
                )
            connection.commit()
        self.retention.execute(
            PREFIX + "hold.add", organization_id=self.organization.id,
            family=DARKWEB_SOURCE_FAMILY, record_id=self.inactive, kind="investigation",
            actor="analyst@example.test", reason="Set-up record stays out of capacity.",
            idempotency_key="darkweb-capacity-hold",
        )
        policy = self.retention.execute(
            PREFIX + "policy.add", name="Dark web capacity policy",
            organization_id=self.organization.id, families=[DARKWEB_SOURCE_FAMILY],
            archive_after_days=90, batch_limit=50,
            purpose="Dark-web capacity lifecycle",
            retention_basis="Approved dark-web capacity policy",
            actor="privacy@example.test", reason="P08 dark-web capacity.",
            idempotency_key="darkweb-capacity-policy",
        )
        archived = 0
        for index in range(3):
            plan = self.plan(policy)
            self.assertEqual(plan["selected_count"], 50, plan)
            applied = self.retention.execute(
                PREFIX + "apply", identifier=policy["id"],
                expected_revision=policy["revision"], token=plan["token"],
                actor="privacy@example.test", reason="P08 dark-web capacity batch.",
                idempotency_key=f"darkweb-capacity-apply-{index}",
            )
            archived += applied["receipt"]["changed_count"]
        self.assertEqual(archived, 150)
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM retention_archive_items WHERE family=? AND active=1",
                (DARKWEB_SOURCE_FAMILY,),
            ).fetchone()[0], 150)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM darkweb_source_records",
            ).fetchone()[0], 183)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM darkweb_source_records WHERE organization_id=? "
                "AND body_json LIKE 'XTI-RETENTION-V1:%'",
                (self.other.id,),
            ).fetchone()[0], 0)

    def test_schema_102_retention_rows_upgrade_to_103(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "data" / "xti.db"
            storage = SQLiteAssetRepository(path); storage.initialize()
            storage.add("example.com")
            organization = SQLiteOrganizationRepository(path).add(
                name_key="schema102 org", display_name="Schema102 Org",
                reason="P08 schema102 retention fixture", recorded_at=SEEN,
            ).organization
            with closing(sqlite3.connect(path)) as connection, connection:
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("BEGIN IMMEDIATE")
                retention_layout_v102(connection)
                policy_id = str(uuid4())
                definition = canonical({})
                connection.execute(
                    "INSERT INTO retention_policies (id,organization_id,name_key,revision,"
                    "enabled,definition_json,definition_sha256,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (policy_id, organization.id, "schema102", 1, 1,
                     definition, digest({}), SEEN, SEEN),
                )
                record_id = str(uuid4())
                connection.execute(
                    "INSERT INTO retention_holds (id,organization_id,family,scope_key,record_id,"
                    "case_id,kind,revision,active,reason,actor,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,NULL,'investigation',1,1,'schema102','fixture',?,?)",
                    (str(uuid4()), organization.id, "unified_monitoring_runs",
                     record_id, record_id, SEEN, SEEN),
                )
                connection.execute("PRAGMA user_version=102")
                connection.commit()
            result = storage.migrate()
            self.assertEqual(result["from_version"], 102)
            self.assertEqual(result["to_version"], SCHEMA_VERSION)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute(
                    "SELECT COUNT(*) FROM retention_policies",
                ).fetchone()[0], 1)
                self.assertEqual(connection.execute(
                    "SELECT family FROM retention_holds",
                ).fetchone()[0], "unified_monitoring_runs")


if __name__ == "__main__":
    unittest.main()
