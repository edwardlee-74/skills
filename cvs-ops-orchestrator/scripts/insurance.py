#!/usr/bin/env python3
"""4대보험료 계산 (소유: 인사 AGENT / 필수 검토: 법률 AGENT → Red Team).

회계 AGENT는 이 스크립트를 실행하지 않고 결과 원장(insurance_YYYY-MM.csv)만 읽는다 (중복 계산 금지).

입력
  --payroll  payroll.py 가 만든 급여대장 CSV (gross_pay, contract_weekly_hours, hire_date, contract_end 사용)
  --members  (선택) employee_id,age,hired_after_65,pension_exempt,health_exempt,employment_exempt
             — 법률 AGENT 검토 후 확정한 개별 판정을 입력 (Y/N). 자동 판정보다 우선한다.
가입 판정 (근거: references/legal/insurance.md) — 보험별로 가입(apply)/제외(exempt)/판단 필요(review)
  - 국민연금 I-01·I-02: 60세 이상 제외. 월 60h 미만은 제외, 단 월 소득이 고시금액 이상이면 가입
  - 건강보험 I-04: 월 60h 미만 제외
  - 고용보험 I-05·I-07: 단시간(2026년 시간 기준, 2027년 보수 기준)이라도 3개월 이상 계속 근로하면 가입
  - 산재보험 I-08: 전원 가입
  - '판단 필요'는 보험료를 0으로 두되 review 열과 '가입 시 추가 부담액'으로 드러낸다 (조용히 제외하지 않음)
보험료
  - 보수월액 ≈ 당월 과세 급여(gross_pay). 비과세 수당이 있으면 급여대장에서 별도 차감 필요.
  - 국민연금은 기준소득월액 상·하한 적용, 항목별 10원 미만 절사
"""
from __future__ import annotations

import argparse

from calendar import monthrange
from datetime import date, timedelta

from _common import (add_months, emit, floor_to, load_rates, parse_date, pension_base_limits, read_csv,
                     unverified_sections, write_csv)

SECTIONS = ["national_pension", "health_insurance", "long_term_care",
            "employment_insurance", "industrial_accident", "coverage"]


INSURANCES = ("pension", "health", "employment")


def judge(gross: int, weekly_hours: float | None, rates: dict, member: dict | None = None,
          month: str | None = None, hire: str = "", contract_end: str = "") -> dict[str, tuple[str, str]]:
    """보험별 (apply|exempt|review, 사유)."""
    member = member or {}
    cov = rates["coverage"]
    age = int(member["age"]) if member.get("age") else None
    r: dict[str, tuple[str, str]] = {}

    # 월 소정근로시간 구간: 주 15h 미만인데 월 환산 60h 이상이면 해석이 갈린다 (I-17)
    monthly = weekly_hours * 365 / 7 / 12 if weekly_hours is not None else None
    if monthly is None:
        hours, why = "review", "계약 주 소정근로시간 없음"
    elif monthly < cov["monthly_hours"]:
        hours, why = "short", f"월 소정근로 {monthly:.1f}h"
    elif weekly_hours < cov["weekly_hours"]:
        hours, why = "review", f"주 {weekly_hours:g}h=월 {monthly:.1f}h 경계(I-17)"
    else:
        hours, why = "full", ""
    base = {"short": "exempt", "review": "review", "full": "apply"}[hours]

    if age is not None and age >= 60:
        r["pension"] = ("exempt", "60세 이상(I-01)")
    elif age is not None and age < 18:
        r["pension"] = ("review", "18세 미만은 본인 의사 확인(I-01)")
    elif hours != "full" and gross >= cov["pension_income_threshold"]:
        r["pension"] = ("apply", "월 소득이 고시금액 이상(I-02)")
    else:
        r["pension"] = (base, why)
    r["health"] = (base, why)

    # 고용보험: 단시간·저보수라도 3개월 이상 계속 근로하면 적용
    if cov["employment_basis"] == "income":
        below, reason = gross < cov["employment_income_threshold"], "보수가 소득기준 미만(I-07)"
        if hours == "full" and hire and hire < "2027-01-01":
            below = False      # 종전 기준으로 이미 가입한 사람은 이직 전까지 자격 유지 (I-07)
    else:
        below = None if weekly_hours is None else hours != "full"
        reason = why
    if below is False:
        r["employment"] = ("apply", "")
    elif not hire or not month:
        r["employment"] = ("review", "입사일 없음 — 3개월 계속근로 확인(I-05)")
    else:
        y, m = map(int, month.split("-"))
        horizon = parse_date(contract_end) if contract_end else date(y, m, monthrange(y, m)[1])
        if horizon + timedelta(days=1) >= add_months(parse_date(hire), 3):
            r["employment"] = ("apply", "3개월 이상 계속근로(I-05)")
        elif contract_end:
            r["employment"] = ("exempt", f"{reason}, 계약 3개월 미만")
        else:
            r["employment"] = ("review", f"{reason}, 근속 3개월 미만 — 계약기간 확인(I-05)")

    for k in INSURANCES:  # 법률 AGENT 확정값이 우선
        v = member.get(f"{k}_exempt", "").upper()
        if v in ("Y", "N"):
            r[k] = ("exempt" if v == "Y" else "apply", "법률 검토 확정값")
    return r


