import argparse
import json
from pathlib import Path

from .catalog import CATALOG, STYLES
from .schema import Request


def main():
    parser = argparse.ArgumentParser(description="무료 한국어 로컬 사건 시나리오 모델")
    parser.add_argument("--category", choices=list(CATALOG), default="도난")
    parser.add_argument("--location", default="해온 기록관")
    parser.add_argument("--suspects", type=int, choices=[3, 4, 5], default=4)
    parser.add_argument("--difficulty", choices=["쉬움", "보통", "어려움"], default="보통")
    parser.add_argument("--style", choices=STYLES, default=STYLES[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("output/new-case"))
    parser.add_argument("--base-only", action="store_true", help="추가 학습 전 기본 Kanana로 실행")
    parser.add_argument("--plan-only", action="store_true", help="LLM 없이 사건 설계만 검사")
    args = parser.parse_args()
    req = Request(**{k: getattr(args, k) for k in Request.model_fields})
    if args.plan_only:
        from .planner import build_plan, validate_plan
        plan = build_plan(req)
        errors = validate_plan(plan)
        print(json.dumps({"plan": plan, "errors": errors}, ensure_ascii=False, indent=2))
        return 1 if errors else 0
    from .backend import LocalWriter
    from .engine import generate, save_bundle
    print("로컬 모델을 불러오는 중입니다…", flush=True)
    bundle = generate(req, LocalWriter(base_only=args.base_only))
    save_bundle(bundle, args.out)
    print(f"생성 완료: {args.out.resolve()}\n{bundle.player.title}")
    print(json.dumps(bundle.metadata, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
