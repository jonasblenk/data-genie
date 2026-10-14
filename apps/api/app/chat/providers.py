from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
import json
from typing import Callable, Never, cast
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.config import Settings
from app.chat.provider_types import (
    ChatCitationRecord,
    ChatConversationTurn,
    ChatGenerationResult,
    ChatProvider,
    HttpResponse,
    HttpTransport,
    ProviderTranscriptMessage,
    ResolvedChatConfiguration,
)


class BaseHttpChatProvider(ABC):
    api_key: str
    base_url: str
    model: str
    temperature: float
    timeout_seconds: float
    transport: HttpTransport
    provider_name: str

    def is_enabled(self) -> bool:
        return True

    def supports_web_search(self) -> bool:
        return supports_provider_web_search(self.provider_name, self.model)

    def generate_general_answer(
        self,
        *,
        message: str,
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> ChatGenerationResult:
        developer_prompt, user_prompt = build_general_generation_prompts(
            message=message,
            conversation_history=(),
        )
        transcript = build_conversation_transcript(
            developer_prompt=developer_prompt,
            conversation_history=conversation_history,
            user_prompt=user_prompt,
        )
        return self._run_completion(
            transcript=transcript,
        )

    def generate_general_answer_with_web_search(
        self,
        *,
        message: str,
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> ChatGenerationResult:
        developer_prompt, user_prompt = build_general_generation_prompts(
            message=message,
            conversation_history=(),
        )
        transcript = build_conversation_transcript(
            developer_prompt=developer_prompt,
            conversation_history=conversation_history,
            user_prompt=user_prompt,
        )
        return self._run_web_search(
            developer_prompt=developer_prompt,
            user_prompt=user_prompt,
            transcript=transcript,
        )

    @abstractmethod
    def _run_completion(
        self,
        *,
        transcript: Sequence[ProviderTranscriptMessage],
        temperature: float | None = None,
    ) -> ChatGenerationResult: ...

    @abstractmethod
    def _run_web_search(
        self,
        *,
        developer_prompt: str,
        user_prompt: str,
        transcript: Sequence[ProviderTranscriptMessage] = (),
    ) -> ChatGenerationResult: ...

    @abstractmethod
    def _request_headers(self) -> dict[str, str]: ...

    def _post_json(self, url_path: str, payload: dict[str, object]) -> dict[str, object]:
        request_body = json.dumps(payload).encode("utf-8")
        response = self.transport.request(
            method="POST",
            url=f"{self.base_url.rstrip('/')}/{url_path.lstrip('/')}",
            headers=self._request_headers(),
            body=request_body,
            timeout_seconds=self.timeout_seconds,
        )
        if response.status_code >= 400:
            error_details = response.body.decode("utf-8", errors="replace")[:200]
            raise RuntimeError(
                f"{self.provider_name} request failed with status={response.status_code}. Details: {error_details}"
            )
        parsed_payload = json.loads(response.body.decode("utf-8"))
        if not isinstance(parsed_payload, dict):
            raise RuntimeError(f"{self.provider_name} response must be a JSON object.")
        return parsed_payload


class UrlLibHttpTransport:
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ) -> HttpResponse:
        request = Request(url=url, method=method, headers=headers, data=body)
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return HttpResponse(status_code=response.status, body=response.read())
        except HTTPError as exc:
            return HttpResponse(status_code=exc.code, body=exc.read())


@dataclass(frozen=True, slots=True)
class DisabledChatProvider:
    reason: str

    def is_enabled(self) -> bool:
        return False

    def supports_web_search(self) -> bool:
        return False

    def _raise_disabled(self, *args: object, **kwargs: object) -> Never:
        del args, kwargs
        raise RuntimeError(self.reason)

    def __getattr__(self, name: str) -> Callable[..., object]:
        if name in {
            "generate_general_answer",
            "generate_general_answer_with_web_search",
        }:
            return self._raise_disabled
        raise AttributeError(name)


def _build_disabled_chat_provider(reason: str) -> ChatProvider:
    return cast(ChatProvider, DisabledChatProvider(reason))


@dataclass(slots=True)
class OpenAIChatProvider(BaseHttpChatProvider):
    api_key: str
    base_url: str
    model: str
    temperature: float
    timeout_seconds: float
    transport: HttpTransport
    provider_name: str = "openai"
    openrouter_provider_slug: str | None = None

    def _request_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _run_completion(
        self,
        *,
        transcript: Sequence[ProviderTranscriptMessage],
        temperature: float | None = None,
    ) -> ChatGenerationResult:
        developer_prompt, user_prompt = split_transcript_for_debug(transcript)
        payload = self._apply_openrouter_provider_preferences(
            {
                "model": self.model,
                "temperature": self.temperature if temperature is None else temperature,
                "messages": _build_openai_transcript_messages(
                    transcript, provider_name=self.provider_name
                ),
            }
        )
        response_payload = self._post_json("chat/completions", payload)
        choices = response_payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RuntimeError("OpenAI chat completion response did not include choices.")
        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            raise RuntimeError("OpenAI chat completion choice must be an object.")
        message_payload = first_choice.get("message")
        if not isinstance(message_payload, dict):
            raise RuntimeError("OpenAI chat completion choice missing message payload.")
        content = _read_openai_message_content(message_payload.get("content"))
        if not content:
            raise RuntimeError("OpenAI chat completion returned an empty assistant message.")
        usage = _normalize_usage_payload(response_payload.get("usage"))
        return ChatGenerationResult(
            answer=content,
            provider=self.provider_name,
            model=self.model,
            usage=usage,
            debug_payload={
                "developer_prompt": developer_prompt,
                "user_prompt": user_prompt,
                "transcript": _serialize_transcript_debug(transcript),
            },
        )

    def _run_web_search(
        self,
        *,
        developer_prompt: str,
        user_prompt: str,
        transcript: Sequence[ProviderTranscriptMessage] = (),
    ) -> ChatGenerationResult:
        del transcript
        payload = self._apply_openrouter_provider_preferences(
            {
                "model": self.model,
                "instructions": developer_prompt,
                "input": user_prompt,
                "tools": [{"type": "web_search"}],
            }
        )
        response_payload = self._post_json("responses", payload)
        answer = _read_openai_responses_output_text(response_payload)
        if not answer:
            raise RuntimeError("OpenAI responses request returned an empty assistant message.")
        usage = _normalize_usage_payload(response_payload.get("usage"))
        return ChatGenerationResult(
            answer=answer,
            provider=self.provider_name,
            model=self.model,
            usage=usage,
            debug_payload={
                "developer_prompt": developer_prompt,
                "user_prompt": user_prompt,
                "web_search_used": True,
            },
            citations=_extract_openai_web_citations(response_payload),
        )

    def _apply_openrouter_provider_preferences(
        self, payload: dict[str, object]
    ) -> dict[str, object]:
        if self.provider_name != "openrouter":
            return payload
        provider_slug = (self.openrouter_provider_slug or "").strip()
        if not provider_slug:
            return payload
        return {
            **payload,
            "provider": {
                "order": [provider_slug],
                "allow_fallbacks": False,
            },
        }


@dataclass(slots=True)
class AnthropicChatProvider(BaseHttpChatProvider):
    api_key: str
    base_url: str
    model: str
    temperature: float
    timeout_seconds: float
    transport: HttpTransport
    anthropic_version: str = "2023-06-01"
    max_tokens: int = 800
    provider_name: str = "anthropic"

    def _request_headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": self.anthropic_version,
            "content-type": "application/json",
        }

    def _run_completion(
        self,
        *,
        transcript: Sequence[ProviderTranscriptMessage],
        temperature: float | None = None,
    ) -> ChatGenerationResult:
        developer_prompt, user_prompt = split_transcript_for_debug(transcript)
        payload = {
            "model": self.model,
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": self.max_tokens,
            "system": developer_prompt,
            "messages": _build_anthropic_transcript_messages(transcript),
        }
        response_payload = self._post_json("messages", payload)
        content = _read_anthropic_message_content(response_payload.get("content"))
        if not content:
            raise RuntimeError("Anthropic messages response returned an empty assistant message.")
        usage = _normalize_anthropic_usage_payload(response_payload.get("usage"))
        return ChatGenerationResult(
            answer=content,
            provider="anthropic",
            model=self.model,
            usage=usage,
            debug_payload={
                "developer_prompt": developer_prompt,
                "user_prompt": user_prompt,
                "transcript": _serialize_transcript_debug(transcript),
            },
        )

    def _run_web_search(
        self,
        *,
        developer_prompt: str,
        user_prompt: str,
        transcript: Sequence[ProviderTranscriptMessage] = (),
    ) -> ChatGenerationResult:
        resolved_transcript = (
            tuple(transcript)
            if transcript
            else build_conversation_transcript(
                developer_prompt=developer_prompt,
                conversation_history=(),
                user_prompt=user_prompt,
            )
        )
        developer_prompt, user_prompt = split_transcript_for_debug(resolved_transcript)
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "system": developer_prompt,
            "messages": _build_anthropic_transcript_messages(resolved_transcript),
            "tools": [
                {
                    "type": "web_search_20250305",
                    "name": "web_search",
                    "max_uses": 5,
                }
            ],
        }
        response_payload = self._post_json("messages", payload)
        answer = _read_anthropic_message_content(response_payload.get("content"))
        if not answer:
            raise RuntimeError("Anthropic web search request returned an empty assistant message.")
        usage = _normalize_anthropic_usage_payload(response_payload.get("usage"))
        return ChatGenerationResult(
            answer=answer,
            provider="anthropic",
            model=self.model,
            usage=usage,
            debug_payload={
                "developer_prompt": developer_prompt,
                "user_prompt": user_prompt,
                "transcript": _serialize_transcript_debug(resolved_transcript),
                "web_search_used": True,
            },
            citations=_extract_anthropic_web_citations(response_payload),
        )


