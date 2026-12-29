"""법률 교재 무결성: 번호 중복, 필수 칸 누락, 끊어진 참조, 시험 문항 구성."""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LEGAL = ROOT / "references" / "legal"
PREFIX = {"tax": "T", "labor": "L", "insurance": "I", "hiring": "H", "franchise": "F",
          "food-permits": "P", "privacy": "D", "source-check": "S"}
ID = re.compile(r"(?<![A-Za-z0-9-])([TLIHFPDS]-\d{2})(?!\d)")
EXAMS = ("accounting", "hr", "recruiting", "legal", "inventory", "red-team")


def items():
    out = []
    for stem, prefix in PREFIX.items():
        for line in (LEGAL / f"{stem}.md").read_text(encoding="utf-8").splitlines():
            if re.match(r"\| [A-Z]-\d{2} \|", line):
                out.append((stem, prefix, [c.strip() for c in line.strip("|").split("|")]))
    return out


def test_item_ids_unique_and_prefixed():
    ids = [c[0] for _, _, c in items()]
    assert not [k for k, n in Counter(ids).items() if n > 1]
    assert all(c[0].startswith(p + "-") for _, p, c in items())


def test_items_have_source_date_status():
    for stem, _, cells in items():
        assert len(cells) == 7, (stem, cells[0], len(cells))
        assert cells[1] and cells[4], (stem, cells[0])
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", cells[5]), (stem, cells[0])
        assert cells[6] in ("검증됨", "잠정"), (stem, cells[0], cells[6])


def _docs():
    for p in ROOT.rglob("*"):
        if p.suffix in (".md", ".py", ".yaml") and "store-data" not in p.parts:
            yield p, p.read_text(encoding="utf-8")


def test_references_resolve():
    known = {c[0] for _, _, c in items()}
    for p, text in _docs():
        if p.name.startswith("test_"):
            continue
        assert set(ID.findall(text)) <= known, (p.name, set(ID.findall(text)) - known)
        assert "labor-law-checklist" not in text and "permits-checklist" not in text, p.name
        for ref in re.findall(r"references/(?:legal/)?[\w-]+\.md", text):
            assert (ROOT / ref).exists(), (p.name, ref)


def test_every_agent_has_required_study():
    for p in (ROOT / "agents").glob("*.md"):
        assert "## 필수 학습" in p.read_text(encoding="utf-8"), p.name


@pytest.mark.parametrize("agent", EXAMS)
def test_exam_shape(agent):
    q = json.loads((ROOT / "tests/knowledge/questions" / f"{agent}.json").read_text(encoding="utf-8"))
    k = json.loads((ROOT / "tests/knowledge/answers" / f"{agent}.json").read_text(encoding="utf-8"))
    known = {c[0] for _, _, c in items()}
    assert len(q) == 10 and [x["no"] for x in q] == [x["no"] for x in k]
    assert set(q[0]) == {"no", "question"}                       # 문제지에 정답이 섞이지 않는다
    assert all(set(x["refs"]) <= known and x["refs"] for x in k)
    assert sum(x["escalate"] for x in k) >= 2
