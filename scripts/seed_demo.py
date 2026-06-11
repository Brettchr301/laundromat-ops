"""Seed a demo customer with locations, config, and 6 months of synthetic readings."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import random
from datetime import date, timedelta
from sqlalchemy.orm import Session
from app.db.session import SyncSessionLocal
from app.db.models import (
    Customer, Location, Machine, DataSource, LocationConfig,
    NormalizedReading, SourceType, MetricType, MachineType, Granularity,
)


def seed():
    db: Session = next(iter([SyncSessionLocal()]))
    try:
        # Check if already seeded
        if db.query(Customer).filter_by(email="operator@example.com").first():
            print("Demo data already exists. Skipping.")
            return

        # Customer
        customer = Customer(
            name="Alex Operator",
            email="operator@example.com",
            phone="555-555-0142",
            company_name="Example Laundromat LLC",
            timezone="America/New_York",
        )
        db.add(customer)
        db.flush()

        # Locations
        loc_main = Location(
            customer_id=customer.id, name="Main St Store",
            address="100 Main St", city="Springfield", state="IL", zip_code="62701",
            inbound_email="demo-main@ingest.laundromatops.com",
        )
        loc_west = Location(
            customer_id=customer.id, name="Westside Store",
            address="200 Oak Ave", city="Springfield", state="IL", zip_code="62701",
            inbound_email="demo-west@ingest.laundromatops.com",
        )
        db.add_all([loc_main, loc_west])
        db.flush()

        # Machines for Main St
        machines = []
        for i in range(1, 25):
            machines.append(Machine(
                location_id=loc_main.id,
                machine_type=MachineType.washer if i <= 14 else MachineType.dryer,
                label=f"{'W' if i <= 14 else 'D'}-{i:02d}",
                manufacturer="Speed Queen" if i % 3 != 0 else "Dexter",
                gallons_per_cycle=18.5 if i <= 14 else None,
                avg_cycle_price=3.50 if i <= 14 else 2.00,
            ))
        db.add_all(machines)

        # Data sources
        for loc in [loc_main, loc_west]:
            db.add_all([
                DataSource(location_id=loc.id, source_type=SourceType.utility_water, provider_name="City Water Department"),
                DataSource(location_id=loc.id, source_type=SourceType.utility_gas, provider_name="City Gas Co"),
                DataSource(location_id=loc.id, source_type=SourceType.utility_electric, provider_name="City Electric Co"),
                DataSource(location_id=loc.id, source_type=SourceType.card_system, provider_name="FasCard"),
                DataSource(location_id=loc.id, source_type=SourceType.bank_deposit, provider_name="Example Bank"),
                DataSource(location_id=loc.id, source_type=SourceType.payroll, provider_name="Gusto"),
            ])

        # Location config
        for loc in [loc_main, loc_west]:
            configs = [
                ("machine_mix", {"washers": 14, "dryers": 10, "soap_vend": 2}),
                ("avg_gallons_per_cycle", {"default": 18.5}),
                ("avg_cycle_price", {"washer_avg": 3.50, "dryer_avg": 2.00}),
                ("bank_deposit_lag_days", {"typical": 1, "max": 3}),
                ("card_system_fee_pct", {"processing_fee": 0.05}),
                ("anomaly_thresholds", {"cycle_variance_pct": 15, "revenue_variance_pct": 10, "pattern_zscore": 2.5}),
                ("operating_hours", {"open": "06:00", "close": "22:00"}),
            ]
            for key, value in configs:
                db.add(LocationConfig(
                    location_id=loc.id, config_key=key, config_value=value,
                    effective_from=date(2025, 10, 1),
                ))

        db.flush()

        # Generate 6 months of synthetic readings (Nov 2025 - Apr 2026)
        for loc in [loc_main, loc_west]:
            base_cycles = 3200 if loc == loc_main else 2400  # monthly baseline
            for month_offset in range(6):
                m_start = date(2025, 11, 1) + timedelta(days=30 * month_offset)
                m_end = date(2025, 11, 30) + timedelta(days=30 * month_offset)
                noise = lambda base, pct=0.08: base * (1 + random.uniform(-pct, pct))

                cycles = int(noise(base_cycles))
                gallons_per_cycle = 18.5
                water_gallons = cycles * gallons_per_cycle * random.uniform(0.95, 1.05)
                washer_revenue = cycles * 3.50
                dryer_cycles = int(cycles * 0.7)
                dryer_revenue = dryer_cycles * 2.00
                total_card_revenue = washer_revenue + dryer_revenue
                processing_fee = total_card_revenue * 0.05
                bank_deposits = total_card_revenue - processing_fee

                # Introduce some shrinkage (~5-12% on some months)
                shrinkage_factor = random.choice([1.0, 1.0, 0.95, 0.92, 0.88, 1.0])
                card_cycles_reported = int(cycles * shrinkage_factor)
                card_revenue_reported = card_cycles_reported * 3.50 + int(dryer_cycles * shrinkage_factor) * 2.00

                readings = [
                    # Water utility
                    (SourceType.utility_water, MetricType.water_gallons, water_gallons),
                    (SourceType.utility_water, MetricType.water_cost, water_gallons * 0.012),
                    # Gas utility
                    (SourceType.utility_gas, MetricType.gas_therms, noise(180)),
                    (SourceType.utility_gas, MetricType.gas_cost, noise(180) * 1.15),
                    # Electric utility
                    (SourceType.utility_electric, MetricType.electric_kwh, noise(4200)),
                    (SourceType.utility_electric, MetricType.electric_cost, noise(4200) * 0.14),
                    # Card system (with shrinkage applied)
                    (SourceType.card_system, MetricType.card_cycles, card_cycles_reported),
                    (SourceType.card_system, MetricType.card_revenue, card_revenue_reported),
                    # Bank deposits (match card after fees, with slight lag noise)
                    (SourceType.bank_deposit, MetricType.bank_deposit_total, card_revenue_reported * 0.95 * random.uniform(0.98, 1.02)),
                    (SourceType.bank_deposit, MetricType.bank_deposit_count, random.randint(20, 25)),
                    # Payroll
                    (SourceType.payroll, MetricType.payroll_hours, noise(320)),
                    (SourceType.payroll, MetricType.payroll_cost, noise(320) * 14.50),
                    (SourceType.payroll, MetricType.payroll_headcount, random.choice([3, 4, 4])),
                ]

                for source, metric, value in readings:
                    db.add(NormalizedReading(
                        location_id=loc.id,
                        source_type=source,
                        metric=metric,
                        value=round(value, 4),
                        period_start=m_start,
                        period_end=m_end,
                        granularity=Granularity.monthly,
                        confidence_score=round(random.uniform(0.85, 1.0), 2),
                    ))

        db.commit()
        print(f"Seeded: 1 customer, 2 locations, {len(machines)} machines, 6 months of readings")

    except Exception as e:
        db.rollback()
        print(f"Error seeding: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
