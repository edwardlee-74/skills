#!/usr/bin/env python3
"""부가가치세 추정 (소유: 회계 AGENT / 필수 검토: 법률 AGENT(세무) → Red Team).

개인 일반과세자 기준 반기(1기: 1~6월, 2기: 7~12월) 확정신고 납부세액을 '추정'한다.
신고는 반드시 세무대리인 또는 홈택스 신고서 기준으로 하며, 이 결과는 자금계획용이다.

입력 (모두 부가세 포함 금액 또는 공급가액 — --inclusive 로 지정)
  --taxable-sales    과세 매출 (담배·일반상품 등)
  --exempt-sales     면세 매출 (참고용, 세액 계산 제외)
  --taxable-purchases 과세 매입 (세금계산서·카드매입 등 공제 가능분)
  --card-sales       신용카드·현금영수증 매출 (발행세액공제 대상)
  --credit-used-ytd  같은 해 이미 받은 카드발행세액공제액
  --prior-year-sales 직전연도 공급가액 (10억 초과면 카드공제 불가)
  --prepaid          예정고지 납부액 (4월·10월)
"""
from __future__ import annotations

import argparse

from _common import emit, floor_to, load_rates, unverified_sections


def calc_vat(taxable_sales: int, taxable_purchases: int, card_sales: int, inclusive: bool = True,
             exempt_sales: int = 0, credit_used_ytd: int = 0, prior_year_sales: int = 0,
             prepaid: int = 0, rates: dict | None = None, period_end: str = "2026-12-31") -> dict:
    v = (rates or load_rates())["vat"]
    r = v["rate"]
    to_supply = (lambda x: x / (1 + r)) if inclusive else (lambda x: x)
    output_tax = floor_to(to_supply(taxable_sales) * r)
    input_tax = floor_to(to_supply(taxable_purchases) * r)
    eligible = prior_year_sales <= v["card_sales_credit_max_prior_year_sales"] and period_end <= v["card_sales_credit_eligible_until"]
    credit = 0
    if eligible:
        cap_left = max(0, v["card_sales_credit_annual_cap"] - credit_used_ytd)
        credit = min(floor_to(card_sales * v["card_sales_credit_rate"]), cap_left)
    before_credit = output_tax - input_tax
    credit = min(credit, max(0, before_credit))  # 공제는 납부세액을 한도로 함
    payable = before_credit - credit - prepaid
    return {
        "output_tax": output_tax, "input_tax": input_tax, "card_credit": credit,
        "card_credit_eligible": eligible, "prepaid": prepaid,
        "estimated_payable": payable, "exempt_sales_reference": exempt_sales,
        "notes": ["의제매입세액공제·전자신고세액공제·가산세 미반영", "추정치 — 신고서 기준으로 Red Team 대사"],
        "unverified_rates": unverified_sections(rates or load_rates(), ["vat"]),
        "requires_review": ["legal: 세무 항목", "red-team: 재계산"],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--taxable-sales", type=int, required=True)
    ap.add_argument("--taxable-purchases", type=int, required=True)
    ap.add_argument("--card-sales", type=int, default=0)
    ap.add_argument("--exempt-sales", type=int, default=0)
    ap.add_argument("--credit-used-ytd", type=int, default=0)
    ap.add_argument("--prior-year-sales", type=int, default=0)
    ap.add_argument("--prepaid", type=int, default=0)
    ap.add_argument("--exclusive", action="store_true", help="입력 금액이 공급가액(부가세 별도)인 경우")
    ap.add_argument("--period-end", default="2026-12-31")
    ap.add_argument("--rates")
    a = ap.parse_args()
    emit(calc_vat(a.taxable_sales, a.taxable_purchases, a.card_sales, not a.exclusive, a.exempt_sales,
                  a.credit_used_ytd, a.prior_year_sales, a.prepaid, load_rates(a.rates, a.period_end), a.period_end))


if __name__ == "__main__":
    main()
