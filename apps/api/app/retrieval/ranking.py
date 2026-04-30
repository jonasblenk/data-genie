from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
import re
from time import monotonic
import unicodedata

from data_genie_plugin_base import ConnectorType

from app.retrieval.types import RetrievedChunkCandidate, RetrievalSearchHit, ScoredRetrievalCandidate

RERANK_POOL_MULTIPLIER = 4
MIN_RERANK_CANDIDATES = 12


def search_retrieval_candidates(
    candidates: Sequence[RetrievedChunkCandidate],
    *,
    query: str,
    principal_ids: Sequence[str],
    limit: int,
    connector_types: Sequence[ConnectorType] = (),
) -> list[RetrievalSearchHit]:
    hits, _debug = search_retrieval_candidates_with_debug(
        candidates,
        query=query,
        principal_ids=principal_ids,
        limit=limit,
        connector_types=connector_types,
    )
    return hits


def search_retrieval_candidates_with_debug(
    candidates: Sequence[RetrievedChunkCandidate],
    *,
    query: str,
    principal_ids: Sequence[str],
    limit: int,
    connector_types: Sequence[ConnectorType] = (),
) -> tuple[list[RetrievalSearchHit], dict[str, int]]:
    query_terms = normalize_query_terms(query)
    if not query_terms or not principal_ids:
        return [], {
            "rerank_ms": 0,
            "reranked_candidate_count": 0,
            "rerank_promoted_count": 0,
        }

    allowed_principals = set(principal_ids)
    allowed_connector_types = set(connector_types)
    scored_matches: list[ScoredRetrievalCandidate] = []

    for candidate in candidates:
        if allowed_connector_types and candidate.connector_type not in allowed_connector_types:
            continue
        if not allowed_principals.intersection(candidate.allowed_principal_ids):
            continue

        raw_score, matched_terms = _score_candidate(
            candidate,
            query_terms,
        )
        if candidate.vector_distance is not None:
            raw_score += _vector_similarity_bonus(candidate.vector_distance)
        raw_score += _reciprocal_rank_fusion_bonus(candidate)
        if raw_score <= 0:
            continue

        score = _score_percentage(
            raw_score,
            query_terms=query_terms,
            include_vector_bonus=candidate.vector_distance is not None,
            include_rrf_bonus=(candidate.vector_rank is not None or candidate.lexical_rank is not None),
        )
        scored_matches.append(
            ScoredRetrievalCandidate(
                candidate=candidate,
                matched_terms=matched_terms,
                raw_score=raw_score,
                score=score,
                first_stage_rank=0,
                rerank_score=raw_score,
            )
        )

    rerank_started_at = monotonic()
    ranked_matches, reranked_candidate_count = _rerank_scored_candidates(
        scored_matches,
        query_terms=query_terms,
        limit=limit,
    )
    rerank_ms = duration_ms(rerank_started_at)
    return (
        [_build_search_hit(match) for match in ranked_matches[:limit]],
        {
            "rerank_ms": rerank_ms,
            "reranked_candidate_count": reranked_candidate_count,
            "rerank_promoted_count": sum(
                1
                for index, match in enumerate(ranked_matches, start=1)
                if index <= limit and match.first_stage_rank > index
            ),
        },
    )


def normalize_query_terms(query: str) -> tuple[str, ...]:
    seen: set[str] = set()
    terms: list[str] = []
    normalized_query = normalize_search_text(query)
    for term in re.findall(r"[^\W_]+(?:[:_-][^\W_]+)*", normalized_query, flags=re.UNICODE):
        if term not in seen:
            seen.add(term)
            terms.append(term)
    return tuple(terms)


def duration_ms(started_at: float) -> int:
    return max(0, round((monotonic() - started_at) * 1000))


def candidate_path_text(candidate: RetrievedChunkCandidate) -> str:
    path_text = candidate.document_metadata.get("path_text")
    if isinstance(path_text, str):
        normalized_path_text = path_text.strip()
        if normalized_path_text:
            return normalized_path_text

    path = candidate.document_metadata.get("path")
    if isinstance(path, list):
        normalized_segments = [segment.strip() for segment in path if isinstance(segment, str) and segment.strip()]
        return " / ".join(normalized_segments)

    return ""


