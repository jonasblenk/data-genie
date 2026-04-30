from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from app.chat.providers import ChatConversationTurn
from app.db.models import ChatMessage, ChatRole
from app.retrieval.service import RetrievalSearchHit

MAX_CONVERSATION_HISTORY_TURNS = 8
MAX_CONTEXTUAL_RETRIEVAL_USER_TURNS = 2
MAX_CONVERSATION_HISTORY_CHAR_BUDGET = 2400
MAX_VERBATIM_HISTORY_TURNS = 4
MAX_SUMMARIZED_HISTORY_TURNS = 6
MAX_SUMMARIZED_TURN_CHARS = 160
MIN_HISTORY_SUMMARY_CHAR_BUDGET = 180


def should_auto_update_chat_session_title(
    *,
    current_title: str | None,
    previous_latest_user_message: str,
) -> bool:
    normalized_title = normalize_chat_session_title(current_title)
    if normalized_title is None:
        return True
    return normalized_title == normalize_chat_session_title(previous_latest_user_message)


def build_grounded_answer(
    *,
    message: str,
    hits: Sequence[RetrievalSearchHit],
    fallback_reason: str | None = None,
) -> str:
    if not hits:
        return (
            "I could not find an authorized indexed source that answers this yet. "
            "Try a broader question or change the source scope."
        )

    if fallback_reason == "not_configured":
        lead = (
            "The LLM is not configured right now, so I cannot synthesize an answer from the indexed sources. "
            "You can review the cited sources below until this is fixed."
        )
    else:
        lead = "I found relevant indexed sources, but the live synthesis step is unavailable right now."

    summary_lines = [lead]
    if message.strip():
        summary_lines.append(f'Question: "{message.strip()}"')
    summary_lines.append("Most relevant sources:")
    for index, hit in enumerate(hits[:3], start=1):
        snippet = _clean_grounded_summary_snippet(hit.snippet)
        if snippet:
            summary_lines.append(f"- [{index}] {hit.title}: {snippet}")
        else:
            summary_lines.append(f"- [{index}] {hit.title}")

    return "\n".join(summary_lines)


def build_general_fallback_answer(*, message: str) -> str:
    return (
        "General chat is configured to answer without indexed sources, but the live model is not available right now. "
        f'Please try again later for "{message.strip()}".'
    )


def expand_chat_citation_limit(limit: int) -> int:
    return max(limit * 5, limit)


def dedupe_retrieval_hits_by_document(
    hits: Sequence[RetrievalSearchHit],
    *,
    limit: int | None = None,
) -> list[RetrievalSearchHit]:
    deduped_hits: list[RetrievalSearchHit] = []
    seen_document_ids: set[UUID] = set()

    for hit in hits:
        if hit.document_id in seen_document_ids:
            continue

        seen_document_ids.add(hit.document_id)
        deduped_hits.append(hit)

        if limit is not None and len(deduped_hits) >= limit:
            break

    return deduped_hits


def dedupe_serialized_chat_citations(citations: Sequence[dict[str, object]]) -> list[dict[str, object]]:
    deduped_citations: list[dict[str, object]] = []
    seen_document_ids: set[str] = set()

    for citation in citations:
        document_id = citation.get("document_id")
        if document_id is None:
            deduped_citations.append(citation)
            continue

        normalized_document_id = str(document_id)
        if normalized_document_id in seen_document_ids:
            continue

        seen_document_ids.add(normalized_document_id)
        deduped_citations.append(citation)

    return deduped_citations


def normalize_chat_mode(chat_mode: str) -> str:
    normalized_chat_mode = chat_mode.strip().lower() or "grounded"
    if normalized_chat_mode not in {"grounded", "general"}:
        normalized_chat_mode = "grounded"
    return normalized_chat_mode


def normalize_chat_session_title(title: str | None) -> str | None:
    if title is None:
        return None
    normalized_title = title.strip()
    if not normalized_title:
        return None
    return normalized_title[:255]


def build_conversation_history_turns(
    messages: Sequence[ChatMessage],
    *,
    limit: int = MAX_CONVERSATION_HISTORY_TURNS,
    char_budget: int = MAX_CONVERSATION_HISTORY_CHAR_BUDGET,
    verbatim_turn_limit: int = MAX_VERBATIM_HISTORY_TURNS,
) -> list[ChatConversationTurn]:
    history: list[ChatConversationTurn] = []
    for message in messages:
        content = message.content.strip()
        if not content:
            continue
        history.append(
            ChatConversationTurn(
                role=message.role.value,
                content=content,
            )
        )
    if limit <= 0:
        return []
    capped_history = history[-limit:]
    if char_budget <= 0:
        return capped_history
    if _estimate_conversation_history_chars(capped_history) <= char_budget:
        return capped_history

    bounded_verbatim_limit = max(1, verbatim_turn_limit)
    kept_verbatim_turns: list[ChatConversationTurn] = []
    kept_verbatim_chars = 0
    for turn in reversed(capped_history[-bounded_verbatim_limit:]):
        estimated_chars = _estimate_turn_chars(turn)
        if kept_verbatim_turns and kept_verbatim_chars + estimated_chars > char_budget:
            break
        kept_verbatim_turns.insert(0, turn)
        kept_verbatim_chars += estimated_chars

    if not kept_verbatim_turns:
        kept_verbatim_turns = [capped_history[-1]]
        kept_verbatim_chars = _estimate_turn_chars(capped_history[-1])

    remaining_budget = max(char_budget - kept_verbatim_chars, 0)
    summarized_turns = capped_history[: len(capped_history) - len(kept_verbatim_turns)]
    summary_turn = _build_history_summary_turn(
        summarized_turns,
        max_chars=remaining_budget,
    )
    if summary_turn is None:
        return kept_verbatim_turns
    return [summary_turn, *kept_verbatim_turns]


