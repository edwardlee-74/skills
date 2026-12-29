#!/usr/bin/env python3
"""Red Team 검증 도구 — 산출물을 독립적으로 재계산·대사하고 판정을 낸다.

판정: PASS | PASS_PROVISIONAL(계산은 맞으나 미검증 요율 사용) | FAIL
하위 명령
  payroll   --employees --shifts --month --ledger [--headcount]   급여대장 재계산 대사
  insurance --payroll --ledger [--members]                        4대보험 재계산 대사
  pnl       --report pnl.json  ledgers...                          손익 합계·비중·SSOT 일치
  packet    --file packet.json                                     작업 패킷 규격·검증게이트 순서
  rates                                                            요율 파일 미검증 항목 목록
법령·사실 확인(조문 존재, 시행일, 기한)은 이 스크립트가 아니라 Red Team AGENT가 1차 출처로 수행한다.
"""
from __future__ import annotations

import argparse
import json

from _common import emit, load_rates, read_csv, unverified_sections

LEGAL_REQUIRED = {"severance", "insurance", "vat", "dismissal", "contract_change", "permit"}
PACKET_FIELDS = ["task_id", "type", "owner", "requested_by", "inputs", "outputs", "evidence",
                 "legal_review", "red_team", "status"]


def verdict(issues: list[str], unverified: list[str]) -> str:
    if issues:
        return "FAIL"
    return "PASS_PROVISIONAL" if unverified else "PASS"


def check_payroll(a, rates) -> dict:
    from payroll import calc_payroll
    from schedule_check import regular_headcount
    shifts = read_csv(a.shifts)
    if a.headcount is not None:
        hc, prem = a.headcount, None
    else:
        info = regular_headcount(shifts, a.month, rates["labor_rules"]["premium_min_employees"])
        hc, prem = info["headcount"], info["five_or_more"]
    ref = {r["employee_id"]: r for r in calc_payroll(read_csv(a.employees), shifts, a.month, hc, rates, prem)["ledger"]}
    issues = []
    for row in read_csv(a.ledger):
        eid = row["employee_id"]
        parts = sum(int(row[k]) for k in ("base_pay", "weekly_holiday_pay", "premium_pay"))
        if parts != int(row["gross_pay"]):
            issues.append(f"{eid}: 항목 합계 {parts:,} ≠ gross_pay {int(row['gross_pay']):,}")
        exp = ref.pop(eid, None)
        if exp is None:
            issues.append(f"{eid}: 근무기록/직원명부에 없는 급여대장 행")
            continue
        for k in ("base_pay", "weekly_holiday_pay", "premium_pay", "gross_pay"):
            if int(row[k]) != exp[k]:
                issues.append(f"{eid}: {k} 대장 {int(row[k]):,} ≠ 재계산 {exp[k]:,}")
        if int(row["hourly_wage"]) < rates["minimum_wage"]["hourly"]:
            issues.append(f"{eid}: 최저임금 미달 시급")
    issues += [f"{eid}: 급여대장 누락" for eid in ref]
    un = unverified_sections(rates, ["minimum_wage", "labor_rules"])
    return {"check": "payroll", "verdict": verdict(issues, un), "issues": issues, "unverified_rates": un}


def check_insurance(a, rates) -> dict:
    from insurance import SECTIONS, calc_row
    members = {m["employee_id"]: m for m in read_csv(a.members)} if a.members else {}
    pay = {p["employee_id"]: p for p in read_csv(a.payroll)}
    issues, pending = [], []
    for row in read_csv(a.ledger):
        p = pay.get(row["employee_id"])
        if not p:
            issues.append(f"{row['employee_id']}: 급여대장에 없음")
            continue
        exp = calc_row(p, rates, members.get(row["employee_id"]))
        if exp["review"]:
            pending.append(f"{row['employee_id']}: 가입 판단 필요 — {exp['review']}")
        for k in ("employee_total", "employer_total"):
            if int(row[k]) != exp[k]:
                issues.append(f"{row['employee_id']}: {k} 원장 {int(row[k]):,} ≠ 재계산 {exp[k]:,}")
    un = unverified_sections(rates, SECTIONS)
    if rates["industrial_accident"].get("employer_rate") is None:
        un.append("industrial_accident: 요율 미입력(산재 미산정)")
    un += pending
    issues += [f"{eid}: 4대보험 원장 누락" for eid in pay.keys() - {r["employee_id"] for r in read_csv(a.ledger)}]
    return {"check": "insurance", "verdict": verdict(issues, un), "issues": issues, "unverified_rates": un}


