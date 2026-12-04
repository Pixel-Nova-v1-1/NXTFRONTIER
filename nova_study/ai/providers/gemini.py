"""Google Gemini ProviderAdapter implementing the uniform Nova Study AI contract."""

import json
import time

from nova_study.ai.base import (
    AIRequest,
    AIResponse,
    EmbeddingResponse,
    ProviderAdapter,
    ProviderName,
    ToolCallSpec,
)
from nova_study.ai.gemini_client import gemini_client, is_gemini_configured


class GeminiProvider(ProviderAdapter):
    provider_name = ProviderName.GEMINI

    def is_configured(self) -> bool:
        return is_gemini_configured()

    async def discover_models(self, timeout_seconds: float = 15.0) -> list[str]:
        return await gemini_client.list_models(timeout_seconds=timeout_seconds)

    async def generate(
        self,
        request: AIRequest,
        model_id: str,
        timeout_seconds: float,
    ) -> AIResponse:
        t0 = time.perf_counter()
        if request.tools:
            text, raw_calls = await gemini_client.generate_with_tools(
                request.prompt,
                request.tools,
                model=model_id,
                system_instruction=request.system_instruction,
                timeout_seconds=timeout_seconds,
            )
            in_tok, out_tok = gemini_client.pop_last_usage()
            ms = int((time.perf_counter() - t0) * 1000)
            return AIResponse(
                provider=self.provider_name.value,
                model=model_id,
                task=request.task.value,
                text=text,
                tool_calls=[ToolCallSpec(name=c["name"], arguments=c["arguments"]) for c in raw_calls],
                input_tokens=in_tok,
                output_tokens=out_tok,
                latency_ms=ms,
            )

        if request.expect_json:
            parsed = await gemini_client.generate_json(
                request.prompt,
                model=model_id,
                system_instruction=request.system_instruction,
                temperature=request.temperature,
                max_output_tokens=request.max_output_tokens,
                timeout_seconds=timeout_seconds,
            )
            in_tok, out_tok = gemini_client.pop_last_usage()
            ms = int((time.perf_counter() - t0) * 1000)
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

        text = await gemini_client.generate_text(
            request.prompt,
            model=model_id,
            system_instruction=request.system_instruction,
            temperature=request.temperature,
            max_output_tokens=request.max_output_tokens,
            timeout_seconds=timeout_seconds,
        )
        in_tok, out_tok = gemini_client.pop_last_usage()
        ms = int((time.perf_counter() - t0) * 1000)
        return AIResponse(
            provider=self.provider_name.value,
            model=model_id,
            task=request.task.value,
            text=text,
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=ms,
        )

    async def embed(
        self,
        texts: list[str],
        model_id: str,
        timeout_seconds: float,
        *,
        input_type: str = "passage",
    ) -> EmbeddingResponse:
        t0 = time.perf_counter()
        vecs = await gemini_client.embed_texts(texts, model=model_id, timeout_seconds=timeout_seconds)
        ms = int((time.perf_counter() - t0) * 1000)
        dim = len(vecs[0]) if vecs and vecs[0] else 0
        return EmbeddingResponse(
            provider=self.provider_name.value,
            model=model_id,
            vectors=vecs,
            dimension=dim,
            latency_ms=ms,
        )


gemini_provider = GeminiProvider()
