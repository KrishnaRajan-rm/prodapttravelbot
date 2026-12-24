"""Portable all-in-one preprocessing, validation, RAG ingestion, and launch runner.

Usage on a fresh laptop:
  python setup_and_run.py --install --launch   # Install deps, run all preprocessing, build UI, start app
  python setup_and_run.py                      # Run all preprocessing & verification checks
  python setup_and_run.py --launch             # Run preprocessing and start FastAPI + React UI on :8000
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _banner(step: int, total: int, title: str) -> None:
    print(f"\n[{step}/{total}] {title}")
    print("-" * 60)


def ensure_env_file() -> None:
    env_path = ROOT / ".env"
    example_path = ROOT / ".env.example"
    if not env_path.exists() and example_path.exists():
        shutil.copyfile(example_path, env_path)
        print("Created .env from .env.example (deterministic mode ready; add API keys optionally).")
    elif env_path.exists():
        print("Using existing .env configuration.")
    else:
        print("Warning: .env.example not found.")


def install_python_deps() -> None:
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")],
        check=True,
        cwd=str(ROOT),
    )


def validate_synthetic_data() -> None:
    sys.path.insert(0, str(ROOT / "trip_planner_synthetic_data"))
    from validate_data import validate_all  # type: ignore

    ok, errs, counts = validate_all()
    print("Synthetic counts:", json.dumps(counts))
    if not ok:
        raise RuntimeError(f"Synthetic data validation failed: {errs}")
    print("Synthetic data validation: PASS")


def preprocess_database_and_rag() -> None:
    from config.settings import get_settings
    from database.repository import TripRepository
    from rag.benchmark import run_retrieval_benchmark
    from rag.ingestion import ingest_supplier_terms
    from orchestration.planning_graph import run_planning_workflow
    from services.data_service import DataService
    from services.llm_provider import LLMProvider

    settings = get_settings()
    repo = TripRepository(settings.db_path)
    chunks = ingest_supplier_terms(repo, settings.data_dir)
    print(f"SQLite initialized at {settings.db_path}")
    print(f"RAG supplier terms ingested: {len(chunks)} clause chunks stored.")

    bench = run_retrieval_benchmark(repo, use_llm=False)
    bench_path = ROOT / "generated" / "retrieval_benchmark.json"
    bench_path.parent.mkdir(parents=True, exist_ok=True)
    bench_path.write_text(json.dumps(bench, indent=2), encoding="utf-8")
    print(f"RAG benchmark saved to {bench_path} (recommended: {bench['recommended_method']})")

    if not repo.list_trips():
        res = run_planning_workflow(
            "Two adults, Delhi to Goa, 5-9 Feb 2027, INR 35,000 total, prefers culture and relaxed beaches, "
            "morning flight preferred, must include 17:00 Dona Paula Sunset Cruise on day 1.",
            repo=repo,
            data_service=DataService(settings.data_dir),
            llm=LLMProvider(settings),
        )
        print(f"Seeded sample proposed trip: {res['trip_id']} (v{res['version_number']})")
    else:
        print(f"Existing trips preserved in SQLite ({len(repo.list_trips())} trip(s)).")


def build_frontend(install_npm: bool = False) -> None:
    frontend_dir = ROOT / "frontend"
    if not frontend_dir.exists():
        print("No frontend directory found; skipping UI build.")
        return
    npm_cmd = shutil.which("npm")
    if not npm_cmd:
        dist_dir = frontend_dir / "dist"
        if dist_dir.exists():
            print("npm not found on PATH, but pre-built frontend/dist is present.")
        else:
            print("npm not found; skipping React build (Streamlit fallback still available).")
        return

    if install_npm or not (frontend_dir / "node_modules").exists():
        print("Installing frontend npm dependencies...")
        subprocess.run([npm_cmd, "install"], check=True, cwd=str(frontend_dir))

    print("Building React production bundle (frontend/dist)...")
    subprocess.run([npm_cmd, "run", "build"], check=True, cwd=str(frontend_dir))


def run_tests() -> None:
    subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        check=True,
        cwd=str(ROOT),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Portable preprocessing and launch script for Trip Planner.")
    parser.add_argument("--install", action="store_true", help="Install Python & npm dependencies before running.")
    parser.add_argument("--skip-tests", action="store_true", help="Skip running the automated test suite.")
    parser.add_argument("--launch", action="store_true", help="Start the web app after preprocessing.")
    parser.add_argument("--ui", choices=["react", "streamlit"], default="react", help="Which UI to launch with --launch (default: react).")
    parser.add_argument("--port", type=int, default=8000, help="Port for --launch (default 8000 for React/FastAPI, 8501 for Streamlit).")
    args = parser.parse_args()

    total_steps = 6 if args.launch else 5

    _banner(1, total_steps, "Environment & .env Setup")
    ensure_env_file()
    if args.install:
        install_python_deps()

    _banner(2, total_steps, "Validate Synthetic Travel Data")
    validate_synthetic_data()

    _banner(3, total_steps, "SQLite Init, RAG Ingestion & Benchmark Preprocessing")
    preprocess_database_and_rag()

    _banner(4, total_steps, "Frontend Build (React -> frontend/dist)")
    build_frontend(install_npm=args.install)

    _banner(5, total_steps, "Automated Verification Suite")
    if args.skip_tests:
        print("Skipped tests (--skip-tests).")
    else:
        run_tests()

    if args.launch:
        if args.ui == "streamlit":
            st_port = 8501 if args.port == 8000 else args.port
            _banner(6, total_steps, f"Launching Streamlit UI at http://127.0.0.1:{st_port}")
            print("Press Ctrl+C to stop.")
            subprocess.run(
                [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(st_port)],
                check=True,
                cwd=str(ROOT),
            )
        else:
            _banner(6, total_steps, f"Launching Unified FastAPI + React UI at http://127.0.0.1:{args.port}")
            print("Press Ctrl+C to stop.")
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "api.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(args.port),
                ],
                check=True,
                cwd=str(ROOT),
            )
    else:
        print("\nAll preprocessing steps completed successfully!")
        print("Next step: run `python setup_and_run.py --launch` and open http://127.0.0.1:8000")


if __name__ == "__main__":
    main()
