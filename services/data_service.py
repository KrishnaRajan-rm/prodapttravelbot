"""Synthetic inventory loader and city/code normalization helpers."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config.settings import get_settings

CITY_TO_CODES: dict[str, list[str]] = {
    "delhi": ["DEL"],
    "new delhi": ["DEL"],
    "goa": ["GOI"],
    "mumbai": ["BOM"],
    "bengaluru": ["BLR", "SBC"],
    "bangalore": ["BLR", "SBC"],
    "chennai": ["MAA", "MAS"],
    "hyderabad": ["HYD"],
    "jaipur": ["JAI"],
    "kochi": ["COK"],
    "cochin": ["COK"],
    "mysuru": ["MYS"],
    "mysore": ["MYS"],
}

CODE_TO_CITY: dict[str, str] = {
    "DEL": "Delhi",
    "GOI": "Goa",
    "BOM": "Mumbai",
    "BLR": "Bengaluru",
    "SBC": "Bengaluru",
    "MAA": "Chennai",
    "MAS": "Chennai",
    "HYD": "Hyderabad",
    "JAI": "Jaipur",
    "COK": "Kochi",
    "MYS": "Mysuru",
}


def normalize_city(name: str) -> str:
    cleaned = name.strip()
    upper = cleaned.upper()
    if upper in CODE_TO_CITY:
        return CODE_TO_CITY[upper]
    low = cleaned.lower()
    mapping = {
        "new delhi": "Delhi",
        "delhi": "Delhi",
        "goa": "Goa",
        "mumbai": "Mumbai",
        "bengaluru": "Bengaluru",
        "bangalore": "Bengaluru",
        "chennai": "Chennai",
        "hyderabad": "Hyderabad",
        "jaipur": "Jaipur",
        "kochi": "Kochi",
        "cochin": "Kochi",
        "mysuru": "Mysuru",
        "mysore": "Mysuru",
    }
    return mapping.get(low, cleaned.title())


def city_codes(city: str) -> list[str]:
    norm = normalize_city(city).lower()
    return CITY_TO_CODES.get(norm, [city[:3].upper()])


class DataService:
    """Loads synthetic travel inventory from JSON files."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or get_settings().data_dir

    def _load_records(self, filename: str) -> list[dict[str, Any]]:
        payload = json.loads((self.data_dir / filename).read_text(encoding="utf-8"))
        return list(payload.get("records", []))

    def get_transport(self) -> list[dict[str, Any]]:
        return self._load_records("transport.json")

    def get_hotels(self) -> list[dict[str, Any]]:
        return self._load_records("hotels.json")

    def get_activities(self) -> list[dict[str, Any]]:
        return self._load_records("activities.json")

    def get_transfers(self) -> list[dict[str, Any]]:
        return self._load_records("transfers.json")

    def get_test_cases(self) -> list[dict[str, Any]]:
        payload = json.loads((self.data_dir / "test_cases.json").read_text(encoding="utf-8"))
        return list(payload.get("cases", []))

    def find_transport_by_id(self, transport_id: str) -> dict[str, Any] | None:
        for t in self.get_transport():
            if t["transport_id"] == transport_id:
                return t
        return None

    def find_hotel_by_id(self, hotel_id: str) -> dict[str, Any] | None:
        for h in self.get_hotels():
            if h["hotel_id"] == hotel_id:
                return h
        return None

    def find_activity_by_id(self, activity_id: str) -> dict[str, Any] | None:
        for a in self.get_activities():
            if a["activity_id"] == activity_id:
                return a
        return None

    def find_transfer_by_id(self, transfer_id: str) -> dict[str, Any] | None:
        for tr in self.get_transfers():
            if tr["transfer_id"] == transfer_id:
                return tr
        return None
