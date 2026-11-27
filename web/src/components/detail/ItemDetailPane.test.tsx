import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Document } from "@/data/types";
import { ItemDetailPane, type DetailMode } from "./ItemDetailPane";

const mocks = vi.hoisted(() => ({
  useDocument: vi.fn(),
  archiveMutate: vi.fn(),
  reprocessMutate: vi.fn(),
  snoozeMutate: vi.fn(),
  cancelSnoozeMutate: vi.fn(),
  deleteMutate: vi.fn(),
  setSelected: vi.fn(),
  readerPreferences: {
    fontSize: "standard",
    textWidth: "standard",
    spacing: "comfortable",
  },
}));

vi.mock("@/data/hooks", () => ({
  useCapabilities: () => ({ data: { associations: false } }),
  useArchiveInboxItem: () => ({ mutate: mocks.archiveMutate }),
  useCancelInboxSnooze: () => ({ mutate: mocks.cancelSnoozeMutate, isPending: false }),
  useDeleteDocument: () => ({ mutate: mocks.deleteMutate, isPending: false }),
  useDocument: mocks.useDocument,
  useDocumentEntities: () => ({ data: [] }),
  useDocumentLinks: () => ({ data: [] }),
  useInbox: () => ({ data: { items: [] } }),
  useReprocessDocument: () => ({ mutate: mocks.reprocessMutate, isPending: false }),
  useSnoozeInboxItem: () => ({ mutate: mocks.snoozeMutate, isPending: false }),
}));

vi.mock("@/hooks/useSelection", () => ({
  useSetSelectedId: () => mocks.setSelected,
}));

vi.mock("@/hooks/useReaderPreferences", () => ({
  useReaderPreferences: () => ({ preferences: mocks.readerPreferences }),
}));

const baseDoc: Document = {
  id: "doc-1",
  title: "Detail pane test document",
  status: "ready",
  content_type: "text/markdown",
  normalized_content: null,
  summary: null,
  source_name: "note",
  source_meta: {},
  url: null,
  stream_id: null,
  stream_kind: null,
  external_id: null,
  error_message: null,
  created_at: "2026-06-12T00:00:00Z",
  updated_at: "2026-06-12T00:00:00Z",
};

function renderPane(mode: DetailMode): string {
  return renderToStaticMarkup(<ItemDetailPane documentId={baseDoc.id} mode={mode} />);
}

describe("ItemDetailPane actions", () => {
  beforeEach(() => {
    mocks.readerPreferences = {
      fontSize: "standard",
      textWidth: "standard",
      spacing: "comfortable",
    };
    mocks.useDocument.mockReturnValue({
      data: baseDoc,
      isLoading: false,
      isError: false,
      error: null,
    });
  });

  it.each<DetailMode>(["inbox", "library", "ask"])(
    "does not show retry for a ready document in %s mode",
    (mode) => {
      const html = renderPane(mode);

      expect(html).not.toContain("REPROCESS");
      expect(html).not.toContain("Retry");
    },
  );

  it("shows retry only for a failed document", () => {
    mocks.useDocument.mockReturnValue({
      data: { ...baseDoc, status: "failed", error_message: "Conversion failed" },
      isLoading: false,
      isError: false,
      error: null,
    });

    const html = renderPane("library");

    expect(html).toContain("Retry");
  });

  it("does not render a delete action in library mode", () => {
    const html = renderPane("library");

    expect(html).not.toContain("DELETE");
  });

  it("renders automated intelligence when only a one-line summary exists", () => {
    mocks.useDocument.mockReturnValue({
      data: {
        ...baseDoc,
        summary: {
          abstract: null,
          summary: "Deterministic summary for the detail pane.",
        },
      },
      isLoading: false,
      isError: false,
      error: null,
    });

    const html = renderPane("library");

    expect(html).toContain("Automated Intelligence");
    expect(html).toContain("Deterministic summary for the detail pane.");
  });

  it("shows an encoded email title once and retains the intelligence details", () => {
    mocks.useDocument.mockReturnValue({
      data: {
        ...baseDoc,
        title: "We&#x27;re updating our website Terms of Service",
        source_name: "email",
        summary: {
          abstract: "# We're updating our website Terms of Service\n\nImportant terms changes.\n\n## Key changes\n\nAccount access rules.",
          summary: null,
        },
      },
      isLoading: false, isError: false, error: null,
    });

    const html = renderPane("library");

    expect(html).not.toContain("&amp;#x27;");
    expect(html.match(/updating our website Terms of Service/g)).toHaveLength(1);
    expect(html).toContain("Important terms changes.");
    expect(html).toContain("Key changes");
    expect(html).not.toContain("text-4xl");
    expect(html).toContain("[&amp;_h1]:text-xl");
  });

  it("omits an intelligence card containing only the repeated title", () => {
    mocks.useDocument.mockReturnValue({
      data: { ...baseDoc, summary: { abstract: `## ${baseDoc.title}`, summary: null } },
      isLoading: false, isError: false, error: null,
    });
    expect(renderPane("library")).not.toContain("Automated Intelligence");
  });

  it("exposes find only when normalized reader content is available", () => {
    mocks.useDocument.mockReturnValue({
      data: { ...baseDoc, normalized_content: "# Detail pane test document\n\nFindable reader text." },
      isLoading: false,
      isError: false,
      error: null,
    });

    expect(renderPane("library")).toContain("Find");
    mocks.useDocument.mockReturnValue({ data: baseDoc, isLoading: false, isError: false, error: null });
    expect(renderPane("library")).not.toContain("Find");
  });

  it("applies reader preferences only to normalized Full Article content", () => {
    mocks.readerPreferences = {
      fontSize: "large",
      textWidth: "narrow",
      spacing: "relaxed",
    };
    mocks.useDocument.mockReturnValue({
      data: {
        ...baseDoc,
        normalized_content: "## Reader heading\n\nLong-form reader text.",
        summary: { abstract: "Summary text.", summary: null },
      },
      isLoading: false,
      isError: false,
      error: null,
    });

    const html = renderPane("library");
    const readerStart = html.indexOf("data-reader-content");

    expect(html).toContain('data-reader-font-size="large"');
    expect(html).toContain('data-reader-text-width="narrow"');
    expect(html).toContain('data-reader-spacing="relaxed"');
    expect(readerStart).toBeGreaterThan(html.indexOf("Summary text."));
    expect(readerStart).toBeGreaterThan(html.indexOf("Full Article"));
    expect(html.indexOf("Long-form reader text.")).toBeGreaterThan(readerStart);
  });

  it("shows an optional Back to list action in narrow takeover mode", () => {
    const onClose = vi.fn();
    const html = renderToStaticMarkup(
      <ItemDetailPane documentId={baseDoc.id} mode="library" onClose={onClose} />,
    );

    expect(html).toContain("Back to list");
    expect(renderPane("library")).not.toContain("Back to list");
  });

  it("keeps Open source as a normal external browser link", () => {
    mocks.useDocument.mockReturnValue({
      data: { ...baseDoc, url: "https://example.com/source" },
      isLoading: false,
      isError: false,
      error: null,
    });

    const html = renderPane("library");

    expect(html).toContain('href="https://example.com/source"');
    expect(html).toContain('target="_blank"');
    expect(html).toContain("Open source");
  });
});
