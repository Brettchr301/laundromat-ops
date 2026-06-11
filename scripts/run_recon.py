"""Manual reconciliation trigger CLI.

Usage:
    python scripts/run_recon.py --location 1 --period 2026-03
    python scripts/run_recon.py --location 1 --start 2026-03-01 --end 2026-03-31
    python scripts/run_recon.py --all --period 2026-03
"""
import sys
import os
import argparse
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SyncSessionLocal
from app.db.models import Location


def parse_period(period_str: str) -> tuple[date, date]:
    """Parse YYYY-MM into (first_day, last_day)."""
    year, month = map(int, period_str.split("-"))
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(year, month + 1, 1) - timedelta(days=1)
    return start, end


def main():
    parser = argparse.ArgumentParser(description="Run reconciliation manually")
    parser.add_argument("--location", type=int, help="Location ID to reconcile")
    parser.add_argument("--all", action="store_true", help="Reconcile all active locations")
    parser.add_argument("--period", type=str, help="Period as YYYY-MM")
    parser.add_argument("--start", type=str, help="Period start as YYYY-MM-DD")
    parser.add_argument("--end", type=str, help="Period end as YYYY-MM-DD")
    args = parser.parse_args()

    if args.period:
        period_start, period_end = parse_period(args.period)
    elif args.start and args.end:
        period_start = date.fromisoformat(args.start)
        period_end = date.fromisoformat(args.end)
    else:
        parser.error("Must specify --period YYYY-MM or --start/--end dates")

    # Import engine here to avoid circular imports at parse time
    from app.recon.engine import ReconciliationEngine

    db = SyncSessionLocal()
    try:
        engine = ReconciliationEngine(db)

        if args.all:
            locations = db.query(Location).filter(Location.is_active == True).all()
        elif args.location:
            locations = db.query(Location).filter(Location.id == args.location).all()
        else:
            parser.error("Must specify --location ID or --all")

        if not locations:
            print("No locations found.")
            return

        for loc in locations:
            print(f"\nRunning reconciliation for: {loc.name} (ID: {loc.id})")
            print(f"  Period: {period_start} to {period_end}")
            try:
                run_id = engine.run(loc.id, period_start, period_end, triggered_by="manual")
                print(f"  Completed. Run ID: {run_id}")

                # Print summary
                from app.db.models import ReconciliationRun
                run = db.query(ReconciliationRun).get(run_id)
                if run and run.summary_json:
                    summary = run.summary_json
                    print(f"  Anomalies: {summary.get('anomaly_count', 0)}")
                    print(f"  Worst severity: {summary.get('worst_severity', 'none')}")
                    if summary.get('estimated_shrinkage'):
                        print(f"  Estimated shrinkage: ${summary['estimated_shrinkage']:,.2f}")
            except Exception as e:
                print(f"  ERROR: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
