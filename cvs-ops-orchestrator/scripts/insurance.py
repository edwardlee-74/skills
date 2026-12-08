#!/usr/bin/env python3
"""4대보험료 계산 (소유: 인사 AGENT / 필수 검토: 법률 AGENT → Red Team).

회계 AGENT는 이 스크립트를 실행하지 않고 결과 원장(insurance_YYYY-MM.csv)만 읽는다 (중복 계산 금지).

입력
  --payroll  payroll.py 가 만든 급여대장 CSV (gross_pay, monthly_hours_for_insurance 사용)
  --members  (선택) employee_id,age,pension_exempt,health_exempt,employment_exempt
             — 법률 AGENT 검토 후 확정한 개별 예외를 입력 (Y/N)
규칙
  - 보수월액 ≈ 당월 과세 급여(gross_pay). 비과세 수당이 있으면 급여대장에서 별도 차감 필요.
  - 국민연금: 기준소득월액 상·하한 적용, 만 60세 이상 기본 제외
  - 월 소정근로 60시간 미만 → 연금·건강·고용 '가입 제외 후보'로만 표시하고 계산 제외.
    (예외: 3개월 이상 계속근로 등 — 법률 AGENT가 members.csv로 확정)
  - 보험료는 항목별 10원 미만 절사
"""
from __future__ import annotations

import argparse

from _common import emit, floor_to, load_rates, read_csv, unverified_sections, write_csv

SECTIONS = ["national_pension", "health_insurance", "long_term_care",
            "employment_insurance", "industrial_accident"]


def calc_one(gross: int, monthly_hours: float, rates: dict, member: dict | None = None) -> dict:
    member = member or {}
    np_, hi, ltc = rates["national_pension"], rates["health_insurance"], rates["long_term_care"]
    ei, ia = rates["employment_insurance"], rates["industrial_accident"]
    short_time = monthly_hours < 60
    age = int(member["age"]) if member.get("age") else None

    def exempt(key: str, default: bool) -> bool:
        v = member.get(key, "").upper()
        return default if v not in ("Y", "N") else v == "Y"

    pension_ex = exempt("pension_exempt", short_time or (age is not None and age >= 60))
    health_ex = exempt("health_exempt", short_time)
    employ_ex = exempt("employment_exempt", short_time)

    r: dict = {"gross_pay": gross, "short_time_candidate": short_time}
    if pension_ex:
        r.update(pension_employee=0, pension_employer=0)
    else:
        base = min(max(gross, np_["base_floor"]), np_["base_ceiling"])
        r.update(pension_employee=floor_to(base * np_["employee_rate"], 10),
                 pension_employer=floor_to(base * np_["employer_rate"], 10))
    if health_ex:
        r.update(health_employee=0, health_employer=0, ltc_employee=0, ltc_employer=0)
    else:
        he, hr = floor_to(gross * hi["employee_rate"], 10), floor_to(gross * hi["employer_rate"], 10)
        r.update(health_employee=he, health_employer=hr,
                 ltc_employee=floor_to(he * ltc["rate_of_health_premium"], 10),
                 ltc_employer=floor_to(hr * ltc["rate_of_health_premium"], 10))
    if employ_ex:
        r.update(employment_employee=0, employment_employer=0)
    else:
        r.update(employment_employee=floor_to(gross * ei["employee_rate"], 10),
                 employment_employer=floor_to(gross * (ei["employer_rate"] + ei["employer_stability_rate"]), 10))
    if ia.get("employer_rate") is None:
        r["industrial_employer"] = None
    else:
        r["industrial_employer"] = floor_to(gross * ia["employer_rate"], 10)

    r["employee_total"] = sum(r[k] for k in ("pension_employee", "health_employee", "ltc_employee", "employment_employee"))
    r["employer_total"] = sum(r[k] or 0 for k in ("pension_employer", "health_employer", "ltc_employer",
                                                   "employment_employer", "industrial_employer"))
    r["exemptions"] = ",".join(n for n, f in (("pension", pension_ex), ("health", health_ex), ("employment", employ_ex)) if f)
    return r


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--payroll", required=True)
    ap.add_argument("--members")
    ap.add_argument("--rates")
    ap.add_argument("--out")
    a = ap.parse_args()
    rates = load_rates(a.rates)
    members = {m["employee_id"]: m for m in read_csv(a.members)} if a.members else {}
    rows = []
    for p in read_csv(a.payroll):
        r = calc_one(int(p["gross_pay"]), float(p["monthly_hours_for_insurance"]), rates, members.get(p["employee_id"]))
        rows.append({"month": p["month"], "employee_id": p["employee_id"], **r})
    if a.out:
        write_csv(a.out, rows)
    emit({
        "employees": len(rows),
        "employee_total": sum(r["employee_total"] for r in rows),
        "employer_total": sum(r["employer_total"] for r in rows),
        "industrial_not_set": rates["industrial_accident"].get("employer_rate") is None,
        "short_time_candidates": [r["employee_id"] for r in rows if r["short_time_candidate"]],
        "unverified_rates": unverified_sections(rates, SECTIONS),
        "requires_review": ["legal: 단시간 근로자 가입 예외·두루누리 지원 대상 여부", "red-team: verify.py insurance"],
        "rows": rows,
    })


if __name__ == "__main__":
    main()
