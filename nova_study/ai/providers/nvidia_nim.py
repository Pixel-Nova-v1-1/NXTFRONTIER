"""NVIDIA NIM ProviderAdapter supporting Nemotron chat/reasoning, tool calling, and embeddings."""

import json
import os
import time
from typing import Any

import httpx

from nova_study import config as cfg
from nova_study.ai.base import (
    AIRequest,
    AIResponse,
    EmbeddingResponse,
    ProviderAdapter,
    ProviderName,
    ToolCallSpec,
)
from nova_study.ai.response_validator import parse_json_strict, strip_reasoning_and_fences
from nova_study.ai.security import get_nvidia_key, redact_secrets, validate_key_format
from nova_study.exceptions import ConfigurationError, IncompleteGenerationError
from nova_study.utils.error_classifier import classify_error


def get_nvidia_base_url() -> str:
    return (
        os.environ.get("NVIDIA_BASE_URL", "").strip().rstrip("/")
        or cfg.NVIDIA_BASE_URL
    )


class NvidiaNimProvider(ProviderAdapter):
    provider_name = ProviderName.NVIDIA

    def is_configured(self) -> bool:
        return validate_key_format("nvidia", get_nvidia_key())

    def _get_key_or_raise(self) -> str:
        key = get_nvidia_key()
        if not validate_key_format("nvidia", key):
            raise ConfigurationError("NVIDIA_API_KEY is not configured on the backend.")
        return key

    async def discover_models(self, timeout_seconds: float = 15.0) -> list[str]:
        key = self._get_key_or_raise()
        base_url = get_nvidia_base_url()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.get(
                    f"{base_url}/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}: {redact_secrets(resp.text[:240])}")
            data = resp.json().get("data", [])
            return [str(m["id"]) for m in data if m.get("id")]
        except Exception as exc:
            exc_cls, msg = classify_error(exc, provider="nvidia")
            raise exc_cls(msg) from exc

    async def generate(
        self,
        request: AIRequest,
        model_id: str,
        timeout_seconds: float,
    ) -> AIResponse:
        key = self._get_key_or_raise()
        base_url = get_nvidia_base_url()

        prompt_trimmed = request.prompt[:24_000]
        # Reasoning-enabled Nemotron variants allocate internal reasoning tokens before final content
        needs_reasoning_headroom = any(k in model_id.lower() for k in ("super-vl", "reasoning", "ultra"))
        max_tokens = (
            max(request.max_output_tokens, 1800)
            if needs_reasoning_headroom
            else min(request.max_output_tokens, 2600)
        )

        sys_content = request.system_instruction or "You are Nova Study AI."
        if request.expect_json and "json" not in sys_content.lower():
            sys_content += " Output valid JSON only."

        payload: dict[str, Any] = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": sys_content},
                {"role": "user", "content": prompt_trimmed},
            ],
            "temperature": request.temperature,
            "max_tokens": max_tokens,
        }
        if request.expect_json and not request.tools:
            payload["response_format"] = {"type": "json_object"}
        if request.tools:
            payload["tools"] = request.tools
            payload["tool_choice"] = "auto"

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                if resp.status_code == 400 and request.expect_json:
                    payload.pop("response_format", None)
                    resp = await client.post(
                        f"{base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )

            ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}: {redact_secrets(resp.text[:300])}")

            body = resp.json()
            choice = (body.get("choices") or [{}])[0]
            msg_obj = choice.get("message") or {}
            raw_content = str(msg_obj.get("content") or "")
            raw_tools = msg_obj.get("tool_calls") or []
            usage = body.get("usage") or {}

            in_tok = int(usage["prompt_tokens"]) if isinstance(usage.get("prompt_tokens"), int) else None
            out_tok = int(usage["completion_tokens"]) if isinstance(usage.get("completion_tokens"), int) else None

            tool_calls: list[ToolCallSpec] = []
            for tc in raw_tools:
                fn = tc.get("function") or {}
                raw_args = fn.get("arguments") or "{}"
                args_dict = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                tool_calls.append(ToolCallSpec(name=str(fn.get("name", "")), arguments=args_dict))

            if request.tools and tool_calls:
                return AIResponse(
                    provider=self.provider_name.value,
                    model=model_id,
                    task=request.task.value,
                    text=strip_reasoning_and_fences(raw_content),
                    tool_calls=tool_calls,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    latency_ms=ms,
                )

            if request.expect_json:
                parsed = parse_json_strict(raw_content)
                return AIResponse(
                    provider=self.provider_name.value,
                    model=model_id,
                    task=request.task.value,
                    text=json.dumps(parsed),
                    parsed_json=parsed,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    latency_ms=ms,
                )

            cleaned = strip_reasoning_and_fences(raw_content)
            if not cleaned:
                raise IncompleteGenerationError("NVIDIA NIM returned an empty response.")
            return AIResponse(
                provider=self.provider_name.value,
                model=model_id,
                task=request.task.value,
                text=cleaned,
                input_tokens=in_tok,
                output_tokens=out_tok,
                latency_ms=ms,
            )
        except Exception as exc:
            exc_cls, msg = classify_error(exc, provider="nvidia")
            raise exc_cls(msg) from exc

    async def embed(
        self,
        texts: list[str],
        model_id: str,
        timeout_seconds: float,
        *,
        input_type: str = "passage",
    ) -> EmbeddingResponse:
        if not texts:
            return EmbeddingResponse(provider=self.provider_name.value, model=model_id, vectors=[], dimension=0)

        key = self._get_key_or_raise()
        base_url = get_nvidia_base_url()
        vectors: list[list[float]] = []
        total_in_tok: int = 0
        has_tok = False
        batch_size = 20
        t0 = time.perf_counter()

        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                for i in range(0, len(texts), batch_size):
                    batch = [t[:4000] for t in texts[i : i + batch_size]]
                    resp = await client.post(
                        f"{base_url}/embeddings",
                        headers={
                            "Authorization": f"Bearer {key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model_id,
                            "input": batch,
                            "input_type": input_type,
                            "encoding_format": "float",
                        },
                    )
                    if resp.status_code != 200:
                        raise RuntimeError(f"HTTP {resp.status_code}: {redact_secrets(resp.text[:240])}")
                    body = resp.json()
                    for item in body.get("data", []):
                        emb = item.get("embedding") or []
                        vectors.append([float(v) for v in emb])
                    usage = body.get("usage") or {}
                    if isinstance(usage.get("prompt_tokens"), int):
                        total_in_tok += int(usage["prompt_tokens"])
                        has_tok = True

            ms = int((time.perf_counter() - t0) * 1000)
            dim = len(vectors[0]) if vectors and vectors[0] else 0
            return EmbeddingResponse(
                provider=self.provider_name.value,
                model=model_id,
                vectors=vectors,
                dimension=dim,
                latency_ms=ms,
                input_tokens=total_in_tok if has_tok else None,
            )
        except Exception as exc:
            exc_cls, msg = classify_error(exc, provider="nvidia")
            raise exc_cls(msg) from exc


nvidia_provider = NvidiaNimProvider()
