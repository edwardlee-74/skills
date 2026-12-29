#!/usr/bin/env python3
"""퇴직금 산정 (소유: 인사 AGENT / 필수 검토: 법률 AGENT → Red Team).

근거: 근로자퇴직급여 보장법 제4·8조, 근로기준법 제2조(평균임금)·제36조(14일 내 금품청산)
  - 요건: 계속근로 1년 이상 AND 4주 평균 주 소정근로 15시간 이상
  - 평균임금(일) = 퇴직일 이전 3개월 임금총액 ÷ 그 기간 총일수
    (+ 직전 1년 상여금·연차수당의 3/12 가산 — 해당 시 입력)
  - 평균임금이 통상임금(일)보다 적으면 통상임금을 평균임금으로 한다
  - 퇴직금 = 평균임금 × 30 × (재직일수 ÷ 365)

사용 예:
  python3 severance.py --hire 2025-03-02 --leave 2026-11-30 --wages-3m 4200000 \
      --weekly-hours 20 --hourly 10320 --daily-hours 4
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

from _common import emit, floor_to, load_rates, parse_date, unverified_sections


def three_month_days(leave: date) -> int:
    """퇴직일(마지막 근무일 다음날 = 산정사유 발생일) 이전 3개월의 총일수."""
    end = leave  # 산정사유 발생일
    y, m = end.year, end.month - 3
    if m <= 0:
        y, m = y - 1, m + 12
    try:
        start = end.replace(year=y, month=m)
    except ValueError:  # 말일 보정
        start = (end.replace(day=1, year=y, month=m) + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    return (end - start).days


def calc_severance(hire: date, last_work_day: date, wages_3m: int, weekly_hours: float,
                   hourly: float, daily_hours: float, bonus_1y: int = 0, leave_pay_1y: int = 0,
                   rates: dict | None = None) -> dict:
    lr = (rates or load_rates())["labor_rules"]
    leave = last_work_day + timedelta(days=1)  # 퇴직일 = 마지막 근무일 다음날
    service_days = (leave - hire).days
    eligible = service_days >= lr["severance_min_days"] and weekly_hours >= lr["weekly_holiday_min_hours"]
    days3 = three_month_days(leave)
    wage_total = wages_3m + bonus_1y * 3 / 12 + leave_pay_1y * 3 / 12
    avg_daily = wage_total / days3
    ordinary_daily = hourly * daily_hours
    applied = max(avg_daily, ordinary_daily)
    amount = floor_to(applied * 30 * service_days / 365) if eligible else 0
    return {
        "hire_date": str(hire), "last_work_day": str(last_work_day), "retirement_date": str(leave),
        "service_days": service_days, "eligible": eligible,
        "three_month_days": days3, "average_daily_wage": round(avg_daily, 2),
        "ordinary_daily_wage": round(ordinary_daily, 2),
        "applied_daily_wage": round(applied, 2),
        "applied_basis": "평균임금" if avg_daily >= ordinary_daily else "통상임금(평균임금이 더 적음)",
        "severance_pay": amount,
        "pay_deadline": str(leave + timedelta(days=lr["severance_pay_deadline_days"])),  # 초일불산입(민법 제157조)
        "notes": [
            "퇴직소득세 원천징수 별도 (홈택스 퇴직소득세 계산)",
            "퇴직금은 근로자의 IRP 계정으로 이전해 지급 (교재 L-12, 55세 이후 퇴직 등 예외)",
            "주15h 판정은 퇴직 전 4주 평균이 아닌 전체 재직기간 기준 — 기간별 변동 시 법률 AGENT 검토",
            "지급기일 연장은 당사자 합의 필요 (근로기준법 제36조 단서)",
        ],
        "unverified_rates": unverified_sections(rates or load_rates(), ["labor_rules"]),
        "requires_review": ["legal: 필수 (퇴직 처리)", "red-team: 재계산"],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hire", required=True, help="입사일 YYYY-MM-DD")
    ap.add_argument("--leave", required=True, help="마지막 근무일 YYYY-MM-DD")
    ap.add_argument("--wages-3m", type=int, required=True, help="퇴직 전 3개월 임금총액(주휴 포함, 세전)")
    ap.add_argument("--weekly-hours", type=float, required=True)
    ap.add_argument("--hourly", type=float, required=True)
    ap.add_argument("--daily-hours", type=float, required=True, help="1일 소정근로시간 (통상임금 일급 산정)")
    ap.add_argument("--bonus-1y", type=int, default=0)
    ap.add_argument("--leave-pay-1y", type=int, default=0, help="직전 1년 연차수당")
    ap.add_argument("--rates")
    a = ap.parse_args()
    emit(calc_severance(parse_date(a.hire), parse_date(a.leave), a.wages_3m, a.weekly_hours, a.hourly,
                        a.daily_hours, a.bonus_1y, a.leave_pay_1y, load_rates(a.rates, a.leave)))


if __name__ == "__main__":
    main()