def _premiums(gross: int, rates: dict, month: str | None, hired_after_65: bool) -> dict[str, dict[str, int]]:
    np_, hi, ltc, ei = (rates[k] for k in ("national_pension", "health_insurance", "long_term_care", "employment_insurance"))
    lo, hi_cap = pension_base_limits(np_, month)
    base = min(max(gross, lo), hi_cap)
    he, hr = floor_to(gross * hi["employee_rate"], 10), floor_to(gross * hi["employer_rate"], 10)
    ui_e, ui_r = (0, 0) if hired_after_65 else (ei["employee_rate"], ei["employer_rate"])  # I-06
    return {
        "pension": {"pension_employee": floor_to(base * np_["employee_rate"], 10),
                    "pension_employer": floor_to(base * np_["employer_rate"], 10)},
        "health": {"health_employee": he, "health_employer": hr,
                   "ltc_employee": floor_to(he * ltc["rate_of_health_premium"], 10),
                   "ltc_employer": floor_to(hr * ltc["rate_of_health_premium"], 10)},
        "employment": {"employment_employee": floor_to(gross * ui_e, 10),
                       "employment_employer": floor_to(gross * (ui_r + ei["employer_stability_rate"]), 10)},
    }


def calc_one(gross: int, weekly_hours: float | None, rates: dict, member: dict | None = None,
             month: str | None = None, hire: str = "", contract_end: str = "") -> dict:
    status = judge(gross, weekly_hours, rates, member, month, hire, contract_end)
    prem = _premiums(gross, rates, month, (member or {}).get("hired_after_65", "").upper() == "Y")
    r: dict = {"gross_pay": gross}
    extra = 0
    for k in INSURANCES:
        applies = status[k][0] == "apply"
        for col, v in prem[k].items():
            r[col] = v if applies else 0
            if status[k][0] == "review" and col.endswith("_employer"):
                extra += v
    ia = rates["industrial_accident"].get("employer_rate")
    r["industrial_employer"] = None if ia is None else floor_to(gross * ia, 10)
    r["employee_total"] = sum(v for k, v in r.items() if k.endswith("_employee"))
    r["employer_total"] = sum(v or 0 for k, v in r.items() if k.endswith("_employer"))
    r["exemptions"] = ",".join(k for k in INSURANCES if status[k][0] == "exempt")
    r["review"] = "; ".join(f"{k}: {status[k][1]}" for k in INSURANCES if status[k][0] == "review")
    r["employer_extra_if_applied"] = extra
    return r


def calc_row(p: dict, rates: dict, member: dict | None = None) -> dict:
    """급여대장 한 행 → 보험료. insurance.py와 verify.py가 같은 입력 해석을 쓰도록 한 곳에 둔다."""
    wh = p.get("contract_weekly_hours")
    return calc_one(int(p["gross_pay"]), float(wh) if wh else None, rates, member,
                    p["month"], p.get("hire_date", ""), p.get("contract_end", ""))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--payroll", required=True)
    ap.add_argument("--members")
    ap.add_argument("--rates")
    ap.add_argument("--out")
    a = ap.parse_args()
    payroll = read_csv(a.payroll)
    rates = load_rates(a.rates, payroll[0]["month"] if payroll else None)
    members = {m["employee_id"]: m for m in read_csv(a.members)} if a.members else {}
    rows = []
    for p in payroll:
        r = calc_row(p, rates, members.get(p["employee_id"]))
        rows.append({"month": p["month"], "employee_id": p["employee_id"], **r})
    if a.out:
        write_csv(a.out, rows)
    emit({
        "employees": len(rows),
        "employee_total": sum(r["employee_total"] for r in rows),
        "employer_total": sum(r["employer_total"] for r in rows),
        "industrial_not_set": rates["industrial_accident"].get("employer_rate") is None,
        "review_needed": {r["employee_id"]: r["review"] for r in rows if r["review"]},
        "employer_extra_if_applied": sum(r["employer_extra_if_applied"] for r in rows),
        "unverified_rates": unverified_sections(rates, SECTIONS),
        "requires_review": ["legal: 단시간 근로자 가입 예외·두루누리 지원 대상 여부", "red-team: verify.py insurance"],
        "rows": rows,
    })


if __name__ == "__main__":
    main()
