"""수기 계산값과 스크립트 결과 대조 (2026 요율 기준)."""
from datetime import date

from _common import floor_to, load_rates, mask_pii
from calendar_gen import fixed_deadlines, shift_weekend
from insurance import calc_one
from payroll import calc_payroll, shift_hours
from schedule_check import regular_headcount
from severance import calc_severance
from vat import calc_vat
from verify import check_packet

R = load_rates()
EMP = [
    {"employee_id": "A", "name": "가", "hourly_wage": "10320", "contract_weekly_hours": "20", "hire_date": "2026-01-05"},
    {"employee_id": "B", "name": "나", "hourly_wage": "10320", "contract_weekly_hours": "10", "hire_date": "2026-01-05"},
]


def _shift(eid, d, s, e, b=0):
    return {"employee_id": eid, "date": d, "start": s, "end": e, "break_minutes": str(b)}


def test_shift_hours_overnight_with_break():
    worked, night = shift_hours(_shift("C", "2026-11-02", "22:00", "06:00", 60))
    assert worked == 7 and night == 7


def test_shift_hours_day():
    assert shift_hours(_shift("A", "2026-11-02", "09:00", "13:00")) == (4, 0)


def test_weekly_holiday_pay_15h_rule():
    shifts = [_shift("A", f"2026-11-0{d}", "09:00", "13:00") for d in range(2, 7)]   # 월~금 4h = 20h
    shifts += [_shift("B", "2026-11-02", "14:00", "19:00"), _shift("B", "2026-11-03", "14:00", "19:00")]  # 10h
    res = calc_payroll(EMP, shifts, "2026-11", headcount=3, rates=R)
    a, b = (next(r for r in res["ledger"] if r["employee_id"] == k) for k in "AB")
    assert a["base_pay"] == 206_400 and a["weekly_holiday_pay"] == 41_280 and a["gross_pay"] == 247_680
    assert b["weekly_holiday_pay"] == 0 and b["gross_pay"] == 103_200
    assert res["premium_applies"] is False


def test_premium_only_when_five_or_more():
    shifts = [_shift("A", "2026-11-02", "22:00", "06:00", 60)]
    small = calc_payroll(EMP[:1], shifts, "2026-11", 4, R)["ledger"][0]
    big = calc_payroll(EMP[:1], shifts, "2026-11", 6, R)["ledger"][0]
    assert small["premium_pay"] == 0
    assert big["premium_pay"] == floor_to(7 * 10320 * 0.5)   # 야간 7h × 50%


def test_minimum_wage_warning():
    emp = [{**EMP[0], "hourly_wage": "10000"}]
    assert calc_payroll(emp, [], "2026-11", 1, R)["warnings"]


def test_regular_headcount_rule():
    shifts = []
    for d in range(1, 11):          # 10일 중 6일은 5명, 4일은 3명 → 미달일수 4 < 5 → 5인 이상
        n = 5 if d <= 6 else 3
        shifts += [_shift(str(i), f"2026-11-{d:02d}", "09:00", "13:00") for i in range(n)]
    info = regular_headcount(shifts, "2026-11")
    assert info["headcount"] == 4.2 and info["five_or_more"] is True


def test_insurance_regular():
    r = calc_one(2_000_000, 25, R)
    assert r["pension_employee"] == 95_000
    assert r["health_employee"] == 71_900
    assert r["ltc_employee"] == 9_440          # 71,900 × 13.14% = 9,447.66 → 10원 미만 절사
    assert r["employment_employee"] == 18_000
    assert r["employment_employer"] == 23_000  # 0.9% + 0.25%
    assert r["employee_total"] == 194_340 and r["employer_total"] == 199_340
    assert r["industrial_employer"] is None


def test_insurance_short_time_by_insurance():
    """60h 미만이라고 전부 제외하지 않는다 (고용보험법 시행령 제3조②1호, 국민연금법 시행령 제2조4호)."""
    r = calc_one(577_920, 12, R, month="2026-12", hire="2026-01-05")
    assert r["exemptions"] == "pension,health" and r["review"] == ""
    assert r["employment_employee"] == 5_200 and r["employment_employer"] == 6_640
    # 계약기간 3개월 미만이면 고용보험도 제외, 기간을 모르면 판단 필요
    assert calc_one(577_920, 12, R, month="2026-12", hire="2026-12-01", contract_end="2027-01-31")["employer_total"] == 0
    r = calc_one(577_920, 12, R, month="2026-12", hire="2026-12-01")
    assert r["employer_total"] == 0 and "employment" in r["review"] and r["employer_extra_if_applied"] == 6_640
    # 정확히 3개월 계약은 적용
    assert calc_one(577_920, 12, R, month="2026-12", hire="2026-12-01", contract_end="2027-02-28")["employment_employer"] == 6_640


