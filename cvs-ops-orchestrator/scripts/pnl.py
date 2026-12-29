#!/usr/bin/env python3
"""월 손익 분석·비용 통제 (회계 AGENT).

입력: 표준 손익 원장 CSV 여러 개(월별) — ingest.py 산출물
      --payroll-summary / --insurance-summary : 인사 AGENT 산출 JSON (Single Source of Truth)
규칙
  - 기준 = 점주 정산금(owner_settlement). 각 비용 비중 = 비용 / 정산금
  - 인건비·4대보험은 인사 원장 값을 우선 사용. 손익표 값과 다르면 'ssot_mismatch'로 보고(회계가 재계산하지 않음)
  - 경보: thresholds.yaml 의 비중 상한·전월 대비 증감률·순이익률 하한
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict

import yaml

from _common import PKG_ROOT, emit, read_csv

LABELS = {"rent": "임대료", "labor": "인건비", "social_insurance": "4대보험(사업주)", "electricity": "전기료",
          "vat": "부가세", "waste_loss": "폐기·로스", "card_fee": "카드수수료", "supplies": "소모품",
          "telecom": "통신비", "maintenance": "수선비", "other": "기타"}


def load_ledgers(paths: list[str]) -> dict[str, dict[str, dict[str, int]]]:
    data: dict = defaultdict(lambda: defaultdict(dict))
    for p in paths:
        for r in read_csv(p):
            data[r["month"]][r["section"]][r["item"]] = int(float(r["amount"]))
    return data


def analyze(data: dict, month: str, th: dict, payroll_total: int | None = None,
            insurance_employer: int | None = None) -> dict:
    cur = data[month]
    settle = cur["settlement"].get("owner_settlement")
    if not settle:
        raise SystemExit(f"{month}: owner_settlement(점주 정산금) 없음 — ingest 결과 확인")
    exp = dict(cur["expense"])
    mismatch = []
    for key, ssot in (("labor", payroll_total), ("social_insurance", insurance_employer)):
        if ssot is None:
            continue
        if key in exp and exp[key] != ssot:
            mismatch.append({"item": key, "pnl_value": exp[key], "hr_ledger_value": ssot, "diff": exp[key] - ssot})
        exp[key] = ssot

    months = sorted(data)
    prev = data[months[months.index(month) - 1]]["expense"] if months.index(month) > 0 else {}
    total = sum(exp.values())
    net = settle - total
    lines, alerts = [], []
    for k, v in sorted(exp.items(), key=lambda kv: -kv[1]):
        share = v / settle
        mom = (v - prev[k]) / prev[k] if prev.get(k) else None
        lines.append({"item": k, "label": LABELS.get(k, k), "amount": v, "share": round(share, 4),
                      "mom_change": round(mom, 4) if mom is not None else None})
        cap = th.get("share_of_settlement", {}).get(k)
        if cap is not None and share > cap:
            alerts.append(f"{LABELS.get(k, k)} 비중 {share:.1%} > 목표 {cap:.0%}")
        if mom is not None and abs(mom) >= th.get("mom_change_alert", 1):
            alerts.append(f"{LABELS.get(k, k)} 전월 대비 {mom:+.1%} ({prev[k]:,} → {v:,}원)")
    margin = net / settle
    if margin < th.get("net_margin_floor", -1):
        alerts.append(f"순이익률 {margin:.1%} < 하한 {th['net_margin_floor']:.0%}")
    return {
        "month": month, "owner_settlement": settle, "total_expense": total, "net_profit": net,
        "net_margin": round(margin, 4), "settlement_detail": cur["settlement"], "expenses": lines,
        "alerts": alerts, "ssot_mismatch": mismatch,
        "requires_review": ["red-team: verify.py pnl"] + (["legal: 부가세 항목"] if "vat" in exp else []),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ledgers", nargs="+")
    ap.add_argument("--month", required=True)
    ap.add_argument("--payroll-summary", help="payroll.py JSON 출력")
    ap.add_argument("--insurance-summary", help="insurance.py JSON 출력")
    ap.add_argument("--thresholds", default=str(PKG_ROOT / "config" / "thresholds.yaml"))
    ap.add_argument("--out")
    a = ap.parse_args()
    th = yaml.safe_load(open(a.thresholds, encoding="utf-8"))
    pt = json.load(open(a.payroll_summary, encoding="utf-8"))["total_gross_pay"] if a.payroll_summary else None
    ie = json.load(open(a.insurance_summary, encoding="utf-8"))["employer_total"] if a.insurance_summary else None
    emit(analyze(load_ledgers(a.ledgers), a.month, th, pt, ie), a.out)


if __name__ == "__main__":
    main()
