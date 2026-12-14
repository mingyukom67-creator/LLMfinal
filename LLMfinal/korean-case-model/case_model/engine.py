import hashlib
import json
from pathlib import Path

from .planner import build_plan, validate_plan
from .schema import CaseBundle, Narrative, PlayerCase, Request, Solution


def assemble(plan: dict, narrative: Narrative, metadata: dict) -> CaseBundle:
    errors = validate_plan(plan)
    if errors:
        raise ValueError("; ".join(errors))
    req = plan["request"]
    digest = hashlib.sha256(json.dumps(req, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    return CaseBundle(
        player=PlayerCase(id="case-" + digest, category=req["category"], location=req["location"], difficulty=req["difficulty"],
                          **narrative.model_dump(), established_facts=plan["facts"], suspects=plan["suspects"],
                          clues=plan["clues"], timeline=plan["timeline"],
                          questions=["사건의 책임자는 누구인가?", "어떤 기록의 조합이 다른 후보를 배제하는가?", "수상했던 메모가 결정적 증거가 아닌 이유는 무엇인가?"],
                          starting_hints=plan["hints"][:1] if req["difficulty"] == "쉬움" else []),
        solution=Solution(**plan["solution"]), hints=plan["hints"],
        metadata={**metadata, "seed": req["seed"], "variant": plan["variant"], "schema_version": "1.0",
                  "validation": "structural_pass", "puzzle_method": "closed_set_alibi_elimination",
                  "difficulty_effect": "쉬움: 시작 힌트 제공 / 보통: 기본 카드 / 어려움: 자료 목록 선행 탐색. 추론 방식은 동일함"})


def generate(req: Request, writer) -> CaseBundle:
    plan = build_plan(req)
    errors = validate_plan(plan)
    if errors:
        raise ValueError("; ".join(errors))
    narrative, metadata = writer.write(plan)
    return assemble(plan, narrative, metadata)


def render_player(case: PlayerCase) -> str:
    lines = [f"# {case.title}", "", f"{case.category} · {case.location} · {case.difficulty}", "", case.opening, "", "## 조사 의뢰", "", case.briefing, "", "## 확인된 사실", ""]
    lines += ["- " + fact for fact in case.established_facts]
    lines += ["", "## 용의자", ""]
    for s in case.suspects:
        lines += [f"### {s.id} · {s.name} — {s.role}", "", f"진술: {s.statement}", "", f"수상한 점: {s.suspicious}", ""]
    lines += ["## 시간표", ""]
    lines += [f"- {t['time']}: {t['event']}" for t in case.timeline]
    lines += ["", "## 단서 카드", "", "진행자는 선행 단서를 발견한 뒤 후속 카드를 공개하세요. 이 문서에는 모든 카드가 수록되어 있습니다.", ""]
    for c in case.clues:
        lines += [f"### {c.id} · {c.title}", "", f"발견 장소: {c.location}" + (f" / 선행 단서: {', '.join(c.requires)}" if c.requires else ""), "", c.text, ""]
    lines += ["## 추리 질문", ""] + ["- " + q for q in case.questions]
    if case.starting_hints:
        lines += ["", "## 시작 힌트", ""] + ["- " + h for h in case.starting_hints]
    return "\n".join(lines) + "\n"


def render_solution(bundle: CaseBundle) -> str:
    culprit = next(s for s in bundle.player.suspects if s.id == bundle.solution.culprit_id)
    s = bundle.solution
    return "\n".join([f"# 진행자 전용 정답 — {bundle.player.title}", "", f"책임자: {culprit.name} ({culprit.id})", "", f"추가 조사로 확인한 동기: {s.motive}", "", "## 공개 단서에 근거한 해설", "", *[f"{i + 1}. {v}" for i, v in enumerate(s.reasoning)], "", f"핵심 단서: {', '.join(s.decisive_clue_ids)}", "", s.red_herring_resolution, "", "## 결말", "", s.ending, "", "## 단계별 힌트", "", *["- " + h for h in bundle.hints], ""])


def save_bundle(bundle: CaseBundle, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    # 플레이어 파일에는 정답 필드가 들어가지 않는다.
    for name, obj in [("player.json", bundle.player.model_dump()), ("gm.json", bundle.model_dump())]:
        (destination / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (destination / "player.md").write_text(render_player(bundle.player), encoding="utf-8")
    (destination / "gm.md").write_text(render_solution(bundle), encoding="utf-8")
    return destination
