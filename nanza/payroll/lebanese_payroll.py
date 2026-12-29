"""Lebanese payroll rules (salary tax, exemptions, NSSF) as effective-dated periods.

Sources checked September 2026: Budget Law 324/2024 (brackets and family deductions), Decree
12966/2024 (transport LBP 450,000/day private sector), MoF Decision 1195 (tax rounded up to
LBP 10,000 from 25-11-2024), CNSS Memo 801 (minimum wage LBP 28M from 01-08-2025), Decree 887 of 14-08-2025 (Official Gazette 21-08-2025, NSSF Memo 805)
(sickness/maternity ceiling LBP 120M from 01-08-2025), Decrees 12599/12772 (2024 family benefits), Decree 422 /
Memo 793 (family ceiling LBP 18M and revised benefits from 01-07-2025), and Decree 2923 /
Memo 831 (family ceiling LBP 28M and revised benefits from 01-05-2026), Decree 4506 (family benefits, January 2027).
Decree 4021 (transport: 5 litres of gasoline a day, LBP 500,000 to 800,000, from 22-10-2026) changes every month: it is entered
with Law Update > Transport of the month.

The CNSS Social Security Law delegates contribution rates to implementing decrees; the rates below
are configurable and must be checked against the applicable CNSS decree and worker category before
filing. These periods are a payroll aid, not official MoF/CNSS declarations."""
from __future__ import annotations

BRACKETS_2024 = [[360000000, .02], [900000000, .04], [1800000000, .07], [3600000000, .11], [7200000000, .15], [13500000000, .20], [None, .25]]

# 2.9.92: Budget Law 2026 (Law 40, Official Gazette 10-02-2026) Art. 26: food allowance LBP 300,000 a working day.
# Read here as the exempt limit of "Food - not taxable" (the part above it is moved to "Food - taxable"); to confirm with the tax adviser.
FOOD_DAILY_EXEMPT = ("2026-02-10", 300000)

BASE = {"tax_brackets": BRACKETS_2024, "single_allowance": "450000000", "spouse_allowance": "225000000", "child_allowance": "45000000", "max_children_deduction": "5",
        "employee_nssf_rate": "0.03", "medical_rate": "0.08", "family_rate": "0.06", "end_service_rate": "0.085", "end_service_ceiling": "0",
        "transport_daily_exempt": "450000", "default_transport_days": "26", "schooling_annual_exempt": "6000000", "schooling_max_children": "3",
        "schooling_public_child": "0", "schooling_public_cap": "0",
        "schooling_private_child": "0", "schooling_private_cap": "0",
        "tax_rounding": "0", "minimum_wage": "18000000", "family_allowance_spouse": "600000", "family_allowance_child": "330000",
                "family_allowance_cap": "2250000", "family_allowance_max_children": "5"}

# NSSF monthly family-benefit amounts (LBP). These are separate from the annual salary-tax deductions.
FAMILY_ALLOWANCE_PERIODS = (
    ("2024-01-01", "2025-06-30", "600000", "330000", "2250000"),
    ("2025-07-01", "2026-04-30", "1200000", "660000", "4500000"),
    ("2026-05-01", "2026-12-31", "2100000", "1155000", "7875000"),
    ("2027-01-01", None, "3000000", "1600000", "11000000"),
)

# (date_from, changes compared with the previous period)
PERIODS = [
    ("2024-01-01", {"employee_ceiling": "45000000", "medical_ceiling": "45000000", "family_ceiling": "12000000", "minimum_wage": "9000000"}),
    ("2024-04-01", {"employee_ceiling": "90000000", "medical_ceiling": "90000000", "minimum_wage": "18000000"}),
    ("2024-04-18", {"schooling_public_child": "4000000", "schooling_public_cap": "12000000",
                    "schooling_private_child": "12000000", "schooling_private_cap": "36000000"}),
    ("2024-11-25", {"tax_rounding": "10000"}),
    ("2025-07-01", {"family_ceiling": "18000000", "family_allowance_spouse": "1200000", "family_allowance_child": "660000", "family_allowance_cap": "4500000"}),
    ("2025-08-01", {"employee_ceiling": "120000000", "medical_ceiling": "120000000", "minimum_wage": "28000000"}),
    ("2025-09-04", {"schooling_public_child": "4000000", "schooling_public_cap": "12000000",
                    "schooling_private_child": "12000000", "schooling_private_cap": "36000000"}),
    ("2026-05-01", {"family_ceiling": "28000000", "family_allowance_spouse": "2100000", "family_allowance_child": "1155000", "family_allowance_cap": "7875000"}),
    ("2026-07-16", {"schooling_public_child": "12000000", "schooling_public_cap": "36000000",
                    "schooling_private_child": "36000000", "schooling_private_cap": "108000000"}),
    # Decree 4506 of December 2026 (amounts); from 01-01-2027, contribution ceilings unchanged (NSSF Memo 866 of 28-12-2026 in the press; ceiling confirmed by the owner)
    ("2027-01-01", {"family_allowance_spouse": "3000000", "family_allowance_child": "1600000", "family_allowance_cap": "11000000"}),
]


def official_periods():
    values = dict(BASE); result = []
    for index, (date_from, changes) in enumerate(PERIODS):
        values.update(changes)
        date_to = None
        if index + 1 < len(PERIODS):
            from datetime import datetime, timedelta
            date_to = (datetime.strptime(PERIODS[index + 1][0], "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        result.append({**values, "date_from": date_from, "date_to": date_to})
    return result
