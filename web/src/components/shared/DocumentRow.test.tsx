import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Document } from "@/data/types";
import { DocumentRow } from "./DocumentRow";

const document: Document = {
  id: "doc-1",
  title: "A compact library document",
  status: "ready",
  content_type: "text/plain",
  normalized_content: null,
  summary: { abstract: null, summary: "A concise summary" },
  source_name: "note",
  source_meta: {},
  url: null,
  stream_id: null,
  stream_kind: null,
  external_id: null,
  error_message: null,
  created_at: "2026-06-01T12:00:00Z",
  updated_at: "2026-06-01T12:00:00Z",
};

describe("DocumentRow compact density", () => {
  it("decodes saved title entities as safe text for the title and accessible name", () => {
    const html = renderToStaticMarkup(
      <DocumentRow
        document={{ ...document, title: "We&#x27;re updating our website Terms of Service" }}
        selected={false}
        onClick={() => undefined}
      />,
    );
    expect(html).not.toContain("&amp;#x27;");
    expect(html.match(/updating our website Terms of Service/g)).toHaveLength(2);
  });

  it("keeps entity-decoded title markup inert", () => {
    const html = renderToStaticMarkup(
      <DocumentRow
        document={{ ...document, title: "&lt;img src=x onerror=alert(1)&gt;" }}
        selected={false}
        onClick={() => undefined}
      />,
    );
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;");
  });

  it("reduces row spacing without removing row actions or keyboard access", () => {
    const html = renderToStaticMarkup(
      <DocumentRow
        document={document}
        selected={false}
        compact
        onClick={() => undefined}
        action={<button type="button">Reprocess</button>}
      />,
    );

    expect(html).toContain("px-4 py-2.5");
    expect(html).toContain('role="option"');
    expect(html).toContain('tabindex="0"');
    expect(html).toContain("Reprocess");
  });
});
