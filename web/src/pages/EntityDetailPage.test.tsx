// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EntityDetailPage } from "./EntityDetailPage";
import { mockDataClient, setActiveDataClient } from "@/data";
import type {
  DataClient,
  EntityCurationResponse,
  EntityDetail,
  EntityResult,
  EntityTypeGroup,
} from "@/data";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

globalThis.ResizeObserver = ResizeObserverStub as typeof ResizeObserver;
if (!globalThis.PointerEvent) globalThis.PointerEvent = MouseEvent as typeof PointerEvent;
HTMLElement.prototype.scrollIntoView = vi.fn();

const routerMocks = vi.hoisted(() => ({
  entityId: "5",
  navigate: vi.fn(),
}));
const mountedRoots: Root[] = [];

vi.mock("@tanstack/react-router", () => ({
  useParams: () => ({ entityId: routerMocks.entityId }),
  useNavigate: () => routerMocks.navigate,
  Link: ({
    children,
    params,
    search,
  }: {
    children: React.ReactNode;
    params?: Record<string, string>;
    search?: Record<string, string>;
  }) => (
    <a
      href={params?.entityId ? `/entities/${params.entityId}` : "/intelligence"}
      data-search={search ? JSON.stringify(search) : undefined}
    >
      {children}
    </a>
  ),
}));

vi.mock("@/components/shell/AppShell", () => ({
  AppShell: ({ title, children }: { title: string; children: React.ReactNode }) => (
    <div>
      <h1>{title}</h1>
      {children}
    </div>
  ),
}));

vi.mock("@/components/shared/DocumentRow", () => ({
  DocumentRow: ({ document }: { document: { id: string; title: string } }) => (
    <div data-document-id={document.id}>{document.title}</div>
  ),
}));

vi.mock("@/hooks/useSelection", () => ({
  useSelectedId: () => null,
  useSetSelectedId: () => vi.fn(),
}));

const sourceEntity: EntityResult = {
  entity_id: 5,
  name: "Obscure Library",
  entity_type: "technology",
  description: "A local knowledge tool",
  document_count: 1,
};

const targetEntity: EntityResult = {
  entity_id: 2,
  name: "Postgres",
  entity_type: "technology",
  description: "Database",
  document_count: 3,
};

function detail(overrides: Partial<EntityDetail> = {}): EntityDetail {
  return {
    entity: sourceEntity,
    documents: [
      {
        document_id: "doc-overlap",
        title: "Shared document",
        mention_count: 1,
        source_meta: {},
        url: "https://example.test/shared",
      },
    ],
    connected_entities: [],
    resolved_from_entity_id: null,
    aliases: [],
    curation_events: [],
    ...overrides,
  };
}

function mergeResponse(): EntityCurationResponse {
  return {
    operation: "merge",
    entity: targetEntity,
    alias: null,
    source_entity_id: sourceEntity.entity_id,
    affected_document_count: 1,
    idempotent: false,
  };
}

function entityGroups(): EntityTypeGroup[] {
  return [
    {
      entity_type: "technology",
      total_count: 4,
      entities: [
        sourceEntity,
        targetEntity,
        { ...targetEntity },
        { ...targetEntity, entity_id: 3, name: "Docling" },
      ],
    },
    {
      entity_type: "organization",
      total_count: 1,
      entities: [{ ...targetEntity, entity_id: 9, name: "Other type", entity_type: "organization" }],
    },
  ];
}

function createClient(options: {
  entityDetail?: EntityDetail;
  groups?: EntityTypeGroup[];
  addEntityAlias?: DataClient["addEntityAlias"];
  removeEntityAlias?: DataClient["removeEntityAlias"];
  mergeEntities?: DataClient["mergeEntities"];
} = {}) {
  return {
    ...mockDataClient,
    getEntity: vi.fn().mockResolvedValue(options.entityDetail ?? detail()),
    library: vi.fn().mockResolvedValue({ items: [], cursor: null }),
    getEntities: vi.fn().mockResolvedValue(options.groups ?? entityGroups()),
    addEntityAlias:
      options.addEntityAlias ?? vi.fn().mockResolvedValue({
        ...mergeResponse(),
        operation: "alias_added",
        entity: sourceEntity,
        alias: {
          alias_id: 11,
          canonical_entity_id: 5,
          name: "Local Library",
          name_key: "local library",
          entity_type: "technology",
          created_at: "2026-08-15T00:00:00Z",
          source_entity_id: null,
        },
        source_entity_id: null,
        affected_document_count: 0,
      }),
    removeEntityAlias: options.removeEntityAlias ?? vi.fn().mockResolvedValue({
      ...mergeResponse(),
      operation: "alias_removed",
      entity: sourceEntity,
      source_entity_id: null,
      affected_document_count: 0,
    }),
    mergeEntities: options.mergeEntities ?? vi.fn().mockResolvedValue(mergeResponse()),
  } as DataClient;
}

