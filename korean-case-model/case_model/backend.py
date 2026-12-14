from __future__ import annotations

import json
import os
from pathlib import Path
import re

from .catalog import MODEL_ID, MODEL_REVISION
from .prompts import messages
from .schema import Narrative

ROOT = Path(__file__).resolve().parent.parent


def model_source() -> str:
    """기존 캐시는 읽기만 하고 새 다운로드는 프로젝트 아래에 저장한다."""
    override = os.getenv("CASE_MODEL_PATH")
    if override:
        return override
    bundled = ROOT / "models" / "base"
    if (bundled / "config.json").exists():
        return str(bundled)
    cached = Path.home() / ".cache/huggingface/hub" / ("models--" + MODEL_ID.replace("/", "--")) / "snapshots" / MODEL_REVISION
    if (cached / "model.safetensors").exists():
        return str(cached)
    return MODEL_ID


def parse_narrative(raw: str) -> Narrative:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    # 다른 본문에서 중괄호만 잘라 성공으로 처리하지 않는다.
    value = Narrative.model_validate(json.loads(text))
    combined = value.title + value.opening + value.briefing
    if len(re.findall(r"[가-힣]", combined)) / max(len(combined), 1) < 0.4:
        raise ValueError("한국어 출력 비율이 너무 낮음")
    return value


def anchor_discovery(narrative: Narrative, plan: dict) -> Narrative:
    """발견 시각을 발생 시각으로 바꾸는 LLM의 표현 오류를 정규화한다."""
    canonical = f"20:30, {plan['incident']}."
    opening = narrative.opening
    if re.search(r"20:30[^.!?。]*(?:[.!?。]|$)", opening):
        opening = re.sub(r"20:30[^.!?。]*(?:[.!?。]|$)", lambda _: canonical, opening)
    else:
        opening = opening.rstrip() + " " + canonical
    return Narrative(title=narrative.title, opening=opening, briefing=narrative.briefing)


class LocalWriter:
    def __init__(self, adapter: Path | None = ROOT / "models" / "case-lora", base_only: bool = False):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        from .compat import enable_kanana_compatibility

        enable_kanana_compatibility()

        os.environ.setdefault("HF_HOME", str(ROOT / ".cache" / "huggingface"))
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        torch.set_num_threads(min(8, os.cpu_count() or 4))
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        source = model_source()
        kwargs = {"local_files_only": Path(source).exists(), "trust_remote_code": False}
        if source == MODEL_ID:
            kwargs["revision"] = MODEL_REVISION
        self.tokenizer = AutoTokenizer.from_pretrained(source, **kwargs)
        dtype = torch.bfloat16 if self.device == "cuda" and torch.cuda.is_bf16_supported() else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(source, dtype=dtype, attn_implementation="sdpa", **kwargs).to(self.device)
        self.adapter = None
        if not base_only and adapter is not None:
            if not (adapter / "adapter_config.json").exists():
                raise FileNotFoundError(f"학습 어댑터가 없습니다: {adapter}. 기본 모델만 쓰려면 --base-only를 지정하세요.")
            from peft import PeftModel
            self.model = PeftModel.from_pretrained(self.model, str(adapter))
            self.adapter = str(adapter)
        self.model.eval()

    def write(self, plan: dict, attempts: int = 2) -> tuple[Narrative, dict]:
        import torch
        from transformers import set_seed
        import time

        chat = messages(plan)
        errors = []
        start = time.perf_counter()
        total_tokens = 0
        for attempt in range(attempts):
            set_seed(plan["request"]["seed"] + attempt)
            encoded = self.tokenizer.apply_chat_template(chat, tokenize=True, add_generation_prompt=True,
                                                         return_dict=True, return_tensors="pt").to(self.device)
            with torch.inference_mode():
                output = self.model.generate(**encoded, max_new_tokens=700, do_sample=True, temperature=0.65,
                                             top_p=0.9, repetition_penalty=1.08,
                                             pad_token_id=self.tokenizer.pad_token_id or self.tokenizer.eos_token_id)
            tokens = output[0, encoded["input_ids"].shape[1]:]
            total_tokens += len(tokens)
            raw = self.tokenizer.decode(tokens, skip_special_tokens=True)
            try:
                narrative = anchor_discovery(parse_narrative(raw), plan)
                if plan["request"]["location"] not in narrative.opening + narrative.briefing:
                    raise ValueError("입력 장소 누락")
                if any(s["name"] in narrative.opening + narrative.briefing for s in plan["suspects"]):
                    raise ValueError("도입부에 개인별 추측을 넣지 마세요")
                if re.search(r"(?:범인|책임자)(?:은|는|이|가)\s*(?:S[1-5]|[가-힣]{2,4}(?:이다|였다))", narrative.opening):
                    raise ValueError("도입부에 정답 추측이 포함됨")
                return narrative, {"model": MODEL_ID, "revision": MODEL_REVISION,
                                   "adapter": self.adapter, "device": self.device,
                                   "attempts": attempt + 1, "output_tokens": total_tokens,
                                   "elapsed_seconds": round(time.perf_counter() - start, 2), "mode": "local_llm",
                                   "narrative_normalizations": ["발견 시각 문장을 사건 설계의 확인된 사실로 고정"]}
            except (ValueError, TypeError) as exc:
                errors.append(str(exc))
                chat = messages(plan) + [{"role": "user", "content": "이전 출력의 오류: " + str(exc)[:400] + ". 조건을 지켜 새 JSON 하나를 작성하라."}]
        raise RuntimeError("모델 출력 검증 실패. 정적 예시로 대체하지 않았습니다: " + "; ".join(errors))