def build_default_chat_provider(settings: Settings | None = None) -> ChatProvider:
    return _build_disabled_chat_provider("Chat provider is not configured.")


def build_chat_provider_from_configuration(
    configuration: ResolvedChatConfiguration,
) -> ChatProvider:
    provider = configuration.provider.strip().lower()
    if provider in {"", "preview", "disabled"}:
        return _build_disabled_chat_provider("Chat provider is not configured.")

    if provider not in {"openai", "openrouter", "gemini", "mistral"}:
        if provider != "anthropic":
            return _build_disabled_chat_provider(
                f"Unsupported chat provider: {configuration.provider}"
            )

        if not configuration.api_key:
            return _build_disabled_chat_provider("Chat provider secret is unavailable.")
        if not configuration.model:
            return _build_disabled_chat_provider("Chat model is not configured.")

        return AnthropicChatProvider(
            api_key=configuration.api_key,
            base_url=configuration.base_url,
            model=configuration.model,
            temperature=configuration.temperature,
            timeout_seconds=configuration.timeout_seconds,
            transport=UrlLibHttpTransport(),
        )

    if not configuration.api_key:
        return _build_disabled_chat_provider("Chat provider secret is unavailable.")
    if not configuration.model:
        return _build_disabled_chat_provider("Chat model is not configured.")

    return OpenAIChatProvider(
        api_key=configuration.api_key,
        base_url=configuration.base_url,
        model=configuration.model,
        temperature=configuration.temperature,
        timeout_seconds=configuration.timeout_seconds,
        transport=UrlLibHttpTransport(),
        provider_name=provider,
        openrouter_provider_slug=configuration.openrouter_provider_slug,
    )