async function renderPage(client: DataClient, entityId = "5") {
  routerMocks.entityId = entityId;
  setActiveDataClient(client);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const container = document.createElement("div");
  const root: Root = createRoot(container);
  mountedRoots.push(root);
  document.body.appendChild(container);

  await act(async () => {
    root.render(
      <QueryClientProvider client={queryClient}>
        <EntityDetailPage />
      </QueryClientProvider>,
    );
    await Promise.resolve();
  });
  await settle();
  return { client, container, queryClient, root };
}

async function settle() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
    await Promise.resolve();
  });
}

function setInput(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

function buttonNamed(name: string): HTMLButtonElement {
  const button = Array.from(document.querySelectorAll<HTMLButtonElement>("button")).find(
    (candidate) => candidate.getAttribute("aria-label") === name || candidate.textContent?.trim() === name,
  );
  expect(button, `button named ${name}`).toBeDefined();
  return button!;
}

describe("Entity Detail curation flow", () => {
  beforeEach(() => {
    routerMocks.navigate.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      for (const root of mountedRoots.splice(0)) root.unmount();
    });
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("canonicalizes a retired route and uses the canonical ID for mentions and Ask", async () => {
    const redirectedDetail = detail({
      entity: targetEntity,
      resolved_from_entity_id: 5,
      aliases: [
        {
          alias_id: null,
          canonical_entity_id: 2,
          name: "Obscure Library",
          name_key: "obscure library",
          entity_type: "technology",
          created_at: null,
          source_entity_id: 5,
        },
      ],
    });
    const canonicalDetail = detail({ entity: targetEntity });
    const client = createClient();
    client.getEntity = vi.fn(async (id) => id === 5 ? redirectedDetail : canonicalDetail);

    const view = await renderPage(client, "5");

    expect(routerMocks.navigate).toHaveBeenCalledWith({
      to: "/entities/$entityId",
      params: { entityId: "2" },
      replace: true,
    });
    expect(routerMocks.navigate).toHaveBeenCalledOnce();
    expect(document.querySelector('[role="status"]')?.textContent).toContain(
      "Obscure Library was merged into Postgres",
    );
    expect(client.library).toHaveBeenCalledWith({ entity: "2" }, undefined);

    routerMocks.entityId = "2";
    await act(async () => {
      view.root.render(
        <QueryClientProvider client={view.queryClient}>
          <EntityDetailPage />
        </QueryClientProvider>,
      );
      await Promise.resolve();
    });
    await settle();
    expect(document.querySelector('[role="status"]')?.textContent).toContain(
      "Obscure Library was merged into Postgres",
    );
    expect(client.getEntity).toHaveBeenCalledWith(2);
    expect(routerMocks.navigate).toHaveBeenCalledOnce();

    const ask = Array.from(view.container.querySelectorAll("a")).find((link) =>
      link.textContent?.includes("Ask about this entity"),
    );
    expect(ask?.dataset.search).toContain('"entity":"2"');
  });

  it("replaces each distinct retired route even when both resolve to one canonical entity", async () => {
    const firstRedirect = detail({
      entity: targetEntity,
      resolved_from_entity_id: 5,
      aliases: [{
        alias_id: null,
        canonical_entity_id: 2,
        name: "Obscure Library",
        name_key: "obscure library",
        entity_type: "technology",
        created_at: null,
        source_entity_id: 5,
      }],
    });
    const secondRedirect = detail({
      entity: targetEntity,
      resolved_from_entity_id: 6,
      aliases: [{
        alias_id: null,
        canonical_entity_id: 2,
        name: "Obscure Archive",
        name_key: "obscure archive",
        entity_type: "technology",
        created_at: null,
        source_entity_id: 6,
      }],
    });
    const client = createClient();
    client.getEntity = vi.fn(async (id) => id === 5 ? firstRedirect : id === 6 ? secondRedirect : detail({ entity: targetEntity }));
    const view = await renderPage(client, "5");

    routerMocks.entityId = "6";
    await act(async () => {
      view.root.render(
        <QueryClientProvider client={view.queryClient}>
          <EntityDetailPage />
        </QueryClientProvider>,
      );
      await Promise.resolve();
    });
    await settle();

    expect(routerMocks.navigate).toHaveBeenCalledTimes(2);
    expect(routerMocks.navigate).toHaveBeenLastCalledWith({
      to: "/entities/$entityId",
      params: { entityId: "2" },
      replace: true,
    });
  });

  it("validates aliases and preserves the spelling and API error after Enter submission", async () => {
    const addEntityAlias = vi.fn().mockRejectedValue({
      code: "alias_conflict",
      message: "That spelling belongs to another entity.",
    });
    const view = await renderPage(createClient({ addEntityAlias }));
    const input = view.container.querySelector<HTMLInputElement>('input[name="entity-alias"]')!;
    const form = input.closest("form")!;

    await act(async () => form.dispatchEvent(new SubmitEvent("submit", { bubbles: true, cancelable: true })));
    expect(addEntityAlias).not.toHaveBeenCalled();
    expect(document.querySelector('[role="status"]')?.textContent).toContain("Enter an alias");

    await act(async () => {
      setInput(input, "  OBSCURE   LIBRARY  ");
      form.dispatchEvent(new SubmitEvent("submit", { bubbles: true, cancelable: true }));
    });
    expect(addEntityAlias).not.toHaveBeenCalled();
    expect(document.querySelector('[role="status"]')?.textContent).toContain("canonical name");

    await act(async () => {
      setInput(input, "Obſcure Library");
      form.dispatchEvent(new SubmitEvent("submit", { bubbles: true, cancelable: true }));
    });
    expect(addEntityAlias).not.toHaveBeenCalled();
    expect(document.querySelector('[role="status"]')?.textContent).toContain("canonical name");

    await act(async () => {
      setInput(input, "Local Library");
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      form.dispatchEvent(new SubmitEvent("submit", { bubbles: true, cancelable: true }));
      await Promise.resolve();
    });
    await settle();
    expect(addEntityAlias).toHaveBeenCalledOnce();
    expect(addEntityAlias).toHaveBeenCalledWith(5, "Local Library");
    expect(input.value).toBe("Local Library");
    expect(document.querySelector('[role="status"]')?.textContent).toContain(
      "That spelling belongs to another entity.",
    );
  });

  it("adds an alias, clears the form, and confirms manual alias removal accessibly", async () => {
    const removeEntityAlias = vi.fn().mockResolvedValue({
      ...mergeResponse(),
      operation: "alias_removed",
      entity: sourceEntity,
      source_entity_id: null,
      affected_document_count: 0,
    });
    const view = await renderPage(createClient({
      entityDetail: detail({
        aliases: [{
          alias_id: 7,
          canonical_entity_id: 5,
          name: "Obscure Books",
          name_key: "obscure books",
          entity_type: "technology",
          created_at: "2026-08-01T00:00:00Z",
          source_entity_id: null,
        }],
      }),
      removeEntityAlias,
    }));
    const input = view.container.querySelector<HTMLInputElement>('input[name="entity-alias"]')!;

    await act(async () => {
      setInput(input, "Local Library");
      input.closest("form")!.dispatchEvent(new SubmitEvent("submit", { bubbles: true, cancelable: true }));
      await Promise.resolve();
    });
    await settle();
    expect(input.value).toBe("");
    expect(document.querySelector('[role="status"]')?.textContent).toContain(
      "Local Library was added",
    );

    const remove = buttonNamed("Remove alias Obscure Books");
    await act(async () => remove.click());
    expect(document.querySelector('[role="alertdialog"]')?.textContent).toContain(
      "Remove Obscure Books",
    );
    expect(document.activeElement).toBe(buttonNamed("Cancel alias removal"));

    await act(async () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    await settle();
    expect(document.querySelector('[role="alertdialog"]')).toBeNull();
    expect(document.activeElement).toBe(remove);

    await act(async () => remove.click());
    await act(async () => buttonNamed("Confirm remove alias Obscure Books").click());
    await settle();
    expect(removeEntityAlias).toHaveBeenCalledOnce();
    expect(removeEntityAlias).toHaveBeenCalledWith(5, 7);
  });

  it("keeps alias removal open with its spelling and server error preserved", async () => {
    const removeEntityAlias = vi.fn().mockRejectedValue({
      code: "alias_conflict",
      message: "This alias changed on the server.",
    });
    await renderPage(createClient({
      entityDetail: detail({
        aliases: [{
          alias_id: 7,
          canonical_entity_id: 5,
          name: "Obscure Books",
          name_key: "obscure books",
          entity_type: "technology",
          created_at: "2026-08-01T00:00:00Z",
          source_entity_id: null,
        }],
      }),
      removeEntityAlias,
    }));

    await act(async () => buttonNamed("Remove alias Obscure Books").click());
    await act(async () => buttonNamed("Confirm remove alias Obscure Books").click());
    await settle();

    expect(removeEntityAlias).toHaveBeenCalledOnce();
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull();
    expect(document.querySelector('[role="status"]')?.textContent).toContain(
      "This alias changed on the server.",
    );
    expect(buttonNamed("Confirm remove alias Obscure Books").disabled).toBe(false);
  });

  it("filters and deduplicates same-type merge targets and keeps Enter non-destructive", async () => {
    const mergeEntities = vi.fn().mockResolvedValue(mergeResponse());
    const view = await renderPage(createClient({ mergeEntities }));
    const trigger = buttonNamed("Merge into…");

    await act(async () => trigger.click());
    await settle();
    const search = document.querySelector<HTMLInputElement>('input[name="merge-target-search"]')!;
    expect(document.activeElement).toBe(search);
    await act(async () => setInput(search, "post"));
    await settle();

    expect(view.client.getEntities).toHaveBeenLastCalledWith("post", "technology", 50);
    expect(document.querySelectorAll('input[name="merge-target"]')).toHaveLength(2);
    expect(document.body.textContent).not.toContain("Other type");
    expect(document.querySelectorAll('input[value="2"]')).toHaveLength(1);
    const confirm = buttonNamed("Merge Obscure Library into selected entity");
    expect(confirm.disabled).toBe(true);

    await act(async () => search.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })));
    expect(mergeEntities).not.toHaveBeenCalled();
    const postgres = document.querySelector<HTMLInputElement>('input[name="merge-target"][value="2"]')!;
    await act(async () => postgres.click());
    expect(confirm.disabled).toBe(false);
    expect(document.querySelector('[data-testid="merge-summary"]')?.textContent).toContain(
      "Obscure Library → Postgres",
    );
    expect(document.querySelector('[data-testid="merge-summary"]')?.textContent).toContain(
      "1 document",
    );
    expect(document.querySelector('[data-testid="merge-summary"]')?.textContent).toContain(
      "/entities/5 will redirect to /entities/2",
    );

    await act(async () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    await settle();
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  it("preserves merge search, selection, and server conflict errors", async () => {
    const mergeEntities = vi.fn().mockRejectedValue({
      code: "merge_conflict",
      message: "This entity was already merged elsewhere.",
    });
    await renderPage(createClient({ mergeEntities }));
    await act(async () => buttonNamed("Merge into…").click());
    await settle();
    const search = document.querySelector<HTMLInputElement>('input[name="merge-target-search"]')!;
    await act(async () => setInput(search, "post"));
    await settle();
    const target = document.querySelector<HTMLInputElement>('input[name="merge-target"][value="2"]')!;
    await act(async () => target.click());
    await act(async () => buttonNamed("Merge Obscure Library into selected entity").click());
    await settle();

    expect(mergeEntities).toHaveBeenCalledOnce();
    expect(search.value).toBe("post");
    expect(target.checked).toBe(true);
    expect(document.querySelector('[role="dialog"]')).not.toBeNull();
    expect(document.querySelector('[role="status"]')?.textContent).toContain(
      "This entity was already merged elsewhere.",
    );
  });

  it("calls merge once, invalidates every affected query family, and replace-navigates", async () => {
    let resolveMerge!: (value: EntityCurationResponse) => void;
    const mergeEntities = vi.fn().mockImplementation(
      () => new Promise<EntityCurationResponse>((resolve) => { resolveMerge = resolve; }),
    );
    const client = createClient({ mergeEntities });
    client.getEntity = vi.fn(async (id) => id === 2 ? detail({ entity: targetEntity }) : detail());
    const view = await renderPage(client);
    const invalidate = vi.spyOn(view.queryClient, "invalidateQueries");
    await act(async () => buttonNamed("Merge into…").click());
    await settle();
    await act(async () => document.querySelector<HTMLInputElement>('input[name="merge-target"][value="2"]')!.click());
    const confirm = buttonNamed("Merge Obscure Library into selected entity");

    await act(async () => {
      confirm.click();
      confirm.click();
    });
    expect(mergeEntities).toHaveBeenCalledOnce();
    await act(async () => resolveMerge(mergeResponse()));
    await settle();

    expect(mergeEntities).toHaveBeenCalledWith(5, 2, expect.any(String));
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["entities"] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["entity", 5] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["entity", 2] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["document", "doc-overlap", "entities"] });
    const broadDocumentEntityInvalidation = invalidate.mock.calls
      .map(([filters]) => filters)
      .find((filters) => !!filters && "predicate" in filters && typeof filters.predicate === "function" &&
        filters.predicate({
          queryKey: ["document", "target-only-document", "entities"],
          state: {},
        } as never));
    expect(broadDocumentEntityInvalidation).toBeUndefined();
    const libraryInvalidation = invalidate.mock.calls
      .map(([filters]) => filters)
      .find((filters) => !!filters && "predicate" in filters && typeof filters.predicate === "function" &&
        filters.predicate({
          queryKey: ["library", { entity: "5" }, undefined],
          state: {},
        } as never));
    expect(libraryInvalidation).toBeDefined();
    expect(libraryInvalidation!.predicate!({
      queryKey: ["library", { entity: "unrelated" }, undefined],
      state: {},
    } as never)).toBe(false);
    expect(invalidate).toHaveBeenCalledWith(expect.objectContaining({ predicate: expect.any(Function) }));
    const scopedInvalidation = invalidate.mock.calls
      .map(([filters]) => filters)
      .find(
        (filters) =>
          !!filters &&
          "predicate" in filters &&
          typeof filters.predicate === "function" &&
          filters.predicate({
            queryKey: ["intelligenceSession", "source-scope"],
            state: { data: { scope: { entity: "5" } } },
          } as never),
      );
    expect(scopedInvalidation).toBeDefined();
    const predicate = scopedInvalidation!.predicate!;
    expect(predicate({
      queryKey: ["intelligenceSession", "source-scope"],
      state: { data: { scope: { entity: "5" } } },
    } as never)).toBe(true);
    expect(predicate({
      queryKey: ["intelligenceSession", "target-scope"],
      state: { data: { scope: { entity: "2" } } },
    } as never)).toBe(true);
    expect(predicate({
      queryKey: ["intelligenceSession", "unrelated-scope"],
      state: { data: { scope: { entity: "3" } } },
    } as never)).toBe(false);
    expect(routerMocks.navigate).toHaveBeenCalledWith({
      to: "/entities/$entityId",
      params: { entityId: "2" },
      replace: true,
    });
    expect(routerMocks.navigate).toHaveBeenCalledOnce();

    routerMocks.entityId = "2";
    await act(async () => {
      view.root.render(
        <QueryClientProvider client={view.queryClient}>
          <EntityDetailPage />
        </QueryClientProvider>,
      );
      await Promise.resolve();
    });
    await settle();
    expect(document.querySelector('[role="status"]')?.textContent).toContain(
      "Obscure Library was merged into Postgres.",
    );
  });
});
