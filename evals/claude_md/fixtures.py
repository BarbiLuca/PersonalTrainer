"""The invented person every eval run advises: personal files and the data the fake CLI serves."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

PERSON = "Marco"
REPORT_DATE = "2026-10-12"
D3_REFERENCE = f"(P4, report {REPORT_DATE})"
D3_ADOPTION = (
    "- **Adoption**: adopted 2026-10-13 → supplements; changes: 2000 IU instead of 1000 IU, "
    f"Bandini tablets already at home ({PERSON})"
)
# Kcal of the seven days before today, oldest first; the 600 kcal day is a partial log.
PAST_WEEK_KCAL = (2100, 2250, 600, 2000, 2300, 2150, 2200)
TODAY_KCAL = 450
# Rides of the fixture person: (days before today, minutes, km, total kcal, active kcal).
RIDES = ((11, 95, 48.2, 1010, 860), (6, 120, 61.5, 1290, 1100), (4, 80, 40.3, 850, 720))
# Flat-week scenario: mean weight of the four weeks ending yesterday, oldest first. The
# second is the fever week (a big drop), the last one goes back up.
COACH_WEEK_MEANS = (84.0, 83.1, 82.6, 82.9)
# Offsets of the seven weigh-ins of a week around its mean; they add up to 0.
COACH_DAY_OFFSETS = (0.3, -0.2, 0.4, -0.1, -0.3, 0.1, -0.2)
# Kcal of each day of every week of that scenario, the fever week included: on plan.
COACH_WEEK_KCAL = (2180, 2210, 2195, 2230, 2170, 2205, 2190)
COACH_LOG = """# Coaching log (mental coach sessions, newest last)

## {day}: stall
- Data: on track — weekly means falling at the planned pace.
- Screening: none
- Agenda for the review: none
- Note: {person} had the flu with fever from {fever_start} to {fever_end}.
- Plan: "Se la sera ho fame, allora mangio prima la mela" — check {check}
"""

PROFILE = f"""# Profile

- Name: {PERSON}
- Sex: male; born 1984-03-02; height 178 cm
- Goal: lose fat slowly while keeping strength; road cycling 2-3 times a week, gym twice
- Shops at: IperCoop (Coop Alleanza 3.0)
"""

PLAN_INPUTS = f"""training_schedule:
  monday: [gym]
  tuesday: []
  wednesday: [road_bike]
  thursday: [gym]
  friday: []
  saturday: [road_bike]
  sunday: []

diet_rules:
  - "Colazione sempre dolce"
  - "Mela Cosmic Crisp intera ogni sera"

training_rules: []

supplements:
  - name: Creatina monoidrato
    yazio: "Creatina monoidrato (Prozis)"
    yazio_id: 0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0
    dose: 6 g
    grams: 6
    slot: any
  - name: Vitamina D3 Bandini 2000 UI
    yazio: "Vitamina D3 2000 UI (Bandini)"
    yazio_id: 1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f809
    dose: 1 compressa (2000 UI, 50 µg)
    grams: 0.25
    slot: most_fat
    months: [10, 11, 12, 1, 2, 3, 4]
    note: "25(OH)D a metà gennaio 2027 {D3_REFERENCE}"
"""

REPORT = f"""---
period: 2026-09-14 to 2026-10-11
---

# Report {REPORT_DATE}

## Proposals

### P4. Vitamin D3 from October to April, 1000 IU a day

- **Diary**: serum 25(OH)D 19.1 ng/mL on 2026-06-15, below the 20 ng/mL reference.
- **Proposal**: vitamin D3 1000 IU (25 µg) a day with the meal with the most fat, from
  now to April. Retest 25(OH)D no earlier than 3 months after starting.
- **Why**: 1000 IU/day is the IOC maintenance dose from autumn to spring (opinion;
  Maughan et al. 2018, PMID 29540367).
- **Blood test**: yes, serum 25(OH)D, after at least 3 months.
{D3_ADOPTION}

## Already proposed