def build_contextual_retrieval_query(
    *,
    message: str,
    messages: Sequence[ChatMessage],
    prior_user_turn_limit: int = MAX_CONTEXTUAL_RETRIEVAL_USER_TURNS,
) -> str:
    normalized_message = message.strip()
    if not normalized_message or prior_user_turn_limit <= 0:
        return normalized_message

    prior_user_turns = [
        entry.content.strip()
        for entry in messages
        if entry.role == ChatRole.USER and entry.content.strip()
    ][-prior_user_turn_limit:]
    if not prior_user_turns:
        return normalized_message

    return "\n".join(
        [
            "Conversation context from earlier user turns:",
            *[f"- {turn}" for turn in prior_user_turns],
            f"Current user question: {normalized_message}",
        ]
    )


def derive_latest_user_message_from_messages(messages: Sequence[ChatMessage]) -> str:
    for message in reversed(messages):
        if message.role == ChatRole.USER:
            return message.content
    return ""


def sort_chat_messages_for_display(messages: Sequence[ChatMessage]) -> list[ChatMessage]:
    indexed_messages = list(enumerate(messages))
    sorted_messages = sorted(
        indexed_messages,
        key=lambda entry: (
            entry[1].created_at,
            0 if entry[1].role == ChatRole.USER else 1,
            entry[0],
        ),
    )
    return [message for _, message in sorted_messages]


def encode_pseudo_id(index: int) -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    base = len(alphabet)
    return f"{alphabet[(index // base) % base]}{alphabet[index % base]}"


def _estimate_turn_chars(turn: ChatConversationTurn) -> int:
    return len(turn.role) + len(turn.content) + 12


def _estimate_conversation_history_chars(turns: Sequence[ChatConversationTurn]) -> int:
    return sum(_estimate_turn_chars(turn) for turn in turns)


def _build_history_summary_turn(
    turns: Sequence[ChatConversationTurn],
    *,
    max_chars: int,
) -> ChatConversationTurn | None:
    if not turns or max_chars < MIN_HISTORY_SUMMARY_CHAR_BUDGET:
        return None

    summary_lines = ["Earlier conversation summary:"]
    summarized_turns = turns[-MAX_SUMMARIZED_HISTORY_TURNS:]
    omitted_count = max(len(turns) - len(summarized_turns), 0)
    if omitted_count > 0:
        summary_lines.append(f"- {omitted_count} earlier turn(s) omitted for prompt budget.")

    for turn in summarized_turns:
        content = _clip_summary_content(turn.content, max_length=MAX_SUMMARIZED_TURN_CHARS)
        if not content:
            continue
        summary_lines.append(f"- {turn.role.title()}: {content}")

    content = "\n".join(summary_lines).strip()
    if len(content) > max_chars:
        clipped = content[: max_chars - 3].rstrip()
        if "\n" in clipped:
            clipped = clipped.rsplit("\n", 1)[0].rstrip()
        if len(clipped) < len("Earlier conversation summary:"):
            return None
        content = f"{clipped}..."
    if not content:
        return None
    return ChatConversationTurn(role="user", content=content)


def _clip_summary_content(content: str, *, max_length: int) -> str:
    collapsed = " ".join(content.split()).strip()
    if len(collapsed) <= max_length:
        return collapsed
    clipped = collapsed[: max_length - 3].rstrip()
    if " " in clipped:
        clipped = clipped.rsplit(" ", 1)[0]
    return f"{clipped}..."


def _clean_grounded_summary_snippet(snippet: str, *, max_length: int = 180) -> str:
    import re

    collapsed = " ".join(snippet.split())
    collapsed = re.sub(r"\b(Document|Path|Owners|Content):\s*", "", collapsed)
    collapsed = re.sub(r"\s+\|\s+", " ", collapsed)
    collapsed = re.sub(r"(?:\s*/\s*){3,}", " ", collapsed)
    collapsed = re.sub(r"\s{2,}", " ", collapsed).strip(" .")
    if "|" in collapsed:
        collapsed = collapsed.split("|", 1)[0].strip()
    if len(collapsed) <= max_length:
        return collapsed
    clipped = collapsed[: max_length - 3].rstrip()
    if " " in clipped:
        clipped = clipped.rsplit(" ", 1)[0]
    return f"{clipped}..."
