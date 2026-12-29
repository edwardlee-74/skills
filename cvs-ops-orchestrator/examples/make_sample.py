#!/usr/bin/env python3
"""드라이런용 '가상' 매장 데이터 생성 (실제 매장·인물과 무관한 예시 값)."""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

import openpyxl

OUT = Path(__file__).parent / "sample"
OUT.mkdir(exist_ok=True)
random.seed(7)

emps = [
    ("E01", "직원A", 10320, 40, "2025-06-02", "2026-12-31", "2027-03-15"),
    ("E02", "직원B", 10320, 24, "2025-12-01", "2026-12-31", "2027-01-10"),
    ("E03", "직원C", 10500, 20, "2026-03-02", "2027-02-28", "2027-02-20"),
    ("E04", "직원D", 10320, 12, "2026-08-01", "2027-01-31", "2027-07-01"),
    ("E05", "직원E(야간)", 10800, 40, "2025-12-20", "2026-12-31", "2027-01-05"),
]
with open(OUT / "employees.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["employee_id", "name", "hourly_wage", "contract_weekly_hours", "hire_date", "contract_end", "health_cert_expiry"])
    w.writerows(emps)

pattern = {  # 요일(0=월) → (start, end, break)
    "E01": {d: ("08:00", "17:00", 60) for d in range(5)},
    "E02": {d: ("17:00", "23:00", 0) for d in (0, 2, 4)} | {5: ("14:00", "20:00", 0)},
    "E03": {d: ("13:00", "18:00", 0) for d in (5, 6)} | {1: ("17:00", "22:00", 0), 3: ("17:00", "22:00", 0)},
    "E04": {d: ("09:00", "15:00", 0) for d in (5, 6)},
    "E05": {d: ("22:00", "07:00", 60) for d in range(5)},
}
with open(OUT / "shifts_2026-11.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["employee_id", "date", "start", "end", "break_minutes"])
    d = date(2026, 10, 26)  # 11월 첫 주(월요일)부터
    while d <= date(2026, 11, 29):
        for eid, pat in pattern.items():
            if d.weekday() in pat:
                s, e, b = pat[d.weekday()]
                w.writerow([eid, d.isoformat(), s, e, b])
        d += timedelta(days=1)

for month, settle, rent, elec, labor, ins in (("2026-10", 9_850_000, 2_200_000, 610_000, 4_300_000, 260_000),
                                               ("2026-11", 9_420_000, 2_200_000, 690_000, 4_600_000, 270_000)):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "정산서"
    rows = [("구분", "금액"), ("총매출", 61_000_000), ("매출총이익", 17_400_000), ("가맹본부 배분액", 7_980_000),
            ("경영주 정산금", settle), (None, None), ("비용", None), ("임대료", rent), ("인건비", labor),
            ("4대보험", ins), ("전기료", elec), ("카드수수료", 0), ("소모품비", 120_000), ("통신비", 66_000),
            ("폐기손실", 380_000), ("세무기장료", 110_000)]
    for r in rows:
        ws.append(r)
    wb.save(OUT / f"settlement_{month}.xlsx")

cats = {"도시락·김밥": 4_800_000, "유제품": 2_900_000, "베이커리": 1_600_000}
items = {"도시락·김밥": ["도시락1", "삼각김밥1", "김밥1"], "유제품": ["우유1", "요거트1"], "베이커리": ["빵1", "샌드위치1"]}
with open(OUT / "category_sales.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["month", "category", "sales_amount"])
    for c, v in cats.items():
        w.writerow(["2026-11", c, v])
with open(OUT / "waste_2026-11.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["date", "category", "item", "qty", "cost_amount", "type", "hq_support"])
    for day in range(1, 31):
        for c, its in items.items():
            it = random.choice(its); q = random.randint(0, 3)
            if q:
                cost = q * random.choice([1800, 2400, 3200])
                w.writerow([f"2026-11-{day:02d}", c, it, q, cost, "폐기", cost // 2 if c == "도시락·김밥" else 0])
print("sample data →", OUT)
