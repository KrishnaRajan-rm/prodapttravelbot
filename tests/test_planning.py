"""Acceptance tests for trip planning and conflict detection (TC01, TC08, invariants)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from audit.approval_manager import approve_initial_trip
from database.repository import TripRepository
from orchestration.planning_graph import run_planning_workflow
from services.budget_service import calculate_budget
from services.data_service import DataService
from services.llm_provider import LLMProvider
from services.validation_service import validate_itinerary


def _offline_llm() -> LLMProvider:
    from config.settings import Settings
    return LLMProvider(Settings(gemini_api_key="", openrouter_api_key=""))


class TestPlanning(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = TripRepository(Path(self.tmp.name) / "test.db")
        self.ds = DataService()
        self.llm = _offline_llm()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_tc01_normal_trip_planning_delhi_goa(self) -> None:
        req = (
            "Two adults, Delhi to Goa, 5-9 Feb 2027, INR 35,000 total, "
            "prefers culture and relaxed beaches, must include 17:00 Dona Paula Sunset Cruise."
        )
        res = run_planning_workflow(req, repo=self.repo, data_service=self.ds, llm=self.llm)
        self.assertEqual(res["status"], "proposed")
        self.assertTrue(res["validation"]["valid"], res["validation"]["errors"])

        # Fixed event included and not dropped
        titles = [b["title"] for b in res["bookings"]]
        self.assertTrue(any("Sunset Cruise" in t for t in titles))

        # Budget calculated deterministically by Python
        recalc = calculate_budget(res["bookings"], 35000.0, 2)
        self.assertEqual(res["budget"]["total_cost_inr"], recalc["total_cost_inr"])
        self.assertEqual(res["budget"]["calculated_by"], "deterministic_python")

        # Initial version is proposed until explicit approval
        trip = self.repo.get_trip(res["trip_id"])
        self.assertEqual(trip["status"], "proposed")
        app = approve_initial_trip(res["trip_id"], self.repo)
        self.assertTrue(app["committed"])
        self.assertEqual(self.repo.get_trip(res["trip_id"])["status"], "approved")

    def test_sample_request_chennai_hyderabad(self) -> None:
        req = (
            "Hi, two of us need to get from Chennai to Hyderabad on Friday 5 February 2027. "
            "We can't leave before 4 pm because of work. My best friend's engagement is on Saturday at 11 am, "
            "so we have to be there for that. Back in Chennai by Sunday night. Train or flight, we don't mind. "
            "₹30,000 for everything, including a hotel, and we'd love to see Charminar and as much else as we can, "
            "but keep it relaxed."
        )
        res = run_planning_workflow(req, repo=self.repo, data_service=self.ds, llm=self.llm)
        self.assertTrue(res["validation"]["valid"], res["validation"]["errors"])
        self.assertTrue(res["budget"]["within_budget"])
        outbound = next(b for b in res["bookings"] if b["booking_type"] == "transport" and b["details"]["leg"] == "outbound")
        self.assertGreaterEqual(outbound["start_time"].split("T")[1][:5], "16:00")
        titles = " ".join(b["title"] for b in res["bookings"])
        self.assertIn("engagement", titles.lower())
        self.assertIn("charminar", titles.lower())

    def test_tc08_fixed_event_and_hotel_conflicts_detected(self) -> None:
        # Construct an itinerary where evening flight arrives 19:15, conflicting with 17:00 fixed cruise
        # and wrong-day transfer is caught
        bookings = [
            {
                "booking_id": "BOOK_OUTBOUND_01",
                "booking_type": "transport",
                "title": "SkyTrail ST 216",
                "date": "2027-02-05",
                "start_time": "2027-02-05T16:40:00+05:30",
                "end_time": "2027-02-05T19:15:00+05:30",
                "location": "DEL -> GOI",
                "status": "approved",
                "depends_on": [],
                "source_record_id": "FLT_DEL_GOI_003",
                "cost_inr": 10800.0,
                "details": {"leg": "outbound", "arrival_date": "2027-02-05"},
            },
            {
                "booking_id": "BOOK_TRF_ARRIVAL_01",
                "booking_type": "transfer",
                "title": "Wrong-day transfer",
                "date": "2027-02-06",  # wrong day!
                "start_time": "2027-02-06T10:30:00+05:30",
                "end_time": "2027-02-06T11:15:00+05:30",
                "location": "Goa",
                "status": "approved",
                "depends_on": ["BOOK_OUTBOUND_01"],
                "source_record_id": "TRF_GOI_001",
                "cost_inr": 900.0,
                "details": {"purpose": "arrival", "duration_minutes": 45},
            },
            {
                "booking_id": "BOOK_HOTEL_01",
                "booking_type": "hotel",
                "title": "Palm Courtyard",
                "date": "2027-02-05",
                "start_time": "2027-02-05T14:00:00+05:30",
                "end_time": "2027-02-09T11:00:00+05:30",
                "location": "Goa",
                "status": "approved",
                "depends_on": ["BOOK_OUTBOUND_01"],
                "source_record_id": "HTL_GOI_001",
                "cost_inr": 16800.0,
                "details": {},
            },
            {
                "booking_id": "BOOK_ACT_01",
                "booking_type": "activity",
                "title": "Dona Paula Sunset Cruise",
                "date": "2027-02-05",
                "start_time": "2027-02-05T17:00:00+05:30",
                "end_time": "2027-02-05T18:30:00+05:30",
                "location": "Goa",
                "status": "approved",
                "depends_on": ["BOOK_OUTBOUND_01"],
                "source_record_id": "ACT_GOI_002",
                "cost_inr": 2400.0,
                "details": {"fixed_schedule": True},
            },
        ]
        meta = {
            "travellers": 2,
            "budget_inr": 35000.0,
            "mobility_need": "moderate",
            "start_date": "2027-02-05",
            "fixed_events": [{"title": "Dona Paula Sunset Cruise"}],
        }
        val = validate_itinerary(bookings, meta, self.ds)
        self.assertFalse(val["valid"])
        joined = " | ".join(val["errors"])
        self.assertIn("Wrong-day transfer", joined)
        self.assertIn("Arrival conflict", joined)


if __name__ == "__main__":
    unittest.main()
