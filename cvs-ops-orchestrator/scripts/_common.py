"""공통 유틸: 요율 로드, 금액 절사, 개인정보 마스킹, 결과 출력.

모든 스크립트는 표준 라이브러리 + PyYAML만으로 동작한다.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from calendar import monthrange
from datetime import date, datetime
from pathlib import Path

import yaml

PKG_ROOT = Path(__file__).resolve().parent.parent
CONFIG = PKG_ROOT / "config"
DEFAULT_YEAR = 2026


def load_rates(path: str | Path | None = None, month: str | None = None) -> dict:
    """요율 로드. path가 없으면 month(YYYY-MM)의 연도에 맞는 rates_YYYY.yaml을 쓴다.
    해당 연도 파일이 없으면 다른 연도 값으로 계산하지 않고 중단한다."""
    if path is None:
        year = int(month[:4]) if month else DEFAULT_YEAR
        path = CONFIG / f"rates_{year}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"{path.name} 없음 — {year}년 요율 파일을 먼저 만들고 Red Team 검증을 받으십시오")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def pension_base_limits(np_: dict, month: str | None) -> tuple[int, int]:
    """기준소득월액 (하한, 상한). 7월에 바뀌므로 급여 월 이하의 마지막 구간을 쓴다."""
    periods = np_["base_limits"]
    chosen = [p for p in periods if month is None or p["from"] <= month]
    p = (chosen or periods)[-1 if chosen else 0]
    return p["floor"], p["ceiling"]


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, monthrange(y, m)[1]))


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