def build_general_generation_prompts(
    *,
    message: str,
    conversation_history: Sequence[ChatConversationTurn] = (),
) -> tuple[str, str]:
    developer_prompt = (
        "You are Data Genie, a helpful assistant. "
        "Answer the user's question directly and concisely. "
        "If you are unsure, say so plainly."
    )
    prompt_sections: list[str] = []
    if conversation_history:
        prompt_sections.extend(
            [
                "Recent conversation:",
                *[
                    f"{turn.role.title()}: {turn.content.strip()}"
                    for turn in conversation_history
                    if turn.content.strip()
                ],
                "",
            ]
        )
    prompt_sections.append(f"Question: {message.strip()}")
    user_prompt = "\n\n".join(prompt_sections)
    return developer_prompt, user_prompt


def build_conversation_transcript(
    *,
    developer_prompt: str,
    conversation_history: Sequence[ChatConversationTurn],
    user_prompt: str,
) -> tuple[ProviderTranscriptMessage, ...]:
    transcript: list[ProviderTranscriptMessage] = [
        ProviderTranscriptMessage(role="developer", content=developer_prompt)
    ]
    for turn in conversation_history:
        content = turn.content.strip()
        if not content:
            continue
        if turn.role == "assistant":
            transcript.append(ProviderTranscriptMessage(role="assistant", content=content))
            continue
        transcript.append(ProviderTranscriptMessage(role="user", content=content))
    transcript.append(ProviderTranscriptMessage(role="user", content=user_prompt))
    return tuple(transcript)