def test_insurance_income_and_boundary():
    r = calc_one(2_200_000, 12, R, month="2026-12", hire="2026-01-05")     # 고시금액 이상 → 연금 가입
    assert r["pension_employee"] == 104_500 and r["health_employee"] == 0
    r = calc_one(577_920, 14, R, month="2026-12", hire="2026-01-05")       # 주14h = 월 60.8h 경계
    assert "pension" in r["review"] and "health" in r["review"] and r["employment_employer"] == 6_640
    r = calc_one(577_920, 14, R, {"pension_exempt": "Y", "health_exempt": "Y"}, "2026-12", "2026-01-05")
    assert r["review"] == "" and r["employer_total"] == 6_640
    assert "pension" in calc_one(577_920, None, R, month="2026-12", hire="2026-01-05")["review"]


def test_insurance_2027_income_basis():
    r27 = load_rates(month="2027-01")
    r = calc_one(800_000, 12, r27, month="2027-01", hire="2027-01-04")
    assert r["employment_employee"] == 7_200                               # 보수 기준 충족 → 근속 무관
    assert "employment" in calc_one(700_000, 12, r27, month="2027-01", hire="2027-01-04")["review"]
    assert calc_one(2_000_000, 25, r27, month="2027-01")["pension_employee"] == 100_000
    kept = calc_one(780_000, 15, r27, month="2027-01", hire="2026-12-01", contract_end="2027-01-31")
    assert kept["employment_employee"] == 7_020                            # 2027년 전 가입자는 자격 유지


def test_rates_follow_payroll_month():
    import pytest
    assert load_rates(month="2027-01")["minimum_wage"]["hourly"] == 10_700
    assert load_rates(month="2026-12")["minimum_wage"]["hourly"] == 10_320
    with pytest.raises(FileNotFoundError):
        load_rates(month="2030-01")


def test_insurance_age():
    r = calc_one(2_000_000, 25, R, {"age": "66", "hired_after_65": "Y"})
    assert r["employment_employee"] == 0 and r["employment_employer"] == 5_000   # 고용안정 0.25%만
    r = calc_one(2_000_000, 25, R, {"age": "61"})
    assert r["pension_employee"] == 0 and r["health_employee"] == 71_900


def test_insurance_pension_floor():
    assert calc_one(300_000, 16, R, month="2026-06")["pension_employee"] == 19_000   # 하한 400,000 × 4.75%
    assert calc_one(300_000, 16, R, month="2026-07")["pension_employee"] == 19_470   # 하한 410,000 × 4.75% = 19,475


def test_severance_uses_ordinary_wage_when_higher():
    r = calc_severance(date(2025, 1, 1), date(2026, 6, 30), 3_000_000, 20, 10320, 4, rates=R)
    assert r["eligible"] and r["service_days"] == 546 and r["three_month_days"] == 91
    assert r["applied_basis"].startswith("통상임금")
    assert r["severance_pay"] == floor_to(41_280 * 30 * 546 / 365)
    assert r["pay_deadline"] == "2026-07-15"   # 퇴직일 7/1, 초일불산입 14일


def test_severance_not_eligible():
    assert calc_severance(date(2026, 1, 1), date(2026, 11, 30), 3_000_000, 20, 10320, 4, rates=R)["severance_pay"] == 0
    assert calc_severance(date(2024, 1, 1), date(2026, 11, 30), 1_000_000, 12, 10320, 2, rates=R)["severance_pay"] == 0


def test_vat_estimate():
    r = calc_vat(110_000_000, 88_000_000, 50_000_000, rates=R)
    assert (r["output_tax"], r["input_tax"], r["card_credit"]) == (10_000_000, 8_000_000, 650_000)
    assert r["estimated_payable"] == 1_350_000


def test_vat_card_credit_cap():
    r = calc_vat(110_000_000, 0, 500_000_000, credit_used_ytd=9_000_000, rates=R)
    assert r["card_credit"] == 1_000_000


def test_calendar_weekend_shift():
    assert shift_weekend(date(2027, 7, 10)) == date(2027, 7, 12)   # 토 → 월
    titles = [e["title"] for e in fixed_deadlines(2027)]
    assert sum("4대보험료 납부" in t for t in titles) == 12
    assert sum("간이지급명세서" in t for t in titles) == 12                  # 2027: 1월(전년 하반기) + 2~12월 매월
    assert sum("간이지급명세서" in e["title"] for e in fixed_deadlines(2026)) == 2


def test_mask_pii():
    assert mask_pii("900101-1234567") == "900101-1******"
    assert mask_pii("110-123-456789") == "110-***-**6789"


def test_packet_gate_blocks_confirm_without_legal(tmp_path):
    import json
    from types import SimpleNamespace
    pk = {"task_id": "T1", "type": "severance", "owner": "hr", "requested_by": "orchestrator",
          "inputs": [], "outputs": [], "evidence": [{"claim": "퇴직금", "source": "severance.py"}],
          "legal_review": {"required": True, "status": "pending"},
          "red_team": {"status": "PASS", "rejections": 0}, "status": "confirmed"}
    f = tmp_path / "p.json"; f.write_text(json.dumps(pk), encoding="utf-8")
    assert check_packet(SimpleNamespace(file=str(f)), R)["verdict"] == "FAIL"
