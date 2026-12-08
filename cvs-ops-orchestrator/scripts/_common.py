"""공통 유틸: 요율 로드, 금액 절사, 개인정보 마스킹, 결과 출력.

모든 스크립트는 표준 라이브러리 + PyYAML만으로 동작한다.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

import yaml

PKG_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RATES = PKG_ROOT / "config" / "rates_2026.yaml"


def load_rates(path: str | Path | None = None) -> dict:
    with open(path or DEFAULT_RATES, encoding="utf-8") as f:
        return yaml.safe_load(f)


def unverified_sections(rates: dict, sections: list[str]) -> list[str]:
    """계산에 쓴 섹션 중 Red Team 미검증(needs_verification) 항목 목록."""
    return [s for s in sections if rates.get(s, {}).get("status") != "verified"]


def floor_to(amount: float, unit: int = 1) -> int:
    """원 단위(또는 10원 단위) 절사. 4대보험료는 unit=10."""
    amount = round(amount, 6)  # 부동소수 오차(예: 9,999,999.9999) 보정
    return int(amount // unit) * unit


def parse_date(s: str) -> date:
    return datetime.strptime(s.strip(), "%Y-%m-%d").date()


def read_csv(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{k.strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


def write_csv(path: str | Path, rows: list[dict]) -> None:
    if not rows:
        Path(path).write_text("", encoding="utf-8")
        return
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


_RRN = re.compile(r"(\d{6})-?([1-8])\d{6}")
_ACCT = re.compile(r"\d[\d-]{7,}\d")


def mask_pii(text: str) -> str:
    """주민등록번호 뒷자리·계좌번호 중간을 마스킹 (개인정보 보호법 대응)."""
    text = _RRN.sub(lambda m: f"{m.group(1)}-{m.group(2)}******", text)

    def _acct(m: re.Match) -> str:
        digits = m.group(0)
        if len(re.sub(r"\D", "", digits)) < 9:
            return digits
        return digits[:3] + re.sub(r"\d", "*", digits[3:-4]) + digits[-4:]

    return _ACCT.sub(_acct, text)


def emit(result: dict, out: str | None = None) -> None:
    """결과 JSON을 표준출력 또는 파일로 내보낸다."""
    payload = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    if out:
        Path(out).write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload + "\n")
