#!/usr/bin/env python3
"""정산서·손익표(xlsx/csv/pdf) → 표준 손익 원장(long CSV: month,section,item,label,amount,source).

- xlsx : 모든 시트에서 '항목명 셀' 오른쪽의 첫 숫자를 금액으로 읽음
- csv  : 동일 규칙 (행 단위)
- pdf  : pdfplumber 텍스트 줄에서 '항목명 ... 숫자' 패턴
- Google Sheets: 오케스트레이터가 Google Sheets 커넥터(get_values)로 CSV 저장 후 이 스크립트에 전달

같은 표준 항목이 여러 번 나오면 첫 값만 쓰고 나머지는 duplicates로 보고한다(이중 집계 방지).
매핑 안 된 라벨은 unmapped로 보고 → 점주 확인 후 config/item_map.yaml에 추가.
"""
from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

import yaml

from _common import PKG_ROOT, emit, write_csv

NUM = re.compile(r"^-?[\d,]+(\.\d+)?$")


def load_map(path: str | None = None) -> dict[str, tuple[str, str]]:
    with open(path or PKG_ROOT / "config" / "item_map.yaml", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    lut = {}
    for section, items in raw.items():
        for key, labels in items.items():
            for lb in labels:
                lut[norm(lb)] = (section, key)
    return lut


def norm(s: str) -> str:
    return re.sub(r"[\s()\[\]·:]", "", str(s))


def to_num(v) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v or "").strip().replace("원", "")
    neg = s.startswith("(") and s.endswith(")") or s.startswith("△") or s.startswith("▲")
    s = s.strip("()△▲ ")
    if NUM.match(s):
        n = float(s.replace(",", ""))
        return -n if neg else n
    return None


def rows_from_file(path: Path) -> list[tuple[list, str]]:
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        return [(list(r), f"{ws.title}!{i}") for ws in wb.worksheets
                for i, r in enumerate(ws.iter_rows(values_only=True), 1)]
    if ext == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as f:
            return [(r, f"row{i}") for i, r in enumerate(csv.reader(f), 1)]
    if ext == ".pdf":
        import pdfplumber
        out = []
        with pdfplumber.open(path) as pdf:
            for pn, page in enumerate(pdf.pages, 1):
                for ln, line in enumerate((page.extract_text() or "").splitlines(), 1):
                    out.append((line.split(), f"p{pn}:l{ln}"))
        return out
    raise SystemExit(f"지원하지 않는 형식: {ext} (xlsx/csv/pdf)")


def ingest(path: Path, month: str, lut: dict) -> dict:
    found, dups, unmapped = {}, [], set()
    for cells, src in rows_from_file(path):
        for i, c in enumerate(cells):
            if c is None or to_num(c) is not None:
                continue
            key = lut.get(norm(c))
            if not key:
                if any(to_num(x) is not None for x in cells[i + 1:]) and len(norm(c)) <= 20:
                    unmapped.add(str(c).strip())
                continue
            amount = next((to_num(x) for x in cells[i + 1:] if to_num(x) is not None), None)
            if amount is None:
                continue
            if key in found:
                dups.append({"item": key[1], "label": str(c), "amount": amount, "source": src})
            else:
                found[key] = {"month": month, "section": key[0], "item": key[1], "label": str(c).strip(),
                              "amount": int(amount), "source": f"{path.name}:{src}"}
            break
    return {"rows": list(found.values()), "duplicates": dups, "unmapped": sorted(unmapped)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--month", required=True)
    ap.add_argument("--map")
    ap.add_argument("--out", required=True, help="표준 원장 CSV (예: store-data/ledger/pnl_2026-11.csv)")
    a = ap.parse_args()
    lut = load_map(a.map)
    rows, dups, unmapped = [], [], set()
    for f in a.files:
        r = ingest(Path(f), a.month, lut)
        rows += r["rows"]; dups += r["duplicates"]; unmapped |= set(r["unmapped"])
    write_csv(a.out, rows)
    emit({"out": a.out, "items": len(rows), "duplicates": dups, "unmapped": sorted(unmapped),
          "missing_core": [k for k in ("owner_settlement",) if k not in {r["item"] for r in rows}]})


if __name__ == "__main__":
    main()
