#!/usr/bin/env python3
"""월 급여 계산 (인사 AGENT 소유, 회계 AGENT는 결과 원장만 참조).

입력
  --employees  employees.csv : employee_id,name,hourly_wage,contract_weekly_hours,hire_date[,bank,account]
  --shifts     shifts.csv    : employee_id,date(YYYY-MM-DD),start(HH:MM),end(HH:MM),break_minutes
  --month      YYYY-MM
  --headcount  상시근로자수 (생략 시 schedule_check.py 방식으로 shifts에서 산정)

규칙 (근거: config/rates_*.yaml labor_rules)
  - 기본급 = 실근로시간 × 시급
  - 주휴수당: 주 소정근로(계약시간, 없으면 실근로) 15h 이상 → min(시간,40)/40×8h × 시급
              주는 월~일, 그 주의 일요일이 속한 달에 지급 (개근 여부는 인사 AGENT가 별도 확인)
  - 연장(일 8h 초과 또는 주 40h 초과)·야간(22~06시) 가산 50%: 상시 5인 이상 사업장만
  - 시급이 최저임금 미만이면 경보
출력: 급여대장 CSV(--out) + 요약 JSON(stdout)
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta

from _common import emit, floor_to, load_rates, parse_date, read_csv, unverified_sections, write_csv


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def shift_hours(row: dict, night_start: str = "22:00", night_end: str = "06:00") -> tuple[float, float]:
    """(근로시간, 야간근로시간). 자정 넘는 근무 지원.
    휴게시간은 근무구간 전체에 비례 배분해 야간시간에서도 같은 비율로 차감한다
    (실제 휴게 시각이 기록돼 있으면 그 기준으로 법률 AGENT가 재검토)."""
    s, e = _minutes(row["start"]), _minutes(row["end"])
    if e <= s:
        e += 24 * 60
    brk = int(row.get("break_minutes") or 0)
    worked = (e - s - brk) / 60
    ns, ne = _minutes(night_start), _minutes(night_end) + 24 * 60
    night = 0
    for offset in (-24 * 60, 0):  # 전날 밤 구간과 당일 밤 구간
        lo, hi = max(s, ns + offset), min(e, ne + offset)
        night += max(0, hi - lo)
    span = e - s
    night = night * (span - brk) / span if span else 0
    return round(worked, 4), round(night / 60, 4)


def week_key(d: date) -> date:
    """해당 주의 일요일 날짜."""
    return d + timedelta(days=6 - d.weekday())


def calc_payroll(employees: list[dict], shifts: list[dict], month: str, headcount: float, rates: dict,
                 premium_applies: bool | None = None) -> dict:
    lr = rates["labor_rules"]
    min_wage = rates["minimum_wage"]["hourly"]
    if premium_applies is None:
        premium_applies = headcount >= lr["premium_min_employees"]
    y, m = map(int, month.split("-"))

    by_emp: dict[str, list[dict]] = defaultdict(list)
    for sh in shifts:
        by_emp[sh["employee_id"]].append(sh)

    ledger, warnings = [], []
    for emp in employees:
        eid = emp["employee_id"]
        wage = float(emp["hourly_wage"])
        contract_wh = float(emp["contract_weekly_hours"]) if emp.get("contract_weekly_hours") else None
        if wage < min_wage:
            warnings.append(f"{eid}: 시급 {wage:,.0f}원 < 최저임금 {min_wage:,}원")

        work_h = night_h = daily_ot = 0.0
        weekly: dict[date, float] = defaultdict(float)
        weekly_daily_ot: dict[date, float] = defaultdict(float)
        for sh in by_emp.get(eid, []):
            d = parse_date(sh["date"])
            h, n = shift_hours(sh, lr["night_start"], lr["night_end"])
            wk = week_key(d)
            weekly[wk] += h
            ot = max(0.0, h - 8)
            weekly_daily_ot[wk] += ot
            if (d.year, d.month) == (y, m):
                work_h += h
                night_h += n
                daily_ot += ot

        # 주휴·주40h 초과 연장: 일요일이 해당 월에 속한 주만 집계
        holiday_h = weekly_ot = 0.0
        for wk, hours in weekly.items():
            if (wk.year, wk.month) != (y, m):
                continue
            base = contract_wh if contract_wh is not None else hours
            if base >= lr["weekly_holiday_min_hours"]:
                holiday_h += min(base, lr["weekly_full_hours"]) / lr["weekly_full_hours"] * 8
            weekly_ot += max(0.0, hours - lr["weekly_full_hours"] - weekly_daily_ot[wk])

        overtime_h = daily_ot + weekly_ot
        base_pay = floor_to(work_h * wage)
        holiday_pay = floor_to(holiday_h * wage)
        premium_pay = floor_to((overtime_h + night_h) * wage * lr["premium_rate"]) if premium_applies else 0
        gross = base_pay + holiday_pay + premium_pay
        ledger.append({
            "month": month, "employee_id": eid, "name": emp.get("name", ""),
            "hourly_wage": int(wage), "work_hours": round(work_h, 2),
            "weekly_holiday_hours": round(holiday_h, 2), "overtime_hours": round(overtime_h, 2),
            "night_hours": round(night_h, 2), "base_pay": base_pay, "weekly_holiday_pay": holiday_pay,
            "premium_pay": premium_pay, "gross_pay": gross,
            # 4대보험 가입 판정용 (소정근로시간 기준 — 계약시간이 없으면 insurance.py가 '판단 필요'로 표시)
            "contract_weekly_hours": contract_wh if contract_wh is not None else "",
            "hire_date": emp.get("hire_date", ""), "contract_end": emp.get("contract_end", ""),
            "work_days": sum(1 for sh in by_emp.get(eid, []) if sh["date"].startswith(month)),
        })

    return {
        "month": month,
        "headcount": headcount,
        "premium_applies": premium_applies,
        "total_gross_pay": sum(r["gross_pay"] for r in ledger),
        "employees": len(ledger),
        "warnings": warnings,
        "unverified_rates": unverified_sections(rates, ["minimum_wage", "labor_rules"]),
        "requires_review": ["legal: 주휴 개근요건·휴게시간 적정성", "red-team: verify.py payroll"],
        "ledger": ledger,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--employees", required=True)
    ap.add_argument("--shifts", required=True)
    ap.add_argument("--month", required=True)
    ap.add_argument("--headcount", type=float)
    ap.add_argument("--rates")
    ap.add_argument("--out", help="급여대장 CSV 경로 (예: store-data/ledger/payroll_2026-11.csv)")
    a = ap.parse_args()

    rates = load_rates(a.rates, a.month)
    shifts = read_csv(a.shifts)
    headcount, premium = a.headcount, None
    if headcount is None:
        from schedule_check import regular_headcount
        info = regular_headcount(shifts, a.month, rates["labor_rules"]["premium_min_employees"])
        headcount, premium = info["headcount"], info["five_or_more"]
    res = calc_payroll(read_csv(a.employees), shifts, a.month, headcount, rates, premium)
    if a.out:
        write_csv(a.out, res["ledger"])
    emit(res)


if __name__ == "__main__":
    main()
