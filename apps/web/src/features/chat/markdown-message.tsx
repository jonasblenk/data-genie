import {
  Children,
  cloneElement,
  isValidElement,
  type ReactElement,
  type ReactNode,
} from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type { ChatCitationRecord } from "@/lib/api";

export function MarkdownMessage({
  body,
  citations = [],
  messageId,
}: {
  body: string;
  citations?: ChatCitationRecord[];
  messageId?: string;
}) {
  const citationReferences = citations.map((citation, index) => ({
    citationId: citation.chunk_id ?? citation.source_url ?? `citation-${index + 1}`,
    label: `[${index + 1}]`,
  }));

  return (
    <div className="space-y-4 text-sm leading-8 text-foreground/95 sm:text-base">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          p: ({ children }) => (
            <p className="whitespace-pre-wrap">
              {replaceCitationReferenceNodes(children, citationReferences, messageId)}
            </p>
          ),
          ul: ({ children }) => (
            <ul className="ml-6 list-disc space-y-2">
              {replaceCitationReferenceNodes(children, citationReferences, messageId)}
            </ul>
          ),
          ol: ({ children }) => (
            <ol className="ml-6 list-decimal space-y-2">
              {replaceCitationReferenceNodes(children, citationReferences, messageId)}
            </ol>
          ),
          li: ({ children }) => (
            <li>{replaceCitationReferenceNodes(children, citationReferences, messageId)}</li>
          ),
          a: ({ children, href }) => (
            <a href={href} target="_blank" rel="noreferrer" className="app-link wrap-break-word">
              {children}
            </a>
          ),
          code: ({ children }) => (
            <code className="rounded bg-background/70 px-1.5 py-0.5 font-mono text-[0.9em]">
              {children}
            </code>
          ),
          pre: ({ children }) => (
            <pre className="my-4 overflow-x-auto rounded-xl border border-border/60 bg-background/80 p-4 font-mono text-[0.9em] leading-7">
              {children}
            </pre>
          ),
          blockquote: ({ children }) => (
            <blockquote className="border-l-2 border-border/70 pl-4 italic text-muted-foreground">
              {replaceCitationReferenceNodes(children, citationReferences, messageId)}
            </blockquote>
          ),
        }}
      >
        {body}
      </ReactMarkdown>
    </div>
  );
}

function replaceCitationReferenceNodes(
  node: ReactNode,
  references: Array<{ citationId: string; label: string }>,
  messageId?: string,
): ReactNode {
  if (typeof node === "string") {
    return replaceCitationReferenceText(node, references, messageId);
  }

  if (Array.isArray(node)) {
    return Children.map(node, (child) => replaceCitationReferenceNodes(child, references, messageId));
  }

  if (!isValidElement(node)) {
    return node;
  }

  const element = node as ReactElement<{
    children?: ReactNode;
    "data-chat-citation-reference"?: string;
  }>;
  const elementType = typeof element.type === "string" ? element.type : null;
  if (
    element.props["data-chat-citation-reference"] === "true" ||
    elementType === "a" ||
    elementType === "button" ||
    elementType === "code" ||
    elementType === "pre"
  ) {
    return node;
  }

  return cloneElement(
    element,
    undefined,
    replaceCitationReferenceNodes(element.props.children, references, messageId),
  );
}

function replaceCitationReferenceText(
  text: string,
  references: Array<{ citationId: string; label: string }>,
  messageId?: string,
) {
  const matches = Array.from(text.matchAll(/\[(\d+)\]/g));
  if (matches.length === 0) {
    return text;
  }

  const result: ReactNode[] = [];
  let lastIndex = 0;

  matches.forEach((match) => {
    const matchIndex = match.index ?? 0;
    if (matchIndex > lastIndex) {
      result.push(text.slice(lastIndex, matchIndex));
    }

    const reference = references[Number(match[1]) - 1];
    if (!reference) {
      result.push(match[0]);
      lastIndex = matchIndex + match[0].length;
      return;
    }

    const referenceNumber = Number(match[1]);
    result.push(
      <button
        key={`${reference.citationId}-${matchIndex}`}
        type="button"
        data-chat-citation-reference="true"
        className="align-super inline-flex rounded-md px-1.5 py-0.5 text-[0.75em] font-medium text-primary underline decoration-primary/40 underline-offset-2 transition-colors hover:bg-primary/8"
        onClick={() => {
          if (messageId && typeof window !== "undefined") {
            window.dispatchEvent(
              new CustomEvent("chat-citation-reference-activate", {
                detail: {
                  messageId,
                  referenceNumber,
                },
              }),
            );
          }
        }}
      >
        {reference.label}
      </button>,
    );

    lastIndex = matchIndex + match[0].length;
  });

  if (lastIndex < text.length) {
    result.push(text.slice(lastIndex));
  }

  return result;
}

export function splitStreamSegments(answer: string) {
  const segments = answer.match(/\S+\s*|\n/g);
  return segments && segments.length > 0 ? segments : [answer];
}
