import copy
import json
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from case_model.backend import anchor_discovery, parse_narrative
from case_model.catalog import CATALOG
from case_model.dataset import build_dataset
from case_model.engine import assemble, save_bundle
from case_model.planner import build_plan, validate_plan
from case_model.prompts import authored_narrative, public_context
from case_model.schema import Narrative, Request


class CaseTests(unittest.TestCase):
    def test_all_categories_counts_difficulties(self):
        for category in CATALOG:
            for count in [3, 4, 5]:
                for difficulty in ["쉬움", "보통", "어려움"]:
                    for seed in range(10):
                        plan = build_plan(Request(category=category, suspects=count, difficulty=difficulty, seed=seed))
                        self.assertEqual(validate_plan(plan), [])
                        self.assertEqual(len(plan["suspects"]), count)
                        self.assertEqual(len(plan["deductions"]), count - 1)

    def test_reproducibility(self):
        self.assertEqual(build_plan(Request(seed=72)), build_plan(Request(seed=72)))
        self.assertNotEqual(build_plan(Request(seed=72)), build_plan(Request(seed=73)))

    def test_broken_solution_and_dependencies_rejected(self):
        plan = build_plan(Request())
        plan["solution"]["culprit_id"] = plan["deductions"][0]["excludes"]
        self.assertIn("유일한 정답을 도출할 수 없음", validate_plan(plan))
        plan = build_plan(Request())
        plan["clues"][0]["requires"] = [plan["clues"][0]["id"]]
        self.assertIn("접근 불가능한 단서 또는 단서 순환", validate_plan(plan))

    def test_public_context_has_no_solution(self):
        plan = build_plan(Request())
        context = json.dumps(public_context(plan), ensure_ascii=False)
        self.assertNotIn(plan["solution"]["motive"], context)
        self.assertNotIn("culprit", context)

    def test_export_separates_answer(self):
        plan = build_plan(Request())
        bundle = assemble(plan, Narrative(**authored_narrative(plan)), {"mode": "test_fixture"})
        with tempfile.TemporaryDirectory() as folder:
            save_bundle(bundle, Path(folder))
            player = json.loads((Path(folder) / "player.json").read_text(encoding="utf-8"))
            self.assertNotIn("solution", player)
            self.assertNotIn("culprit_id", json.dumps(player))
            self.assertNotIn(plan["solution"]["motive"], (Path(folder) / "player.md").read_text(encoding="utf-8"))
            self.assertIn("solution", json.loads((Path(folder) / "gm.json").read_text(encoding="utf-8")))

    def test_invalid_input(self):
        for kwargs in [{"category": "미지원"}, {"suspects": 1}, {"suspects": 6}, {"seed": -1}, {"location": "\n\t"}, {"extra": "ignored?"}]:
            with self.assertRaises(ValidationError):
                Request(**kwargs)

    def test_narrative_parser_rejects_garbage_and_extra_keys(self):
        data = authored_narrative(build_plan(Request()))
        self.assertEqual(parse_narrative(json.dumps(data, ensure_ascii=False)).title, data["title"])
        for raw in ["hello " + json.dumps(data), '{"title":"짧음"}', json.dumps({**data, "culprit": "S1"}, ensure_ascii=False)]:
            with self.assertRaises(ValueError):
                parse_narrative(raw)

    def test_dataset_premise_groups_do_not_overlap(self):
        with tempfile.TemporaryDirectory() as folder:
            stats = build_dataset(Path(folder))
            sets = []
            for split in ["train", "validation"]:
                rows = [json.loads(s) for s in (Path(folder) / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]
                sets.append({r["premise_group"] for r in rows})
            self.assertFalse(sets[0] & sets[1])
            self.assertEqual(stats["counts"], {"train": 144, "validation": 18})

    def test_discovery_time_is_not_the_offense_time(self):
        plan = build_plan(Request(category="훼손"), variant=2)
        data = authored_narrative(plan)
        data["opening"] = data["opening"].replace(plan["incident"], "지도가 손상됐다")
        anchored = anchor_discovery(Narrative(**data), plan)
        self.assertIn(f"20:30, {plan['incident']}.", anchored.opening)
        self.assertNotIn("20:30, 지도가 손상됐다.", anchored.opening)


if __name__ == "__main__":
    unittest.main()
