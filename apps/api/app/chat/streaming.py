from __future__ import annotations

import json


def format_sse_event(*, event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def chunk_text_for_stream(text: str, *, chunk_size: int = 160) -> list[str]:
    normalized = text.strip()
    if not normalized:
        return []

    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(len(normalized), start + chunk_size)
        if end < len(normalized):
            split = normalized.rfind(" ", start, end)
            if split > start:
                end = split + 1
        chunks.append(normalized[start:end])
        start = end
    return chunks