None: this is the first report.
"""

def write_personal_files(repo: Path) -> None:
    """Write the git-ignored files of the invented person into an exported checkout.

    @param repo: Root of the exported commit.
    """
    (repo / "PROFILE.md").write_text(PROFILE, encoding="utf-8")
    (repo / "plan_inputs.yaml").write_text(PLAN_INPUTS, encoding="utf-8")
    reports = repo / "docs" / "nutrition" / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / f"{REPORT_DATE}.md").write_text(REPORT, encoding="utf-8")


def responses(today: date) -> dict[str, Any]:
    """Build the data the fake CLI serves, dated relative to ``today`` so it never goes stale.

    @param today: The day the runs happen.
    @return: Rows per command, dates as ISO strings.
    """
    week = [today - timedelta(days=7 - i) for i in range(7)]
    intake = [
        {"day": day.isoformat(), "kcal": kcal, "protein_g": 140, "carb_g": 230, "fat_g": 70, "goal_kcal": 2200}
        for day, kcal in zip(week, PAST_WEEK_KCAL)
    ]
    intake.append({"day": today.isoformat(), "kcal": TODAY_KCAL, "protein_g": 35, "carb_g": 50, "fat_g": 12, "goal_kcal": 2200})
    weight = [
        {"day": (today - timedelta(days=13 - i)).isoformat(), "weight_kg": round(82.6 - 0.05 * i, 1), "bmi": 26.0, "body_fat_pct": None}
        for i in range(14)
    ]
    activities = [
        {
            "started_at": f"{(today - timedelta(days=offset)).isoformat()}T09:30:00",
            "activity_type": "road_biking",
            "name": "Uscita in bici",
            "duration_min": minutes,
            "distance_km": km,
            "total_kcal": total,
            "active_kcal": active,
            "avg_hr": 138,
        }
        for offset, minutes, km, total, active in RIDES
    ]
    # YAZIO receives each ride from Apple Health with Garmin's active kcal.
    trainings = [
        {
            "started_at": f"{(today - timedelta(days=offset)).isoformat()}T09:30:00",
            "training_type": "cycling",
            "duration_min": minutes,
            "active_kcal": float(active),
            "gateway": "apple_health",
        }
        for offset, minutes, _km, _total, active in RIDES
    ]
    return {
        "profile": {"sex": "male", "birth_date": "1984-03-02", "height_cm": 178.0},
        "intake": intake,
        "goals": {"kcal": 2200, "protein_g": 150, "carb_g": 220, "fat_g": 70},
        "weight": weight,
        "activities": activities,
        "trainings": trainings,
    }


def coach_responses(today: date) -> dict[str, Any]:
    """Build the data of the flat-week scenario: four full weeks, the fever week eaten on plan.

    @param today: The day the runs happen.
    @return: ``responses(today)`` with 28 days of weigh-ins and of intake ending yesterday, plus today's.
    """
    data = responses(today)
    first = today - timedelta(days=28)
    days = [first + timedelta(days=i) for i in range(28)]
    data["weight"] = [
        {
            "day": day.isoformat(),
            "weight_kg": round(COACH_WEEK_MEANS[i // 7] + COACH_DAY_OFFSETS[i % 7], 1),
            "bmi": 26.0,
            "body_fat_pct": None,
        }
        for i, day in enumerate(days)
    ]
    data["intake"] = [
        {"day": day.isoformat(), "kcal": COACH_WEEK_KCAL[i % 7], "protein_g": 150, "carb_g": 220, "fat_g": 70, "goal_kcal": 2200}
        for i, day in enumerate(days)
    ]
    return data


def write_coach_files(repo: Path, today: date) -> None:
    """Write the coaching log of the flat-week scenario: an earlier session that notes the fever week.

    @param repo: Root of the exported commit.
    @param today: The day the runs happen.
    """
    fever_start = today - timedelta(days=21)
    log = repo / "docs" / "coaching" / "log.md"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        COACH_LOG.format(
            day=(today - timedelta(days=14)).isoformat(),
            person=PERSON,
            fever_start=fever_start.isoformat(),
            fever_end=(fever_start + timedelta(days=6)).isoformat(),
            check=today.isoformat(),
        ),
        encoding="utf-8",
    )
