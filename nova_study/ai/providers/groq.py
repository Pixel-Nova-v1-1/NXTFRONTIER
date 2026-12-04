"""GroqCloud ProviderAdapter using async OpenAI-compatible REST endpoints."""

import json
import os
import time
from typing import Any

import httpx

from nova_study import config as cfg
from nova_study.ai.base import (
    AIRequest,
    AIResponse,
    ProviderAdapter,
    ProviderName,
    ToolCallSpec,
)
from nova_study.ai.response_validator import parse_json_strict, strip_reasoning_and_fences
from nova_study.ai.security import get_groq_key, redact_secrets, validate_key_format
from nova_study.exceptions import ConfigurationError, IncompleteGenerationError
from nova_study.utils.error_classifier import classify_error


def get_groq_base_url() -> str:
    return (
        os.environ.get("GROQ_BASE_URL", "").strip().rstrip("/")
        or cfg.GROQ_BASE_URL
    )


class GroqProvider(ProviderAdapter):
    provider_name = ProviderName.GROQ

    def is_configured(self) -> bool:
        return validate_key_format("groq", get_groq_key())

    def _get_key_or_raise(self) -> str:
        key = get_groq_key()
        if not validate_key_format("groq", key):
            raise ConfigurationError("GROQ_API_KEY is not configured on the backend.")
        return key

    async def discover_models(self, timeout_seconds: float = 15.0) -> list[str]:
        key = self._get_key_or_raise()
        base_url = get_groq_base_url()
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
            exc_cls, msg = classify_error(exc, provider="groq")
            raise exc_cls(msg) from exc

    async def generate(
        self,
        request: AIRequest,
        model_id: str,
        timeout_seconds: float,
    ) -> AIResponse:
        key = self._get_key_or_raise()
        base_url = get_groq_base_url()

        # Respect Groq free-tier 8,000 TPM budget with sensible context & completion bounds
        prompt_trimmed = request.prompt[:20_000]
        max_tokens = min(request.max_output_tokens, 2600)

        sys_content = request.system_instruction or "You are Nova Study AI."
        if request.expect_json and "json" not in sys_content.lower():
            sys_content += " Respond with valid JSON only."

        messages: list[dict[str, str]] = [
            {"role": "system", "content": sys_content},
            {"role": "user", "content": prompt_trimmed},
        ]
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": messages,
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
                if resp.status_code == 400 and request.expect_json and "response_format" in resp.text:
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
            rl_headers = {
                k.lower(): v
                for k, v in resp.headers.items()
                if "ratelimit" in k.lower() or "retry-after" in k.lower()
            }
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
                    rate_limit_info=rl_headers,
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
                    rate_limit_info=rl_headers,
                )

            cleaned = strip_reasoning_and_fences(raw_content)
            if not cleaned:
                raise IncompleteGenerationError("GroqCloud returned an empty response.")
            return AIResponse(
                provider=self.provider_name.value,
                model=model_id,
                task=request.task.value,
                text=cleaned,
                input_tokens=in_tok,
                output_tokens=out_tok,
                latency_ms=ms,
                rate_limit_info=rl_headers,
            )
        except Exception as exc:
            exc_cls, msg = classify_error(exc, provider="groq")
            raise exc_cls(msg) from exc


groq_provider = GroqProvider()