def check_pnl(a, rates) -> dict:
    rep = json.load(open(a.report, encoding="utf-8"))
    issues = []
    total = sum(x["amount"] for x in rep["expenses"])
    if total != rep["total_expense"]:
        issues.append(f"비용 합계 {total:,} ≠ total_expense {rep['total_expense']:,}")
    if rep["owner_settlement"] - rep["total_expense"] != rep["net_profit"]:
        issues.append("정산금 - 비용 ≠ 순이익")
    for x in rep["expenses"]:
        if abs(x["amount"] / rep["owner_settlement"] - x["share"]) > 0.0001:
            issues.append(f"{x['item']}: 비중 계산 불일치")
    if rep.get("ssot_mismatch"):
        issues.append(f"손익표와 인사 원장 불일치 {len(rep['ssot_mismatch'])}건 — 원인 확인 필요")
    if a.ledgers:
        src = {}
        for p in a.ledgers:
            for r in read_csv(p):
                if r["month"] == rep["month"]:
                    src[(r["section"], r["item"])] = int(float(r["amount"]))
        if src.get(("settlement", "owner_settlement")) != rep["owner_settlement"]:
            issues.append("정산금이 원장 값과 다름")
    return {"check": "pnl", "verdict": verdict(issues, []), "issues": issues}


def check_packet(a, rates) -> dict:
    pk = json.load(open(a.file, encoding="utf-8"))
    issues = [f"필수 필드 누락: {f}" for f in PACKET_FIELDS if f not in pk]
    if issues:
        return {"check": "packet", "verdict": "FAIL", "issues": issues}
    lr, rt = pk["legal_review"], pk["red_team"]
    if pk["type"] in LEGAL_REQUIRED and not lr.get("required"):
        issues.append(f"{pk['type']}는 법률 검토 필수 업무인데 required=false")
    if pk["status"] == "confirmed":
        if lr.get("required") and lr.get("status") != "done":
            issues.append("법률 검토 완료 전 확정됨")
        if lr.get("required") and not lr.get("opinion_path"):
            issues.append("법률 의견서 경로 없음")
        if rt.get("status") not in ("PASS", "PASS_PROVISIONAL"):
            issues.append("Red Team PASS 없이 확정됨")
    if int(rt.get("rejections", 0)) > 2 and pk["status"] != "escalated":
        issues.append("반려 2회 초과 — status=escalated(사용자 보고)여야 함")
    if not pk["evidence"]:
        issues.append("근거(evidence) 없음 — 출처 없는 주장은 확정 불가")
    for ev in pk["evidence"]:
        if not ev.get("source"):
            issues.append(f"출처 없는 근거: {ev.get('claim', '')[:40]}")
    return {"check": "packet", "verdict": verdict(issues, []), "issues": issues}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rates")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("payroll"); p.add_argument("--employees", required=True); p.add_argument("--shifts", required=True)
    p.add_argument("--month", required=True); p.add_argument("--ledger", required=True); p.add_argument("--headcount", type=float)
    p = sub.add_parser("insurance"); p.add_argument("--payroll", required=True); p.add_argument("--ledger", required=True)
    p.add_argument("--members")
    p = sub.add_parser("pnl"); p.add_argument("--report", required=True); p.add_argument("ledgers", nargs="*")
    p = sub.add_parser("packet"); p.add_argument("--file", required=True)
    sub.add_parser("rates")
    a = ap.parse_args()
    month = getattr(a, "month", None)
    if a.cmd == "insurance":
        rows = read_csv(a.payroll)
        month = rows[0]["month"] if rows else None
    rates = load_rates(a.rates, month)
    if a.cmd == "rates":
        un = [k for k, v in rates.items() if isinstance(v, dict) and v.get("status") != "verified"]
        emit({"check": "rates", "verdict": verdict([], un), "unverified_rates": un})
        return
    emit({"payroll": check_payroll, "insurance": check_insurance, "pnl": check_pnl, "packet": check_packet}[a.cmd](a, rates))


if __name__ == "__main__":
    main()
