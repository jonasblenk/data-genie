"""Backfill tool_kind in stored chat tool call payloads.

Revision ID: 20260415_0016
Revises: 20260401_0015
Create Date: 2026-04-15 17:25:00
"""

from __future__ import annotations

from alembic import op


revision = "20260415_0016"
down_revision = "20260401_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        WITH transformed AS (
            SELECT
                chat_messages.id,
                COALESCE(
                    jsonb_agg(
                        CASE
                            WHEN tool_call.value ? 'tool_kind' THEN tool_call.value
                            WHEN inferred.tool_kind IS NOT NULL
                                THEN jsonb_set(
                                    tool_call.value,
                                    '{tool_kind}',
                                    to_jsonb(inferred.tool_kind),
                                    true
                                )
                            ELSE tool_call.value
                        END
                        ORDER BY tool_call.ordinality
                    ),
                    '[]'::jsonb
                ) AS tool_calls_json
            FROM chat_messages
            CROSS JOIN LATERAL jsonb_array_elements(chat_messages.tool_calls_json)
                WITH ORDINALITY AS tool_call(value, ordinality)
            CROSS JOIN LATERAL (
                SELECT
                    CASE
                        WHEN COALESCE(tool_call.value->>'phase', '') = 'approval_request' THEN 'write'
                        WHEN COALESCE(tool_call.value->>'phase', '') IN ('search', 'seed_search') THEN 'search'
                        WHEN COALESCE(tool_call.value->>'phase', '') IN ('live_read', 'read') THEN 'read'
                        WHEN COALESCE(tool_call.value->>'tool_name', '') LIKE '%search%' THEN 'search'
                        WHEN COALESCE(tool_call.value->>'tool_name', '') LIKE '%read%' THEN 'read'
                        WHEN COALESCE(tool_call.value->>'tool_name', '') LIKE '%update%' THEN 'write'
                        ELSE NULL
                    END AS tool_kind
            ) AS inferred
            GROUP BY chat_messages.id
        )
        UPDATE chat_messages
        SET tool_calls_json = transformed.tool_calls_json
        FROM transformed
        WHERE chat_messages.id = transformed.id
          AND chat_messages.tool_calls_json IS DISTINCT FROM transformed.tool_calls_json
        """
    )


def downgrade() -> None:
    op.execute(
        """
        WITH transformed AS (
            SELECT
                chat_messages.id,
                COALESCE(
                    jsonb_agg((tool_call.value - 'tool_kind') ORDER BY tool_call.ordinality),
                    '[]'::jsonb
                ) AS tool_calls_json
            FROM chat_messages
            CROSS JOIN LATERAL jsonb_array_elements(chat_messages.tool_calls_json)
                WITH ORDINALITY AS tool_call(value, ordinality)
            GROUP BY chat_messages.id
        )
        UPDATE chat_messages
        SET tool_calls_json = transformed.tool_calls_json
        FROM transformed
        WHERE chat_messages.id = transformed.id
          AND chat_messages.tool_calls_json IS DISTINCT FROM transformed.tool_calls_json
        """
    )
