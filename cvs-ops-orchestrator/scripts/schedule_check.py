#!/usr/bin/env python3
"""근무스케줄 사전 점검 (추가 제안 ③ — 인사 AGENT 하위 기능).

근무표(확정 전 계획 또는 실적)를 넣으면 비용·법적 의무가 바뀌는 '경계선'을 미리 경보한다.
  1) 상시근로자수 (근로기준법 시행령 제7조의2): 연인원 ÷ 가동일수, 5인 기준 판정
  2) 직원별 주간 근로시간 — 15h 경계(주휴·퇴직금·4대보험 영향), 40h 초과
  3) 입사 1년 도래 예정자 (퇴직금·연차 발생 대비)

입력: --shifts shifts.csv, --month YYYY-MM, [--employees employees.csv], [--as-of YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, timedelta

from _common import emit, load_rates, parse_date, read_csv
from payroll import shift_hours, week_key


def regular_headcount(shifts: list[dict], month: str, threshold: int = 5) -> dict:
    """달력상 해당 월로 근사 산정. 법령 기준은 '사유 발생일 전 1개월'이므로(교재 L-22)
    경계선이면 그 기간의 근무기록만 넣어 다시 산정한다."""
    y, m = map(int, month.split("-"))
    daily: dict[date, set[str]] = defaultdict(set)
    for sh in shifts:
        d = parse_date(sh["date"])
        if (d.year, d.month) == (y, m):
            daily[d].add(sh["employee_id"])
    op_days = len(daily)
    if op_days == 0:
        return {"headcount": 0.0, "operating_days": 0, "person_days": 0, "five_or_more": False}
    person_days = sum(len(v) for v in daily.values())
    hc = person_days / op_days
    below_days = sum(1 for v in daily.values() if len(v) < threshold)
    # 시행령 제7조의2②: 평균이 기준 미만이어도 기준 미달일수가 가동일수의 1/2 미만이면 적용 사업장
    #                    평균이 기준 이상이어도 기준 미달일수가 1/2 이상이면 미적용
    five_or_more = below_days < op_days / 2
    return {
        "headcount": round(hc, 2), "operating_days": op_days, "person_days": person_days,
        "days_below_threshold": below_days, "five_or_more": five_or_more,
        "note": "판정 결과는 시행령 제7조의2② 기준. 평균값과 판정이 다르면 법률 AGENT 확인",
    }


def weekly_alerts(shifts: list[dict], rates: dict) -> list[dict]:
    lr = rates["labor_rules"]
    weekly: dict[tuple[str, date], float] = defaultdict(float)
    for sh in shifts:
        h, _ = shift_hours(sh, lr["night_start"], lr["night_end"])
        weekly[(sh["employee_id"], week_key(parse_date(sh["date"])))] += h
    alerts = []
    lo = lr["weekly_holiday_min_hours"]
    for (eid, wk), h in sorted(weekly.items()):
        if lo - 2 <= h < lo:
            alerts.append({"employee_id": eid, "week_ending": str(wk), "hours": round(h, 2),
                           "level": "info", "msg": f"주 {lo}h 직전 — 1~2h 추가 시 주휴·퇴직금 요건 발생"})
        elif h >= lo and h < lo + 2:
            alerts.append({"employee_id": eid, "week_ending": str(wk), "hours": round(h, 2),
                           "level": "warn", "msg": f"주 {lo}h 이상 — 주휴수당 대상 (근로계약 시간과 일치 확인)"})
        if h > lr["weekly_full_hours"]:
            alerts.append({"employee_id": eid, "week_ending": str(wk), "hours": round(h, 2),
                           "level": "warn", "msg": "주 40h 초과 — 연장근로 (5인 이상이면 가산, 주 52h 한도)"})
    return alerts


def anniversary_alerts(employees: list[dict], as_of: date, horizon_days: int = 60) -> list[dict]:
    out = []
    for e in employees:
        if not e.get("hire_date"):
            continue
        hd = parse_date(e["hire_date"])
        try:
            one_year = hd.replace(year=hd.year + 1)
        except ValueError:  # 2/29 입사
            one_year = hd.replace(year=hd.year + 1, day=28)
        if as_of <= one_year <= as_of + timedelta(days=horizon_days):
            out.append({"employee_id": e["employee_id"], "one_year_date": str(one_year),
                        "msg": "계속근로 1년 도래 — 퇴직금 지급 요건 충족 예정, 연차 발생 확인"})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--shifts", required=True)
    ap.add_argument("--month", required=True)
    ap.add_argument("--employees")
    ap.add_argument("--as-of")
    ap.add_argument("--rates")
    a = ap.parse_args()
    rates = load_rates(a.rates, a.month)
    shifts = read_csv(a.shifts)
    res = {
        "month": a.month,
        "regular_headcount": regular_headcount(shifts, a.month, rates["labor_rules"]["premium_min_employees"]),
        "weekly_alerts": weekly_alerts(shifts, rates),
    }
    if a.employees:
        as_of = parse_date(a.as_of) if a.as_of else date.today()
        res["anniversary_alerts"] = anniversary_alerts(read_csv(a.employees), as_of)
    emit(res)


if __name__ == "__main__":
    main()
