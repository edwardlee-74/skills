#!/usr/bin/env python3
"""재고·발주 AGENT 분석 도구 (추가 제안 ① — 폐기·로스 관리).

입력
  --waste  waste.csv : date,category,item,qty,cost_amount,type(폐기|로스|반품)[,hq_support]
                       hq_support = 본부 폐기지원액(가맹계약 조건에 따름, 없으면 0)
  --sales  (선택) category_sales.csv : month,category,sales_amount
  --month  YYYY-MM
산출: 카테고리별 폐기원가·폐기율(매출 대비), 점주 순부담(폐기 - 본부지원), 상위 품목, 목표 초과 경보,
      발주 조정 후보(폐기 상위 + 폐기율 초과 카테고리의 품목)
"""
from __future__ import annotations

import argparse
from collections import defaultdict

import yaml

from _common import PKG_ROOT, emit, read_csv


def analyze(waste: list[dict], sales: list[dict], month: str, targets: dict, top_n: int = 10) -> dict:
    rows = [w for w in waste if w["date"].startswith(month)]
    by_cat = defaultdict(lambda: {"cost": 0, "support": 0, "qty": 0})
    by_item = defaultdict(lambda: {"cost": 0, "qty": 0, "category": ""})
    by_type = defaultdict(int)
    for w in rows:
        c, cost = w["category"], int(float(w["cost_amount"]))
        sup = int(float(w.get("hq_support") or 0))
        by_cat[c]["cost"] += cost; by_cat[c]["support"] += sup; by_cat[c]["qty"] += int(float(w["qty"]))
        by_item[w["item"]]["cost"] += cost; by_item[w["item"]]["qty"] += int(float(w["qty"]))
        by_item[w["item"]]["category"] = c
        by_type[w.get("type") or "폐기"] += cost
    sales_map = {s["category"]: int(float(s["sales_amount"])) for s in sales if s["month"] == month}

    cats, alerts = [], []
    for c, v in sorted(by_cat.items(), key=lambda kv: -kv[1]["cost"]):
        s = sales_map.get(c)
        rate = v["cost"] / s if s else None
        target = targets.get(c, targets.get("default"))
        cats.append({"category": c, "waste_cost": v["cost"], "hq_support": v["support"],
                     "owner_burden": v["cost"] - v["support"], "sales": s,
                     "waste_rate": round(rate, 4) if rate is not None else None, "target": target})
        if rate is not None and target is not None and rate > target:
            alerts.append(f"{c} 폐기율 {rate:.1%} > 목표 {target:.0%} (초과 원가 약 {int(v['cost'] - s * target):,}원)")
    over = {a["category"] for a in cats if a["waste_rate"] and a["target"] and a["waste_rate"] > a["target"]}
    top = sorted(by_item.items(), key=lambda kv: -kv[1]["cost"])[:top_n]
    return {
        "month": month, "total_waste_cost": sum(v["cost"] for v in by_cat.values()),
        "total_owner_burden": sum(v["cost"] - v["support"] for v in by_cat.values()),
        "by_type": dict(by_type), "categories": cats, "alerts": alerts,
        "top_items": [{"item": k, **v} for k, v in top],
        "order_adjust_candidates": [k for k, v in top if v["category"] in over],
        "handoff": "회계 AGENT: owner_burden 합계를 손익 waste_loss 항목과 대사",
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--waste", required=True)
    ap.add_argument("--sales")
    ap.add_argument("--month", required=True)
    ap.add_argument("--thresholds", default=str(PKG_ROOT / "config" / "thresholds.yaml"))
    a = ap.parse_args()
    targets = yaml.safe_load(open(a.thresholds, encoding="utf-8")).get("waste_rate_target", {})
    emit(analyze(read_csv(a.waste), read_csv(a.sales) if a.sales else [], a.month, targets))


if __name__ == "__main__":
    main()
