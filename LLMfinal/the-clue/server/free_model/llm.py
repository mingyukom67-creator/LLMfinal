"""Llama 호출 클라이언트.

기본은 Ollama(로컬, 무료)이고, Groq·Together 같은 OpenAI 호환 서버도 씁니다.

환경 변수
    LLAMA_PROVIDER   ollama(기본) | openai | openrouter(무료 Qwen API, 키 OPENROUTER_API_KEY, 기본 모델 qwen/qwen3-14b:free)
    LLAMA_BASE_URL   ollama 기본 http://localhost:11434, openai 호환은 예: https://api.groq.com/openai/v1
    LLAMA_MODEL      기본 qwen2.5:14b (16GB GPU 에서 한국어 각색·Solver 모두 가장 나았음. 8B 는 형식·문장 품질 부족)
    LLAMA_MODEL_DESIGN   사건 각색(purpose "design") 모델. 없으면 LLAMA_MODEL
LLAMA_MODEL_NPC      용의자 심문 대답(purpose "npc") 모델. 없으면 LLAMA_MODEL (한국어 특화 모델을 따로 쓸 때)
    LLAMA_MODEL_SOLVER   추리 검증(purpose "solver", "solver_single") 모델. 없으면 LLAMA_MODEL
                         예: DESIGN=llama3.1:8b, SOLVER=clue-llama(MuSR 파인튜닝 3B)
    LLAMA_API_KEY    openai 호환 서버 키
    LLAMA_MAX_TOKENS 호출당 최대 출력 토큰(기본 6000). 반복 출력에 빠지면 여기서 끊고 형식 오류로 재시도

유료(tier="paid") 사건은 OpenAI GPT-4 계열로 만듭니다(client_for_tier). 무료 설정과 따로:
    PAID_LLAMA_PROVIDER  기본 openai
    PAID_BASE_URL        기본 https://api.openai.com/v1
    PAID_MODEL           기본 gpt-4.1 (gpt-4o 등으로 바꿀 수 있음)
    PAID_MODEL_DESIGN    유료 design 모델 덮어쓰기(없으면 PAID_MODEL)
    PAID_MODEL_SOLVER    유료 solver 모델 덮어쓰기(없으면 PAID_MODEL)
    OPENAI_API_KEY       유료 키(openai). 없으면 유료 요청은 PaidTierUnavailable 오류(서버는 계속 동작)
    PAID_LLAMA_PROVIDER=gemini 이면 Gemini 의 OpenAI 호환 엔드포인트를 쓰고 키는 GEMINI_API_KEY,
                         기본 모델은 gemini-flash-latest(최신 Flash). json_schema 가 거부되면 json_object 로 대체(usage 에 기록)
유료 요청은 OpenAI Structured Output(response_format json_schema, strict)으로 스키마를 강제합니다.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    log: list[dict[str, Any]] = field(default_factory=list)

    def add(
        self, purpose: str, prompt: int, completion: int, secs: float, model: str | None = None, tier: str | None = None
    ) -> None:
        self.calls += 1
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        self.seconds += secs
        entry: dict[str, Any] = {"purpose": purpose, "prompt_tokens": prompt, "completion_tokens": completion, "seconds": round(secs, 2)}
        if model:
            entry["model"] = model
        if tier:
            entry["tier"] = tier
        self.log.append(entry)


# purpose → 모델을 고르는 환경 변수. 여기 없는 purpose 는 기본 모델(LLAMA_MODEL)을 씀.
# npc(용의자 심문 대사)는 한국어 생성이라 design 과 같은 모델 설정을 따름
PURPOSE_ENV = {"design": "LLAMA_MODEL_DESIGN", "npc": "LLAMA_MODEL_NPC", "solver": "LLAMA_MODEL_SOLVER", "solver_single": "LLAMA_MODEL_SOLVER"}
PAID_PURPOSE_ENV = {"design": "PAID_MODEL_DESIGN", "npc": "PAID_MODEL_DESIGN", "solver": "PAID_MODEL_SOLVER", "solver_single": "PAID_MODEL_SOLVER"}


class LlmConfigError(RuntimeError):
    """설정 문제로 LLM 을 부를 수 없음(키 없음 등). 호출하는 쪽이 잡아서 요청만 실패 처리."""


class PaidTierUnavailable(LlmConfigError):
    pass


def parse_json(text: str) -> dict:
    """모델 출력의 JSON. 무료 API 모델은 ```json 코드 블록이나 앞뒤 설명을 붙이기도 해서, 첫 { 부터 짝이 맞는 } 까지를 읽음.
    끝내 못 읽으면 json.JSONDecodeError(= ValueError)."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    if start >= 0:
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[start:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    return json.loads(text)  # 원래 오류를 그대로 올림


def strict_schema(schema: Any) -> Any:
    """OpenAI Structured Output(strict) 규칙에 맞게: 모든 object 에 additionalProperties=false, 모든 속성을 required,
    지원하지 않는 키워드(default, title) 제거. 선택 값은 원래 스키마의 null 허용(anyOf null)으로 표현됨."""
    if isinstance(schema, list):
        return [strict_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for k, v in schema.items():
        if k in ("default", "title"):  # 스키마 키워드만 제거(속성 이름 'title' 은 아래 properties 에서 보존)
            continue
        if k in ("properties", "$defs", "definitions") and isinstance(v, dict):
            out[k] = {name: strict_schema(sub) for name, sub in v.items()}  # 속성 이름은 그대로
        else:
            out[k] = strict_schema(v)
    if out.get("type") == "object" and "properties" in out:
        out["additionalProperties"] = False
        out["required"] = list(out["properties"].keys())
    return out


def model_for(llm: Any, purpose: str) -> str:
    """클라이언트가 목적별 모델을 지원하면 그 모델, 아니면 llm.model (가짜 LLM 등)."""
    fn = getattr(llm, "model_for", None)
    return fn(purpose) if callable(fn) else llm.model


class LlmClient(Protocol):
    model: str
    usage: Usage

    def json_chat(self, purpose: str, system: str, user: str, schema: dict, temperature: float = 0.7) -> dict: ...


class LlamaClient:
    def __init__(
        self,
        provider: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout: float = 180.0,
        models: dict[str, str] | None = None,
        tier: str = "free",
        purpose_env: dict[str, str] | None = None,
        structured: str = "json_object",
        reasoning_effort: str | None = None,
    ) -> None:
        self.tier = tier
        self.reasoning_effort = reasoning_effort  # openai 호환 제공자에 보낼 생각 정도(예: Gemini "none" = 빠른 대답)
        self.structured = structured  # openai 호환: "json_object"(Groq 등) | "json_schema"(OpenAI strict)
        self.structured_fallback: str | None = None  # json_schema 가 거부돼 json_object 로 바꿨으면 그 이유
        self.provider = provider or os.getenv("LLAMA_PROVIDER", "ollama")
        default_url = "http://localhost:11434" if self.provider == "ollama" else "https://api.groq.com/openai/v1"
        self.base_url = (base_url or os.getenv("LLAMA_BASE_URL", default_url)).rstrip("/")
        self.model = model or os.getenv("LLAMA_MODEL", "qwen2.5:14b")
        # 목적별 모델: 인자 > 환경 변수 > 기본 모델
        env_map = PURPOSE_ENV if purpose_env is None else purpose_env
        self.models: dict[str, str] = {p: os.getenv(env, "") for p, env in env_map.items()}
        self.models = {p: m for p, m in self.models.items() if m}
        self.models.update(models or {})
        self.api_key = api_key or os.getenv("LLAMA_API_KEY", "")
        self.max_tokens = int(os.getenv("LLAMA_MAX_TOKENS", "6000"))
        self.http = httpx.Client(timeout=timeout)
        self.usage = Usage()

    def model_for(self, purpose: str) -> str:
        return self.models.get(purpose) or self.model

    def json_chat(self, purpose: str, system: str, user: str, schema: dict, temperature: float = 0.7) -> dict:
        t0 = time.monotonic()
        model = self.model_for(purpose)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if self.provider == "ollama":
            payload = {
                "model": model,
                "messages": messages,
                "format": schema,  # Ollama structured outputs: JSON 스키마로 출력 제한
                "stream": False,
                # num_predict: 작은 모델이 JSON 안에서 같은 문장을 끝없이 반복하는 경우를 끊음(정상 출력은 3천 토큰 이내)
                "options": {"temperature": temperature, "num_ctx": 16384, "num_predict": self.max_tokens},
            }
            # Ollama 가 가끔 500 을 돌려줌(생성 도중 중단 등): 잠깐 쉬고 최대 3번 다시
            for i in range(3):
                r = self.http.post(f"{self.base_url}/api/chat", json=payload)
                if r.status_code < 500:
                    break
                time.sleep(2 * (i + 1))
            r.raise_for_status()
            body = r.json()
            text = body["message"]["content"]
            pt, ct = body.get("prompt_eval_count", 0), body.get("eval_count", 0)
        else:
            mode = self.structured
            r = self._post_retry(self._openai_body(model, messages, user, schema, temperature, mode))
            if mode == "json_schema" and r.status_code == 400:
                # 제공자가 json_schema(strict)를 거부하면 json_object(+프롬프트에 스키마)로 대체하고 이후에도 그렇게 씀
                self.structured_fallback = f"json_schema 거부(400: {r.text[:200]}) → json_object"
                self.structured = mode = "json_object"
                r = self._post_retry(self._openai_body(model, messages, user, schema, temperature, mode))
            r.raise_for_status()
            body = r.json()
            text = body["choices"][0]["message"]["content"]
            u = body.get("usage", {})
            pt, ct = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
        self.usage.add(purpose, pt, ct, time.monotonic() - t0, model=model, tier=self.tier)
        if self.provider != "ollama":
            self.usage.log[-1]["structured"] = self.structured
        return parse_json(text)

    RETRY_STATUS = (500, 502, 503)  # 일시적 과부하만 다시 시도. 429(요금·한도)는 바로 오류로 올림
    RETRY_WAITS = (5.0, 15.0, 30.0)

    def _post_retry(self, body: dict) -> httpx.Response:
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        r = self.http.post(url, headers=headers, json=body)
        for wait in self.RETRY_WAITS:
            if r.status_code not in self.RETRY_STATUS:
                break
            time.sleep(wait)
            r = self.http.post(url, headers=headers, json=body)
        return r

    def _openai_body(self, model: str, messages: list[dict], user: str, schema: dict, temperature: float, mode: str) -> dict:
        if mode == "json_schema":
            # OpenAI Structured Output: 스키마를 서버가 강제(strict)
            msgs = messages
            response_format: dict = {
                "type": "json_schema",
                "json_schema": {"name": "output", "strict": True, "schema": strict_schema(schema)},
            }
        else:
            msgs = [
                messages[0],
                {"role": "user", "content": user + "\n\n다음 JSON 스키마를 따르는 JSON 하나만 출력하세요:\n" + json.dumps(schema, ensure_ascii=False)},
            ]
            response_format = {"type": "json_object"}
        out = {"model": model, "messages": msgs, "temperature": temperature, "max_tokens": self.max_tokens, "response_format": response_format}
        if self.reasoning_effort:
            out["reasoning_effort"] = self.reasoning_effort
        return out


# 무료 사건용 OpenAI 호환 API(LLAMA_PROVIDER 로 고름). 기본은 이 PC 의 Ollama
FREE_PROVIDERS: dict[str, dict[str, str]] = {
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "model": "qwen/qwen3-14b:free", "key_env": "OPENROUTER_API_KEY"},
}

# 유료 제공자: 모두 OpenAI 호환 chat/completions 로 부름. 키는 제공자별 환경 변수에서만 읽음
PAID_PROVIDERS: dict[str, dict[str, str]] = {
    "openai": {"base_url": "https://api.openai.com/v1", "model": "gpt-4.1", "key_env": "OPENAI_API_KEY", "structured": "json_schema"},
    # Gemini 의 OpenAI 호환 엔드포인트. 실측(2026-11-30): json_schema(strict)로 사건 스키마를 보내면 400 없이 응답이 오지 않아
    # (240초 초과) json_object(+프롬프트에 스키마)를 기본으로 씀. json_object 는 27초에 스키마 통과.
    # gemini-3-flash-preview: 이 시점에 쓸 수 있던 Flash(최신 Flash 별칭·3.x 는 과부하 503, Pro 는 무료 키 한도 429)
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-3-flash-preview", "key_env": "GEMINI_API_KEY", "structured": "json_object"},
}


# 용의자 심문 대답 전용 제공자(NPC_PROVIDER, 기본 gemini). 사건 쓰기·풀이 검사는 그대로 tier 의 모델.
# 실측(2026-12-08): gemini-3-flash-preview + reasoning_effort "none" 이 한 대답 약 1.5초, 한국어 JSON 정상.
# (최신 Flash/Flash-Lite 별칭은 503 과부하, 2.5 Flash 는 신규 사용 불가 404)
NPC_PROVIDERS: dict[str, dict[str, str]] = {
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-3-flash-preview", "key_env": "GEMINI_API_KEY", "reasoning_effort": "none"},
}


def npc_client(timeout: float = 30.0) -> LlamaClient | None:
    """심문 대답용 클라이언트. NPC_PROVIDER=tier(또는 off)이거나 키가 없으면 None → 호출 쪽이 tier 모델을 씀."""
    spec = NPC_PROVIDERS.get(os.getenv("NPC_PROVIDER", "gemini"))
    if not spec:
        return None
    key = os.getenv(spec["key_env"], "")
    if not key:
        return None
    c = LlamaClient(
        provider="gemini",
        base_url=spec["base_url"],
        model=os.getenv("NPC_MODEL", spec["model"]),
        api_key=key,
        timeout=timeout,
        tier="npc",
        purpose_env={},
        structured="json_object",
        reasoning_effort=os.getenv("NPC_REASONING_EFFORT", spec["reasoning_effort"]) or None,
    )
    c.max_tokens = 1000
    c.RETRY_WAITS = (1.0,)  # 대화는 오래 기다리게 하지 않음: 한 번만 다시 해 보고 안 되면 tier 모델로
    return c


def client_for_tier(tier: str = "free", timeout: float = 180.0) -> LlamaClient:
    """사건 요청의 tier 에 맞는 클라이언트. free = 무료 설정(Ollama 기본), paid = OpenAI GPT-4 계열.
    유료 키(OPENAI_API_KEY)가 없으면 PaidTierUnavailable — 호출 쪽에서 그 요청만 실패 처리하면 됨."""
    if tier == "free":
        prov = os.getenv("LLAMA_PROVIDER", "ollama")
        spec = FREE_PROVIDERS.get(prov)
        if spec:  # GPU 없는 서버(예: Oracle 무료)에서 무료 API 모델 사용
            key = os.getenv(spec["key_env"], "")
            if not key:
                raise LlmConfigError(f"무료 사건 생성 불가: {spec['key_env']} 가 설정되지 않음")
            return LlamaClient(
                provider=prov,
                base_url=os.getenv("LLAMA_BASE_URL", spec["base_url"]),
                model=os.getenv("LLAMA_MODEL", spec["model"]),
                api_key=key,
                timeout=timeout,
                tier="free",
                structured="json_object",
            )
        return LlamaClient(timeout=timeout, tier="free")
    if tier != "paid":
        raise LlmConfigError(f"알 수 없는 tier: {tier!r} (free 또는 paid)")
    provider = os.getenv("PAID_LLAMA_PROVIDER", "openai")
    spec = PAID_PROVIDERS.get(provider)
    if spec is None:
        raise LlmConfigError(f"알 수 없는 PAID_LLAMA_PROVIDER: {provider!r} ({', '.join(PAID_PROVIDERS)})")
    key = os.getenv(spec["key_env"], "")
    if not key:
        raise PaidTierUnavailable(f"유료 사건 생성 불가: {spec['key_env']} 가 설정되지 않음")
    return LlamaClient(
        provider=provider,
        base_url=os.getenv("PAID_BASE_URL", spec["base_url"]),
        model=os.getenv("PAID_MODEL", spec["model"]),
        api_key=key,
        timeout=timeout,
        tier="paid",
        purpose_env=PAID_PURPOSE_ENV,
        structured=os.getenv("PAID_STRUCTURED", spec["structured"]),
    )
