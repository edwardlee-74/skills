#!/usr/bin/env python3
"""컴플라이언스 캘린더 생성 (추가 제안 ② — 오케스트레이터 관리).

세무·4대보험 정기 기한 + 직원별 기한(수습 종료, 계약 만료, 보건증 만료, 입사 1년)을
CSV와 ICS(구글 캘린더 가져오기용)로 생성한다.

  python3 calendar_gen.py --year 2027 [--employees employees.csv] [--semiannual-withholding] \
      --out-csv store-data/calendar_2027.csv --out-ics store-data/calendar_2027.ics

주의: 기한이 토·일이면 다음 월요일로 옮긴다. 공휴일·대체공휴일은 반영하지 않으므로
      Red Team이 국세청·4대보험 공지로 확인한 뒤 확정한다. 모든 항목 status=needs_verification.
employees.csv 선택 열: probation_end, contract_end, health_cert_expiry, hire_date
"""
from __future__ import annotations

import argparse
from calendar import monthrange
from datetime import date, timedelta

from _common import emit, parse_date, read_csv, write_csv


def shift_weekend(d: date) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def fixed_deadlines(year: int, semiannual_withholding: bool = False) -> list[dict]:
    ev = []

    def add(d: date, title: str, owner: str, basis: str):
        ev.append({"date": str(shift_weekend(d)), "original_date": str(d), "title": title,
                   "owner": owner, "basis": basis, "status": "needs_verification"})

    for m in range(1, 13):
        add(date(year, m, 10), "4대보험료 납부 (전월분)", "인사", "국민건강보험공단 통합징수")
        if not semiannual_withholding:
            add(date(year, m, 10), "원천세 신고·납부 (전월 지급분)", "인사→회계", "소득세법 제128조")
        add(date(year, m, 15), "고용보험 등 취득·상실 신고 마감 (전월 입·퇴사자) — 건강보험은 사유 발생 후 14일 이내", "인사",
            "고용보험법 시행령 제7조, 국민건강보험법 제8·10조")
        last = (date(year, m % 12 + 1, 1) if m < 12 else date(year + 1, 1, 1)) - timedelta(days=1)
        add(last, "일용근로소득 지급명세서 제출 (전월분, 일용직 있는 경우)", "인사", "소득세법 제164조")
    if semiannual_withholding:
        add(date(year, 1, 10), "원천세 반기 신고·납부 (전년 7~12월)", "인사→회계", "소득세법 제128조②")
        add(date(year, 7, 10), "원천세 반기 신고·납부 (1~6월)", "인사→회계", "소득세법 제128조②")
    add(date(year, 1, 25), "부가세 2기 확정신고·납부 (전년 7~12월)", "회계", "부가가치세법 제49조")
    add(date(year, 4, 25), "부가세 1기 예정고지 납부", "회계", "부가가치세법 제48조③")
    add(date(year, 7, 25), "부가세 1기 확정신고·납부 (1~6월)", "회계", "부가가치세법 제49조")
    add(date(year, 10, 25), "부가세 2기 예정고지 납부", "회계", "부가가치세법 제48조③")
    add(date(year, 3, 10), "근로소득 지급명세서 제출·연말정산 신고", "인사", "소득세법 제164조")
    add(date(year, 5, 31), "종합소득세 신고·납부 (성실신고 대상은 6/30)", "회계", "소득세법 제70조")
    # 2027-01-01 이후 지급분부터 매월 제출 (소득세법 제164조의3, 교재 T-16)
    if year <= 2027:
        add(date(year, 1, 31), f"간이지급명세서(근로) 제출 — {year - 1}년 하반기", "인사", "소득세법 제164조의3")
    if year < 2027:
        add(date(year, 7, 31), "간이지급명세서(근로) 제출 — 상반기", "인사", "소득세법 제164조의3")
    else:
        for m in range(2 if year == 2027 else 1, 13):
            add(date(year, m, monthrange(year, m)[1]), "간이지급명세서(근로) 제출 (전월 지급분)", "인사", "소득세법 제164조의3")
    return ev


def employee_deadlines(employees: list[dict], year: int) -> list[dict]:
    ev = []
    spec = [("probation_end", 0, "수습 종료 — 정식 임금 적용 확인"),
            ("contract_end", 30, "근로계약 만료 30일 전 — 갱신/종료 결정 (종료 시 법률 검토)"),
            ("health_cert_expiry", 30, "보건증(건강진단결과서) 만료 30일 전 — 재검진 안내")]
    for e in employees:
        for col, before, title in spec:
            if e.get(col):
                d = parse_date(e[col]) - timedelta(days=before)
                if d.year == year:
                    ev.append({"date": str(d), "original_date": e[col], "title": f"[{e['employee_id']}] {title}",
                               "owner": "인사", "basis": "내부 관리", "status": "needs_verification"})
        if e.get("hire_date"):
            hd = parse_date(e["hire_date"])
            for y in (year - 1, year):
                try:
                    d = hd.replace(year=y + 1)
                except ValueError:
                    d = date(y + 1, 2, 28)
                if d.year == year and d > hd:
                    ev.append({"date": str(d), "original_date": str(d),
                               "title": f"[{e['employee_id']}] 입사 {d.year - hd.year}주년 — 퇴직금 적립·연차 점검",
                               "owner": "인사", "basis": "근로자퇴직급여 보장법 제4조", "status": "needs_verification"})
    return ev


def to_ics(events: list[dict]) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//cvs-ops-orchestrator//KO"]
    for i, e in enumerate(events):
        d = e["date"].replace("-", "")
        nd = (parse_date(e["date"]) + timedelta(days=1)).strftime("%Y%m%d")
        lines += ["BEGIN:VEVENT", f"UID:cvs-ops-{d}-{i}@local", f"DTSTAMP:{d}T000000Z",
                  f"DTSTART;VALUE=DATE:{d}", f"DTEND;VALUE=DATE:{nd}",
                  f"SUMMARY:{e['title']}", f"DESCRIPTION:담당 {e['owner']} / 근거 {e['basis']}", "END:VEVENT"]
    return "\r\n".join(lines + ["END:VCALENDAR"]) + "\r\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--employees")
    ap.add_argument("--semiannual-withholding", action="store_true", help="원천세 반기납부 승인 사업장")
    ap.add_argument("--out-csv")
    ap.add_argument("--out-ics")
    a = ap.parse_args()
    ev = fixed_deadlines(a.year, a.semiannual_withholding)
    if a.employees:
        ev += employee_deadlines(read_csv(a.employees), a.year)
    ev.sort(key=lambda e: e["date"])
    if a.out_csv:
        write_csv(a.out_csv, ev)
    if a.out_ics:
        open(a.out_ics, "w", encoding="utf-8", newline="").write(to_ics(ev))
    emit({"year": a.year, "events": len(ev), "first_10": ev[:10],
          "note": "공휴일 미반영 — Red Team 확인 후 확정"})


if __name__ == "__main__":
    main()
