"""Generate the synthetic "messy clinic" sample used by the browser demo.

Everything is fabricated with a fixed seed: no real people, no real records.
The schema looks like a small EMR export, the kind of thing that arrives as
a zip of CSVs at the start of a migration, with deliberate problems planted:

  * appointments reference 3 patients that were deleted (orphans)
  * one patient row was loaded twice (duplicate key)
  * appointment dates mostly ISO, some MM/DD/YYYY from an older system
  * status spelled 'Completed' / 'completed' / 'COMPLETED'
  * stray spaces in patients.province
  * 'N/A' and 'NULL' typed into patients.email
  * prescriptions.prescriber_id points at providers under a role name the
    tool has no naming evidence for (a fair test: it should be a suggestion,
    not an assertion)

Usage:  python scripts/make_demo_data.py   (writes demo/samples/clinic/*.csv)
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo" / "samples" / "clinic"

FIRST = ["Ava", "Liam", "Noah", "Maya", "Arjun", "Sofia", "Wei", "Amara", "Lucas", "Priya", "Omar", "Chloe",
         "Mateo", "Hana", "Ethan", "Zara", "Diego", "Mei", "Isaac", "Leila"]
LAST = ["Nguyen", "Smith", "Patel", "Garcia", "Chen", "Okafor", "Martin", "Singh", "Rossi", "Kim", "Silva",
        "Haddad", "Brown", "Tremblay", "Cohen", "Ali", "Moreau", "Lopez", "Wong", "Fraser"]
PROVINCES = ["ON", "ON", "ON", "QC", "BC", "AB", "MB", "NS"]
SPECIALTIES = ["Family Medicine", "Family Medicine", "Pediatrics", "Cardiology", "Dermatology", "Psychiatry"]
ICD10 = [
    ("J06.9", "Acute upper respiratory infection"), ("I10", "Essential hypertension"),
    ("E11.9", "Type 2 diabetes without complications"), ("M54.5", "Low back pain"),
    ("F41.1", "Generalized anxiety disorder"), ("L20.9", "Atopic dermatitis"),
    ("J45.909", "Asthma, uncomplicated"), ("Z00.00", "General adult medical examination"),
    ("K21.9", "Gastro-esophageal reflux disease"), ("R51", "Headache"),
]
DRUGS = ["Amoxicillin 500mg", "Metformin 500mg", "Lisinopril 10mg", "Salbutamol inhaler", "Sertraline 50mg",
         "Hydrocortisone 1% cream", "Omeprazole 20mg", "Ibuprofen 400mg"]
REASONS = ["Follow-up", "Annual physical", "Cough", "Medication review", "Rash", "Back pain", "Lab results"]


def write(name: str, header: list[str], rows: list[list]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"{name}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def main() -> None:
    rng = random.Random(2026)
    locations = [[1, "Downtown Health Centre", "Toronto"], [2, "Lakeshore Clinic", "Mississauga"],
                 [3, "North York Family Practice", "Toronto"], [4, "Riverside Walk-in", "Ottawa"]]
    providers = []
    for i in range(1, 13):
        providers.append([i, f"Dr. {rng.choice(FIRST)} {rng.choice(LAST)}", SPECIALTIES[i % len(SPECIALTIES)],
                          f"CPSO-{70000 + i * 137}", (i % 4) + 1])
    patients = []
    for i in range(1, 161):
        pid = 1000 + i
        fn, ln = rng.choice(FIRST), rng.choice(LAST)
        dob = date(1940, 1, 1) + timedelta(days=rng.randint(0, 30000))
        prov = rng.choice(PROVINCES)
        if i in (17, 64, 120):
            prov = prov + " "
        email = f"{fn.lower()}.{ln.lower()}{i}@example.org"
        if i % 23 == 0:
            email = rng.choice(["N/A", "NULL"])
        elif i % 11 == 0:
            email = ""
        patients.append([pid, f"MRN{400000 + i * 7}", fn, ln, dob.isoformat(), rng.choice("FM"), prov,
                          f"416-555-{1000 + i:04d}", email, rng.randint(1, 12)])
    patients.append(list(patients[41]))  # double-loaded row
    deleted = {1033, 1077, 1150}
    kept = [p for p in patients if p[0] not in deleted]
    appointments = []
    for i in range(1, 601):
        pid = rng.choice([p[0] for p in patients[:160]])  # includes deleted patients -> orphans
        d = date(2023, 1, 1) + timedelta(days=rng.randint(0, 700))
        ds = d.isoformat() if i % 17 else d.strftime("%m/%d/%Y")
        status = rng.choice(["Completed", "Completed", "Completed", "Cancelled", "No-show", "Booked"])
        if i % 29 == 0:
            status = status.lower()
        if i % 41 == 0:
            status = status.upper()
        appointments.append([50000 + i, pid, rng.randint(1, 12), rng.randint(1, 4), ds, status, rng.choice(REASONS)])
    diagnoses = set()
    for a in appointments:
        if a[5].lower() == "completed":
            for code, _ in rng.sample(ICD10, rng.choice([1, 1, 2])):
                diagnoses.add((a[0], code))
    prescriptions = []
    for i in range(1, 241):
        a = rng.choice(appointments)
        prescriptions.append([9000 + i, a[1], a[2], rng.choice(DRUGS), rng.choice([7, 14, 30, 90]), rng.randint(0, 3)])

    write("locations", ["location_id", "name", "city"], locations)
    write("providers", ["provider_id", "full_name", "specialty", "license_no", "home_location_id"], providers)
    write("patients", ["patient_id", "mrn", "first_name", "last_name", "date_of_birth", "sex", "province",
                       "phone", "email", "primary_provider_id"], kept)
    write("appointments", ["appointment_id", "patient_id", "provider_id", "location_id", "appt_date", "status",
                           "reason"], appointments)
    write("icd10_codes", ["icd10_code", "description"], [list(x) for x in ICD10])
    write("diagnoses", ["appointment_id", "icd10_code"], sorted(diagnoses))
    write("prescriptions", ["rx_id", "patient_id", "prescriber_id", "drug", "days_supply", "refills"], prescriptions)
    print(f"wrote {len(list(OUT.glob('*.csv')))} CSV files to {OUT}")


if __name__ == "__main__":
    main()
