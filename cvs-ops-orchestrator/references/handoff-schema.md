# 작업 패킷 규격 (handoff packet)

모든 AGENT 간 전달은 이 JSON으로 한다. 저장: `store-data/packets/{task_id}.json`
`python3 scripts/verify.py packet --file <path>`로 규격·게이트를 검사한다.

```json
{
  "task_id": "2026-11-HR-001",
  "month": "2026-11",
  "type": "payroll",
  "owner": "hr",
  "requested_by": "orchestrator",
  "inputs":  [{"path": "store-data/inbox/shifts_2026-11.csv", "desc": "근무기록"}],
  "outputs": [{"path": "store-data/ledger/payroll_2026-11.csv", "desc": "급여대장"}],
  "evidence": [
    {"claim": "E01 11월 총지급 2,064,000원", "source": "scripts/payroll.py + payroll_2026-11.csv", "type": "calc"},
    {"claim": "주휴수당 요건 주 15시간 이상", "source": "근로기준법 제18조③ (law.go.kr)", "type": "law"}
  ],
  "legal_review": {"required": false, "status": "n/a", "opinion_path": null, "risk": null},
  "red_team": {"status": "pending", "report_path": null, "rejections": 0},
  "status": "draft",
  "notes": ""
}
```

| 필드 | 값 |
|---|---|
| type | pnl_analysis, payroll, insurance, severance, vat, recruiting, inventory, calendar, permit, dismissal, contract_change, report |
| owner | orchestrator, accounting, hr, recruiting, legal, inventory, red_team |
| legal_review.required | severance·insurance·vat·dismissal·contract_change·permit 은 항상 true |
| legal_review.status | n/a, pending, done |
| red_team.status | pending, PASS, PASS_PROVISIONAL, FAIL |
| status | draft → in_review → confirmed / escalated |
| evidence.type | calc(스크립트), law(법령), data(원본 위치), rate(요율 파일) |

규칙: evidence의 모든 항목은 source가 있어야 한다. `confirmed`는 (법률 필수 시 done) AND (Red Team PASS 계열)일 때만.