def normalize_search_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def _rerank_scored_candidates(
    matches: Sequence[ScoredRetrievalCandidate],
    *,
    query_terms: Sequence[str],
    limit: int,
) -> tuple[list[ScoredRetrievalCandidate], int]:
    if not matches:
        return [], 0

    first_stage_ranked = sorted(matches, key=_first_stage_sort_key, reverse=True)
    pool_size = min(len(first_stage_ranked), max(limit * RERANK_POOL_MULTIPLIER, MIN_RERANK_CANDIDATES))

    reranked_pool = [
        ScoredRetrievalCandidate(
            candidate=match.candidate,
            matched_terms=match.matched_terms,
            raw_score=match.raw_score,
            score=match.score,
            first_stage_rank=index,
            rerank_score=match.raw_score
            + _second_stage_rerank_bonus(match.candidate, query_terms=query_terms, matched_terms=match.matched_terms),
        )
        for index, match in enumerate(first_stage_ranked[:pool_size], start=1)
    ]
    reranked_pool.sort(key=_second_stage_sort_key, reverse=True)

    remainder = [
        ScoredRetrievalCandidate(
            candidate=match.candidate,
            matched_terms=match.matched_terms,
            raw_score=match.raw_score,
            score=match.score,
            first_stage_rank=index,
            rerank_score=match.raw_score,
        )
        for index, match in enumerate(first_stage_ranked[pool_size:], start=pool_size + 1)
    ]
    return reranked_pool + remainder, pool_size


def _first_stage_sort_key(match: ScoredRetrievalCandidate) -> tuple[int, datetime, int]:
    return (
        match.raw_score,
        match.candidate.source_updated_at or datetime.min.replace(tzinfo=UTC),
        -match.candidate.chunk_index,
    )


def _second_stage_sort_key(match: ScoredRetrievalCandidate) -> tuple[int, int, datetime, int]:
    return (
        match.rerank_score,
        match.raw_score,
        match.candidate.source_updated_at or datetime.min.replace(tzinfo=UTC),
        -match.candidate.chunk_index,
    )


def _build_search_hit(match: ScoredRetrievalCandidate) -> RetrievalSearchHit:
    candidate = match.candidate
    path_text = candidate_path_text(candidate)
    return RetrievalSearchHit(
        document_id=candidate.document_id,
        chunk_id=candidate.chunk_id,
        connector_type=candidate.connector_type,
        title=candidate.title,
        source_url=candidate.source_url,
        citation_text=candidate.citation_text,
        path=path_text or None,
        snippet=_build_snippet(
            candidate.content,
            match.matched_terms,
            path_text=path_text,
        ),
        score=match.score,
    )


def _score_candidate(
    candidate: RetrievedChunkCandidate,
    query_terms: Sequence[str],
) -> tuple[int, tuple[str, ...]]:
    title = normalize_search_text(candidate.title)
    citation_text = normalize_search_text(candidate.citation_text or "")
    content = normalize_search_text(candidate.content)
    path_text = normalize_search_text(candidate_path_text(candidate))
    full_query = " ".join(query_terms)

    score = 0
    matched_terms: list[str] = []

    if full_query and full_query in title:
        score += 30
    if full_query and full_query in citation_text:
        score += 20
    if full_query and full_query in path_text:
        score += 20
    if full_query and full_query in content:
        score += 15

    for term in query_terms:
        matched = False
        if term in title:
            score += 20
            matched = True
        if term in citation_text:
            score += 10
            matched = True
        if term in path_text:
            score += 6
            matched = True
        if term in content:
            score += 5
            matched = True
        if matched:
            matched_terms.append(term)

    matched_term_count = len(matched_terms)
    if matched_term_count:
        score += matched_term_count * 4
        if matched_term_count == len(query_terms):
            score += 20

    return score, tuple(matched_terms)


def _second_stage_rerank_bonus(
    candidate: RetrievedChunkCandidate,
    *,
    query_terms: Sequence[str],
    matched_terms: Sequence[str],
) -> int:
    if not query_terms:
        return 0

    matched_term_count = len(set(matched_terms))
    coverage_bonus = round((matched_term_count / len(query_terms)) * 24)
    field_coverage_bonus = _matching_field_count(candidate, query_terms) * 3
    ordered_phrase_bonus = _ordered_query_term_bonus(candidate, query_terms)
    return coverage_bonus + field_coverage_bonus + ordered_phrase_bonus


def _matching_field_count(candidate: RetrievedChunkCandidate, query_terms: Sequence[str]) -> int:
    fields = (
        normalize_search_text(candidate.title),
        normalize_search_text(candidate.citation_text or ""),
        normalize_search_text(candidate_path_text(candidate)),
        normalize_search_text(candidate.content),
    )
    matching_fields = 0
    for field_value in fields:
        if field_value and any(term in field_value for term in query_terms):
            matching_fields += 1
    return matching_fields


