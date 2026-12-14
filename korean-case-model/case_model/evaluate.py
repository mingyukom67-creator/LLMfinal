"""실제 가중치로 생성한 결과와 형식 검사를 파일로 남긴다."""
import argparse
import json

from .backend import ROOT, LocalWriter
from .catalog import CATALOG
from .engine import assemble, save_bundle
from .planner import build_plan, validate_plan
from .schema import Request


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-only", action="store_true")
    args = ap.parse_args()
    writer = LocalWriter(base_only=args.base_only)
    results = []
    label = "base" if args.base_only else "finetuned"
    for i, category in enumerate(CATALOG):
        req = Request(category=category, location="별무리 문화관", seed=8700 + i,
                      suspects=3 + i % 3, difficulty=["쉬움", "보통", "어려움"][i % 3])
        plan = build_plan(req, variant=2)  # 학습에서 제외한 소재
        try:
            narrative, meta = writer.write(plan)
            bundle = assemble(plan, narrative, meta)
            destination = ROOT / "examples" / label / category
            save_bundle(bundle, destination)
            results.append({"category": category, "success": True, "title": narrative.title,
                            "logic_errors": validate_plan(plan), **meta})
        except Exception as exc:
            results.append({"category": category, "success": False, "error": str(exc)})
        print(json.dumps(results[-1], ensure_ascii=False), flush=True)
    report = {"label": label, "cases": len(results), "passed": sum(r["success"] for r in results),
              "scope": "유형당 1건. JSON/한국어/장소 포함/코드 추리 구조 검사. 의미 일관성과 재미를 보증하는 벤치마크가 아님.",
              "results": results}
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / f"{label}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if report["passed"] != report["cases"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
