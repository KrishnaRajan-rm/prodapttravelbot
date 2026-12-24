"""Acceptance tests for partial approval, full rejection, history, and export (TC04, TC06)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from audit.approval_manager import apply_customer_decisions, approve_initial_trip
from config.settings import Settings
from database.repository import TripRepository
from orchestration.disruption_graph import run_disruption_workflow
from orchestration.planning_graph import run_planning_workflow
from services.data_service import DataService
from services.export_service import generate_markdown_summary
from services.llm_provider import LLMProvider


def _offline_llm() -> LLMProvider:
    return LLMProvider(Settings(gemini_api_key="", openrouter_api_key=""))


class TestApprovals(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = TripRepository(Path(self.tmp.name) / "test.db")
        self.ds = DataService()
        self.llm = _offline_llm()

        req = (
            "Two adults, Delhi to Goa, 5-9 Feb 2027, INR 35,000 total, "
            "prefers culture and relaxed beaches, morning flight preferred, 17:00 Dona Paula Sunset Cruise."
        )
        plan = run_planning_workflow(req, repo=self.repo, data_service=self.ds, llm=self.llm)
        self.trip_id = plan["trip_id"]
        approve_initial_trip(self.trip_id, self.repo)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_tc04_partial_approval_and_invalid_combination_blocked(self) -> None:
        disr = run_disruption_workflow(
            self.trip_id,
            "SUPPLIER NOTICE: FLT_DEL_GOI_001 is cancelled.",
            repo=self.repo,
            data_service=self.ds,
            llm=self.llm,
        )
        # Find the late option (FLT_DEL_GOI_003 or FLT_DEL_GOI_005) that also proposes rescheduling/hotel change
        multi_opt = max(disr["options"], key=lambda o: len(o["changes"]))
        self.assertGreaterEqual(len(multi_opt["changes"]), 2)

        # Case A: Accept flight replacement ONLY, reject dependent transfer/cruise/hotel change -> MUST BE BLOCKED!
        decisions_bad = {
            c["change_item_id"]: ("accept" if c["booking_type"] == "transport" else "reject")
            for c in multi_opt["changes"]
        }
        blocked = apply_customer_decisions(
            trip_id=self.trip_id,
            change_id=disr["change_id"],
            selected_option=multi_opt,
            item_decisions=decisions_bad,
            repo=self.repo,
            data_service=self.ds,
        )
        self.assertFalse(blocked["committed"])
        self.assertTrue(blocked.get("blocked_invalid"))
        self.assertEqual(self.repo.get_trip_version(self.trip_id)["version_number"], 2)

        # Case B: Accept recommended feasible option completely -> commits v3, preserves v2 & return flight
        rec_opt = next(o for o in disr["options"] if o["option_id"] == disr["recommended_option_id"])
        decisions_ok = {c["change_item_id"]: "accept" for c in rec_opt["changes"]}
        ok_res = apply_customer_decisions(
            trip_id=self.trip_id,
            change_id=disr["change_id"],
            selected_option=rec_opt,
            item_decisions=decisions_ok,
            repo=self.repo,
            data_service=self.ds,
        )
        self.assertTrue(ok_res["committed"])
        self.assertEqual(ok_res["version_number"], 3)

        # Original v2 still queryable
        v2 = self.repo.get_trip_version(self.trip_id, version_number=2)
        v3 = self.repo.get_trip_version(self.trip_id, version_number=3)
        self.assertEqual(
            next(b for b in v2["bookings"] if b["booking_id"] == "BOOK_OUTBOUND_01")["source_record_id"],
            "FLT_DEL_GOI_001",
        )
        self.assertNotEqual(
            next(b for b in v3["bookings"] if b["booking_id"] == "BOOK_OUTBOUND_01")["source_record_id"],
            "FLT_DEL_GOI_001",
        )

        # Downloadable summary contains simulation banner
        md, _ = generate_markdown_summary(self.trip_id, self.repo, save_to_disk=False)
        self.assertIn("SIMULATION — NOT A REAL BOOKING", md)

    def test_tc06_reject_all_changes(self) -> None:
        disr = run_disruption_workflow(
            self.trip_id,
            "SUPPLIER NOTICE: FLT_DEL_GOI_001 is cancelled.",
            repo=self.repo,
            data_service=self.ds,
            llm=self.llm,
        )
        rec_opt = next(o for o in disr["options"] if o["option_id"] == disr["recommended_option_id"])
        all_reject = {c["change_item_id"]: "reject" for c in rec_opt["changes"]}

        res = apply_customer_decisions(
            trip_id=self.trip_id,
            change_id=disr["change_id"],
            selected_option=rec_opt,
            item_decisions=all_reject,
            repo=self.repo,
            data_service=self.ds,
        )
        self.assertFalse(res["committed"])
        self.assertTrue(res["rejected_all"])
        self.assertEqual(self.repo.get_trip_version(self.trip_id)["version_number"], 2)
        hist = self.repo.get_change_history(self.trip_id)
        self.assertEqual(hist[0]["status"], "rejected_all")
        self.assertIsNone(hist[0]["version_after"])


if __name__ == "__main__":
    unittest.main()