def _ordered_query_term_bonus(candidate: RetrievedChunkCandidate, query_terms: Sequence[str]) -> int:
    normalized_fields = (
        normalize_search_text(candidate.title),
        normalize_search_text(candidate.citation_text or ""),
        normalize_search_text(candidate_path_text(candidate)),
        normalize_search_text(candidate.content),
    )
    phrase = " ".join(query_terms)
    best_bonus = 0

    for field_value in normalized_fields:
        if not field_value:
            continue
        if phrase and phrase in field_value:
            best_bonus = max(best_bonus, 18)
            continue

        ordered_matches = 0
        position = 0
        for term in query_terms:
            next_position = field_value.find(term, position)
            if next_position < 0:
                break
            ordered_matches += 1
            position = next_position + len(term)
        if ordered_matches >= 2:
            best_bonus = max(best_bonus, ordered_matches * 4)

    return best_bonus


def _vector_similarity_bonus(distance: float) -> int:
    clamped_distance = min(max(distance, 0.0), 2.0)
    similarity = 1.0 - clamped_distance
    return max(int(round(similarity * 10)), 0)


def _score_percentage(
    raw_score: int,
    *,
    query_terms: Sequence[str],
    include_vector_bonus: bool,
    include_rrf_bonus: bool,
) -> int:
    max_score = _max_raw_score(
        query_terms,
        include_vector_bonus=include_vector_bonus,
        include_rrf_bonus=include_rrf_bonus,
    )
    if max_score <= 0:
        return 0
    return min(int(round((raw_score / max_score) * 99)), 99)


def _max_raw_score(
    query_terms: Sequence[str],
    *,
    include_vector_bonus: bool,
    include_rrf_bonus: bool,
) -> int:
    if not query_terms:
        return 0

    full_query_bonus = 30 + 20 + 20 + 15
    per_term_bonus = 20 + 10 + 6 + 5 + 4
    all_terms_bonus = 20
    vector_bonus = 10 if include_vector_bonus else 0
    rrf_bonus = 20 if include_rrf_bonus else 0
    return full_query_bonus + (len(query_terms) * per_term_bonus) + all_terms_bonus + vector_bonus + rrf_bonus


def _reciprocal_rank_fusion_bonus(candidate: RetrievedChunkCandidate) -> int:
    rrf_score = 0.0
    for rank in (candidate.vector_rank, candidate.lexical_rank):
        if rank is None or rank <= 0:
            continue
        rrf_score += 1.0 / (rank + 60)
    return int(round(rrf_score * 600))


def _build_snippet(
    content: str,
    matched_terms: Sequence[str],
    *,
    path_text: str | None = None,
    max_length: int = 220,
) -> str:
    collapsed = _normalize_snippet_source(content)
    if path_text and any(term in normalize_search_text(path_text) for term in matched_terms):
        return f"Path: {path_text}"
    if len(collapsed) <= max_length:
        return collapsed

    start = 0
    lowered = normalize_search_text(collapsed)
    for term in matched_terms:
        index = lowered.find(term)
        if index >= 0:
            start = max(index - 60, 0)
            break

    end = min(start + max_length, len(collapsed))
    snippet = collapsed[start:end].strip()
    if start > 0:
        snippet = f"...{snippet}"
    if end < len(collapsed):
        snippet = f"{snippet}..."
    return snippet


def _normalize_snippet_source(content: str) -> str:
    lines = [line.strip() for line in content.splitlines()]
    cleaned_lines: list[str] = []
    in_content_section = False

    for line in lines:
        if not line:
            continue
        if line == "Content:":
            in_content_section = True
            continue
        if line.startswith(("Document:", "Path:", "Owners:")):
            continue
        if _is_noisy_tabular_line(line):
            continue
        if in_content_section or len(cleaned_lines) < 2:
            cleaned_lines.append(line)

    normalized = " ".join(" ".join(cleaned_lines).split())
    if normalized:
        return normalized
    return " ".join(content.split())


def _is_noisy_tabular_line(line: str) -> bool:
    pipe_count = line.count("|")
    slash_count = line.count("/")
    if pipe_count >= 3:
        return True
    if slash_count >= 6:
        return True
    uppercase_digit_tokens = re.findall(r"[A-Z0-9_./-]{4,}", line)
    return len(uppercase_digit_tokens) >= 6