def split_transcript_for_debug(
    transcript: Sequence[ProviderTranscriptMessage],
) -> tuple[str, str]:
    developer_prompt = ""
    user_prompt = ""
    for entry in transcript:
        if entry.role == "developer" and entry.content and not developer_prompt:
            developer_prompt = entry.content
        if entry.role == "user" and entry.content:
            user_prompt = entry.content
    return developer_prompt, user_prompt


def _serialize_transcript_debug(
    transcript: Sequence[ProviderTranscriptMessage],
) -> list[dict[str, object]]:
    return [
        {
            "role": entry.role,
            "content": entry.content or "",
        }
        for entry in transcript
    ]


def _read_openai_message_content(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, list):
        return ""

    parts: list[str] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "text":
            continue
        text = item.get("text")
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    return "\n".join(parts).strip()


def _normalize_usage_payload(value: object) -> dict[str, int] | None:
    if not isinstance(value, dict):
        return None
    usage: dict[str, int] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        entry = value.get(key)
        if isinstance(entry, int):
            usage[key] = entry
    input_tokens = value.get("input_tokens")
    output_tokens = value.get("output_tokens")
    if isinstance(input_tokens, int):
        usage.setdefault("prompt_tokens", input_tokens)
    if isinstance(output_tokens, int):
        usage.setdefault("completion_tokens", output_tokens)
    if usage and "total_tokens" not in usage:
        usage["total_tokens"] = usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)
    return usage or None


def _normalize_anthropic_usage_payload(value: object) -> dict[str, int] | None:
    if not isinstance(value, dict):
        return None

    input_tokens = value.get("input_tokens")
    output_tokens = value.get("output_tokens")
    usage: dict[str, int] = {}

    if isinstance(input_tokens, int):
        usage["prompt_tokens"] = input_tokens
    if isinstance(output_tokens, int):
        usage["completion_tokens"] = output_tokens
    if usage:
        usage["total_tokens"] = usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)
    return usage or None


def _read_anthropic_message_content(value: object) -> str | None:
    if not isinstance(value, list):
        return None

    content_parts: list[str] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "text":
            continue
        text = item.get("text")
        if isinstance(text, str) and text.strip():
            content_parts.append(text.strip())

    if not content_parts:
        return None
    return "\n\n".join(content_parts)


def _read_openai_responses_output_text(payload: object) -> str:
    if not isinstance(payload, dict):
        raise RuntimeError("OpenAI responses request must return a JSON object.")
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()
    output = payload.get("output")
    if not isinstance(output, list):
        return ""
    content_parts: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "message":
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for entry in content:
            if not isinstance(entry, dict):
                continue
            text = entry.get("text")
            if isinstance(text, str) and text.strip():
                content_parts.append(text.strip())
    return "\n\n".join(content_parts).strip()


def supports_provider_web_search(provider: str, model: str | None) -> bool:
    normalized_provider = provider.strip().lower()
    normalized_model = (model or "").strip().lower()
    if normalized_provider == "openai":
        return bool(normalized_model)
    if normalized_provider == "openrouter":
        return False
    if normalized_provider == "anthropic":
        return normalized_model.startswith("claude")
    return False


