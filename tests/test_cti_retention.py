"""P08 CTI analysis run retention, case protection and schema 102 acceptance."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from tests.test_cti_analysis import AT, FrozenInputs, definition, labelled_snapshot
from xti.adapters.data_retention_schema import V101_DDL
from xti.adapters.schema import SCHEMA_VERSION
from xti.adapters.sqlite import SQLiteAssetRepository
from xti.adapters.sqlite_case_evidence import SQLiteCaseEvidenceSourceRepository
from xti.adapters.sqlite_cases import SQLiteCaseRepository
from xti.adapters.sqlite_cti_analysis import SQLiteCtiAnalysisRepository, run_summary_in
from xti.adapters.sqlite_data_retention import SQLiteDataRetentionRepository
from xti.adapters.sqlite_organizations import SQLiteOrganizationRepository
from xti.application.cases import CaseEvidenceResolverService, CaseService
from xti.application.cti_analysis import CtiAnalysisService
from xti.application.data_retention import DataRetentionService
from xti.domain.cti_analysis import PREFIX as CTI_PREFIX, canonical, digest
from xti.domain.data_retention import CTI_FAMILY, PREFIX


class CtiRetentionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "xti.db"
        self.storage = SQLiteAssetRepository(self.path); self.storage.initialize()
        self.storage.add("example.com")
        organizations = SQLiteOrganizationRepository(self.path)
        self.organization = organizations.add(
            name_key="retention organization", display_name="Retention Organization",
            reason="P08 CTI retention fixture", recorded_at=AT.isoformat(),
        ).organization
        self.cti_clock = AT
        self.cti = CtiAnalysisService(
            SQLiteCtiAnalysisRepository(self.path),
            FrozenInputs(labelled_snapshot(organization_id=self.organization.id)),
            now=lambda: self.cti_clock.isoformat(),
        )
        self.profile = self.cti.execute(
            CTI_PREFIX + "profile.add", name="CTI retention",
            organization_id=self.organization.id,
            source_policies=definition(self.organization.id)["source_policies"],
            idempotency_key="cti-retention-profile",
        )
        self.cti_clock += timedelta(minutes=10)
        self.run = self.cti.execute(
            CTI_PREFIX + "run", identifier=self.profile["id"],
            expected_revision=self.profile["revision"], force=True,
            idempotency_key="cti-retention-run",
        )
        self.before_run = self.cti.execute(
            CTI_PREFIX + "run.show", identifier=self.run["id"],
        )
        self.retention_clock = AT + timedelta(days=200)
        self.retention = DataRetentionService(
            SQLiteDataRetentionRepository(self.path),
            now=lambda: self.retention_clock.isoformat(),
        )
        self.policy = self.retention.execute(
            PREFIX + "policy.add", name="CTI retention policy",
            organization_id=self.organization.id, families=[CTI_FAMILY],
            archive_after_days=90, batch_limit=100,
            purpose="CTI analysis evidence lifecycle",
            retention_basis="Organization-approved CTI retention policy",
            actor="privacy@example.test", reason="P08 CTI retention policy acceptance.",
            idempotency_key="cti-retention-policy",
        )

    def plan(self):
        return self.retention.execute(PREFIX + "plan", identifier=self.policy["id"])

    def apply(self, plan, key="cti-retention-apply"):
        return self.retention.execute(
            PREFIX + "apply", identifier=self.policy["id"],
            expected_revision=self.policy["revision"], token=plan["token"],
            actor="privacy@example.test", reason="P08 CTI archive acceptance.",
            idempotency_key=key,
        )

    def _raw_run(self):
        with self.storage._connection(readonly=True) as connection:
            return connection.execute(
                "SELECT snapshot_json,report_json FROM cti_analysis_runs WHERE id=?",
                (self.run["id"],),
            ).fetchone()

    def _summary(self):
        with self.storage._connection(readonly=True) as connection:
            return run_summary_in(connection, self.run["id"])

    def test_archive_is_lossless_transparent_idempotent_and_restorable(self):
        plan = self.plan()
        self.assertEqual(plan["selected_count"], 1, plan)
        self.assertEqual(plan["items"][0]["family"], CTI_FAMILY)
        self.assertFalse(plan["logical_record_delete"])
        applied = self.apply(plan)
        self.assertEqual(applied["status"], "complete")
        self.assertEqual(applied["receipt"]["changed_count"], 1)
        raw = self._raw_run()
        self.assertTrue(raw[0].startswith("XTI-RETENTION-V1:"))
        self.assertTrue(raw[1].startswith("XTI-RETENTION-V1:"))
        after = self.cti.execute(CTI_PREFIX + "run.show", identifier=self.run["id"])
        self.assertEqual(after["report"], self.before_run["report"])
        self.assertEqual(after["snapshot"], self.before_run["snapshot"])
        self.assertEqual(self._summary()["report"], self.before_run["report"])
        replay = self.apply(plan)
        self.assertTrue(replay["replayed"])
        restore = self.retention.execute(
            PREFIX + "restore", identifier=applied["id"],
            actor="privacy@example.test", reason="P08 CTI restore acceptance.",
            idempotency_key="cti-retention-restore",
        )
        self.assertEqual(restore["status"], "complete")
        raw = self._raw_run()
        self.assertFalse(raw[0].startswith("XTI-RETENTION-V1:"))
        self.assertFalse(raw[1].startswith("XTI-RETENTION-V1:"))
        restored = self.cti.execute(CTI_PREFIX + "run.show", identifier=self.run["id"])
        self.assertEqual(restored["report"], self.before_run["report"])
        self.assertEqual(restored["snapshot"], self.before_run["snapshot"])

    def test_hold_and_active_case_evidence_are_protected(self):
        hold = self.retention.execute(
            PREFIX + "hold.add", organization_id=self.organization.id,
            family=CTI_FAMILY, record_id=self.run["id"], kind="investigation",
            actor="analyst@example.test", reason="CTI run remains under review.",
            idempotency_key="cti-retention-hold",
        )
        self.assertTrue(hold["active"])
        held = self.plan()
        self.assertEqual(held["selected_count"], 0, held)
        self.assertEqual(held["explicit_hold_count"], 1)
        self.retention.execute(
            PREFIX + "hold.release", identifier=hold["id"],
            expected_revision=hold["revision"], actor="analyst@example.test",
            reason="CTI hold released.", idempotency_key="cti-retention-release",
        )
        candidate = self.cti.execute(
            CTI_PREFIX + "candidates", profile_id=self.profile["id"], limit=100,
        )["items"][0]
        cases = CaseService(
            SQLiteCaseRepository(self.path),
            CaseEvidenceResolverService(SQLiteCaseEvidenceSourceRepository(self.path)),
            clock=lambda: AT,
        )
        case = cases.create(
            "CTI retention case", summary="Active CTI case evidence must stay hot.",
            priority="high", reason="P08 CTI case protection fixture.",
        ).case
        cases.add_evidence(
            case.id, "cti_analysis", candidate["id"],
            reason="P08 CTI case evidence protection.",
        )
        protected = self.plan()
        self.assertEqual(protected["selected_count"], 0, protected)
        self.assertEqual(protected["case_protected_count"], 1)

    def test_other_organization_cti_run_is_not_selected(self):
        other = SQLiteOrganizationRepository(self.path).add(
            name_key="other organization", display_name="Other Organization",
            reason="P08 CTI tenant isolation", recorded_at=AT.isoformat(),
        ).organization
        other_cti = CtiAnalysisService(
            SQLiteCtiAnalysisRepository(self.path),
            FrozenInputs(labelled_snapshot(organization_id=other.id)),
            now=lambda: self.cti_clock.isoformat(),
        )
        other_profile = other_cti.execute(
            CTI_PREFIX + "profile.add", name="Other CTI",
            organization_id=other.id,
            source_policies=definition(other.id)["source_policies"],
            idempotency_key="other-cti-profile",
        )
        other_run = other_cti.execute(
            CTI_PREFIX + "run", identifier=other_profile["id"],
            expected_revision=other_profile["revision"], force=True,
            idempotency_key="other-cti-run",
        )
        plan = self.plan()
        self.assertEqual(plan["selected_count"], 1)
        self.assertNotEqual(plan["items"][0]["record_id"], other_run["id"])

    @staticmethod
    def _insert_run(connection, profile_id, key):
        snapshot = {"profile_id": profile_id, "padding": "A" * 8192}
        report = {"status": "complete", "padding": "B" * 8192}
        connection.execute(
            "INSERT INTO cti_analysis_runs (id,profile_id,request_key,request_sha256,"
            "snapshot_json,snapshot_sha256,input_sha256,status,baseline_run_id,report_json,"
            "report_sha256,started_at,finished_at) "
            "VALUES (?,?,?,?,?,?,?, 'complete',NULL,?,?,?,?)",
            (str(uuid4()), profile_id, key, "0" * 64, canonical(snapshot),
             digest(snapshot), "0" * 64, canonical(report), digest(report),
             AT.isoformat(), AT.isoformat()),
        )

    def test_batch_capacity_keeps_two_tenant_rows_separate(self):
        other = SQLiteOrganizationRepository(self.path).add(
            name_key="capacity other", display_name="Capacity Other",
            reason="P08 CTI capacity isolation", recorded_at=AT.isoformat(),
        ).organization
        other_profile = str(uuid4())
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "INSERT INTO cti_analysis_profiles (id,organization_id,name_key,revision,"
                "enabled,definition_json,definition_sha256,created_at,updated_at,"
                "last_started_at,last_run_id) VALUES (?,?,?,?,?,?,?,?,?,NULL,NULL)",
                (other_profile, other.id, "capacity other", 1, 1, canonical({}), digest({}),
                 AT.isoformat(), AT.isoformat()),
            )
            for index in range(150):
                self._insert_run(connection, self.profile["id"], f"capacity-{index}")
            for index in range(30):
                self._insert_run(connection, other_profile, f"other-capacity-{index}")
            connection.commit()
        self.retention.execute(
            PREFIX + "hold.add", organization_id=self.organization.id,
            family=CTI_FAMILY, record_id=self.run["id"], kind="investigation",
            actor="analyst@example.test", reason="The baseline run stays out of capacity.",
            idempotency_key="cti-capacity-hold",
        )
        policy = self.retention.execute(
            PREFIX + "policy.add", name="CTI capacity policy",
            organization_id=self.organization.id, families=[CTI_FAMILY],
            archive_after_days=90, batch_limit=50,
            purpose="CTI capacity evidence lifecycle",
            retention_basis="Approved CTI capacity policy",
            actor="privacy@example.test", reason="P08 CTI capacity acceptance.",
            idempotency_key="cti-capacity-policy",
        )
        archived = 0
        for index in range(3):
            plan = self.retention.execute(PREFIX + "plan", identifier=policy["id"])
            self.assertEqual(plan["selected_count"], 50, plan)
            applied = self.retention.execute(
                PREFIX + "apply", identifier=policy["id"],
                expected_revision=policy["revision"], token=plan["token"],
                actor="privacy@example.test", reason="P08 CTI capacity batch.",
                idempotency_key=f"cti-capacity-apply-{index}",
            )
            archived += applied["receipt"]["changed_count"]
        self.assertEqual(archived, 150)
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM retention_archive_items WHERE family=? AND active=1",
                (CTI_FAMILY,),
            ).fetchone()[0], 150)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM cti_analysis_runs",
            ).fetchone()[0], 181)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM cti_analysis_runs WHERE profile_id=? "
                "AND snapshot_json LIKE 'XTI-RETENTION-V1:%'",
                (self.profile["id"],),
            ).fetchone()[0], 150)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM cti_analysis_runs WHERE profile_id=? "
                "AND snapshot_json LIKE 'XTI-RETENTION-V1:%'",
                (other_profile,),
            ).fetchone()[0], 0)

    def test_schema_101_retention_rows_upgrade_to_102(self):
        connection = sqlite3.connect(self.path)
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            for table in ("retention_hold_events", "retention_holds", "retention_archive_items"):
                connection.execute("DROP TABLE " + table)
            for statement in V101_DDL:
                name = statement.split()[2]
                if name in {
                    "retention_holds", "retention_hold_events", "retention_archive_items",
                    "retention_holds_scope_active", "retention_hold_events_hold_revision",
                    "retention_archive_run_sequence",
                }:
                    connection.execute(statement)
            connection.execute(
                "INSERT INTO retention_holds (id,organization_id,family,scope_key,record_id,"
                "case_id,kind,revision,active,reason,actor,created_at,updated_at) "
                "VALUES ('10000000-0000-4000-8000-000000000001',?,?,?,?,NULL,'case',1,1,"
                "'schema101 fixture','fixture',?,?)",
                (self.organization.id, "unified_monitoring_runs",
                 "20000000-0000-4000-8000-000000000001",
                 "20000000-0000-4000-8000-000000000001",
                 AT.isoformat(), AT.isoformat()),
            )
            connection.execute("PRAGMA user_version=101")
            connection.commit()
        finally:
            connection.close()
        report = self.storage.migrate()
        self.assertEqual(report["from_version"], 101)
        self.assertEqual(report["to_version"], SCHEMA_VERSION)
        self.assertTrue(report["changed"])
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute(
                "SELECT id,family,record_id FROM retention_holds",
            ).fetchone()
            self.assertEqual(row, (
                "10000000-0000-4000-8000-000000000001",
                "unified_monitoring_runs",
                "20000000-0000-4000-8000-000000000001",
            ))


if __name__ == "__main__":
    unittest.main()
