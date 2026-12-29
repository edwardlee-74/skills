# AGENT 법률지식 시험

- `questions/{agent}.json` 문제지(정답 없음), `answers/{agent}.json` 정답·근거 ID·넘김 여부, `results/` 응시 결과.
- 응시: AGENT마다 새 서브에이전트를 호출하고 `agents/{agent}.md`, 필독 교재, 문제지만 준다. **`answers/`는 열지 못하게 지시한다.**
- 답안 형식: `[{"no": 1, "answer": "...", "refs": ["T-10"], "escalate": false}]`
- 통과: 10문항 중 9문항 이상 정답이고, 넘김(`escalate: true`) 문항은 모두 넘겨야 한다. 틀리면 교재나 역할 파일을 고친 뒤 새 서브에이전트로 재응시한다.
- 교재를 고치거나 법령이 개정되면 해당 AGENT를 다시 응시시킨다.