def _extract_openai_web_citations(payload: object) -> tuple[ChatCitationRecord, ...]:
    if not isinstance(payload, dict):
        return ()
    citations: list[ChatCitationRecord] = []
    output = payload.get("output")
    if not isinstance(output, list):
        return ()
    for item in output:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for entry in content:
            if not isinstance(entry, dict):
                continue
            text = entry.get("text") if isinstance(entry.get("text"), str) else None
            annotations = entry.get("annotations")
            if not isinstance(annotations, list):
                continue
            for annotation in annotations:
                if not isinstance(annotation, dict):
                    continue
                url = _read_string_from_mapping(annotation, "url")
                title = _read_string_from_mapping(annotation, "title") or url or "Web result"
                quote = (
                    _read_string_from_mapping(annotation, "quote")
                    or _read_string_from_mapping(annotation, "cited_text")
                    or _extract_annotation_span(annotation, text)
                )
                citations.append(
                    ChatCitationRecord(
                        kind="web",
                        connector_type="web",
                        title=title,
                        source_url=url,
                        citation_text=quote,
                        snippet=quote or title,
                    )
                )
    return _dedupe_web_citations(citations)


def _extract_anthropic_web_citations(payload: object) -> tuple[ChatCitationRecord, ...]:
    if not isinstance(payload, dict):
        return ()
    content = payload.get("content")
    if not isinstance(content, list):
        return ()
    citations: list[ChatCitationRecord] = []
    for entry in content:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "text":
            text = entry.get("text") if isinstance(entry.get("text"), str) else None
            for citation in (
                entry.get("citations", []) if isinstance(entry.get("citations"), list) else []
            ):
                if not isinstance(citation, dict):
                    continue
                url = _read_string_from_mapping(citation, "url")
                title = _read_string_from_mapping(citation, "title") or url or "Web result"
                quote = (
                    _read_string_from_mapping(citation, "cited_text")
                    or _read_string_from_mapping(citation, "quote")
                    or _extract_annotation_span(citation, text)
                )
                citations.append(
                    ChatCitationRecord(
                        kind="web",
                        connector_type="web",
                        title=title,
                        source_url=url,
                        citation_text=quote,
                        snippet=quote or title,
                    )
                )
        nested_content = entry.get("content")
        if isinstance(nested_content, list):
            for nested_entry in nested_content:
                if not isinstance(nested_entry, dict):
                    continue
                url = _read_string_from_mapping(nested_entry, "url")
                title = _read_string_from_mapping(nested_entry, "title")
                if not url and not title:
                    continue
                snippet = (
                    _read_string_from_mapping(nested_entry, "snippet")
                    or _read_string_from_mapping(nested_entry, "text")
                    or title
                    or url
                    or "Web result"
                )
                citations.append(
                    ChatCitationRecord(
                        kind="web",
                        connector_type="web",
                        title=title or url or "Web result",
                        source_url=url,
                        snippet=snippet,
                        citation_text=_read_string_from_mapping(nested_entry, "snippet"),
                    )
                )
    return _dedupe_web_citations(citations)


def _dedupe_web_citations(
    citations: Sequence[ChatCitationRecord],
) -> tuple[ChatCitationRecord, ...]:
    deduped: list[ChatCitationRecord] = []
    seen: set[str] = set()
    for citation in citations:
        key = citation.source_url or citation.title.strip().casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(citation)
    return tuple(deduped)


def _read_string_from_mapping(value: dict[str, object], key: str) -> str | None:
    entry = value.get(key)
    if not isinstance(entry, str):
        return None
    normalized = entry.strip()
    return normalized or None


def _extract_annotation_span(annotation: dict[str, object], text: str | None) -> str | None:
    if not text:
        return None
    start_index = annotation.get("start_index")
    end_index = annotation.get("end_index")
    if not isinstance(start_index, int) or not isinstance(end_index, int):
        return None
    if start_index < 0 or end_index <= start_index or end_index > len(text):
        return None
    snippet = text[start_index:end_index].strip()
    return snippet or None


def _build_openai_transcript_messages(
    transcript: Sequence[ProviderTranscriptMessage], *, provider_name: str | None = None
) -> list[dict[str, object]]:
    return [
        {
            "role": ("developer" if provider_name == "openai" else "system")
            if entry.role == "developer"
            else entry.role,
            "content": entry.content or "",
        }
        for entry in transcript
    ]


def _build_anthropic_transcript_messages(
    transcript: Sequence[ProviderTranscriptMessage],
) -> list[dict[str, object]]:
    return [
        {"role": entry.role, "content": entry.content or ""}
        for entry in transcript
        if entry.role != "developer"
    ]
