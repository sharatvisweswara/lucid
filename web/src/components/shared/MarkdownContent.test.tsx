// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MarkdownContent } from "@/components/shared/MarkdownContent";

const opener = vi.hoisted(() => ({ openUrl: vi.fn() }));
vi.mock("@tauri-apps/plugin-opener", () => opener);

function renderMarkdown(content: string) {
  const container = document.createElement("div");
  container.innerHTML = renderToStaticMarkup(<MarkdownContent content={content} />);
  return container;
}

let root: Root | undefined;
beforeEach(() => {
  (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean })
    .IS_REACT_ACT_ENVIRONMENT = true;
  opener.openUrl.mockResolvedValue(undefined);
});
afterEach(async () => {
  if (root) await act(async () => root?.unmount());
  root = undefined;
  document.body.innerHTML = "";
  delete (globalThis as typeof globalThis & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__;
  vi.resetAllMocks();
});

async function mount(content: string) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root!.render(<MarkdownContent content={content} />));
  return container;
}

function desktop() {
  (globalThis as typeof globalThis & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = {};
}

describe("MarkdownContent", () => {
  it("renders meaningful Markdown labels and bullet lists as HTML", () => {
    const view = renderMarkdown("See [Delivery report](https://example.test/report)\n\n- First\n- Second");
    const link = view.querySelector("a")!;
    expect(link.textContent).toBe("Delivery report");
    expect(link.getAttribute("href")).toBe("https://example.test/report");
    expect(link.target).toBe("_blank");
    expect(link.rel).toBe("noopener noreferrer");
    expect(Array.from(view.querySelectorAll("li"), (li) => li.textContent)).toEqual(["First", "Second"]);
  });

  it("repairs the complete escaped bare URL in an already stored synthetic email", () => {
    const destination = `https://tracking.example.test/u001?upn=${"abc123".repeat(20)}_token&case=001&signature=${"xyz".repeat(100)}`;
    const stored = `# Delivery report\n\nYour delivery is complete.\n\nReport: ${destination.replace("_token", "\\_token")}`;
    const view = renderMarkdown(stored);
    expect(view.querySelectorAll("a")).toHaveLength(1);
    const link = view.querySelector("a")!;
    expect(link.getAttribute("href")).toBe(destination);
    expect(link.textContent).toBe(destination);
    expect(view.textContent).toContain("Your delivery is complete.");
  });

  it("unescapes Markdown punctuation without decoding percent-encoded destination bytes", () => {
    const view = renderMarkdown("Report: https://example.test/a%5C_b?q=c\\_d&next=a%2Fb\\&x=1");
    const link = view.querySelector("a")!;
    expect(link.getAttribute("href")).toBe("https://example.test/a%5C_b?q=c_d&next=a%2Fb&x=1");
    expect(link.textContent).toBe("https://example.test/a%5C_b?q=c_d&next=a%2Fb&x=1");
  });

  it("keeps standard links, explicit labels, angle autolinks, and punctuation semantics", () => {
    const view = renderMarkdown([
      "See https://example.test/plain?q=1&n=2.",
      "[**Read report**](https://example.test/a\\_b \"Report title\")",
      "<https://example.test/literal\\_backslash>",
      "[Encoded](https://example.test/literal%5C_b)",
    ].join("\n\n"));
    const links = view.querySelectorAll("a");
    expect(links[0].getAttribute("href")).toBe("https://example.test/plain?q=1&n=2");
    expect(links[0].nextSibling?.textContent).toBe(".");
    expect(links[1].innerHTML).toBe("<strong>Read report</strong>");
    expect(links[1].getAttribute("href")).toBe("https://example.test/a_b");
    expect(links[1].title).toBe("Report title");
    expect(links[2].getAttribute("href")).toBe("https://example.test/literal%5C_backslash");
    expect(links[3].getAttribute("href")).toBe("https://example.test/literal%5C_b");
  });

  it("stamps heading ids and preserves internal anchors, citations, and relative links", () => {
    const view = renderMarkdown("# Hybrid retrieval patterns\n\n## Key takeaways\n\n[Jump](#key-takeaways) [1](#citation-1) [Related](/documents/abc)");
    expect(view.querySelector("h1")?.id).toBe("hybrid-retrieval-patterns");
    expect(view.querySelector("h2")?.id).toBe("key-takeaways");
    expect(Array.from(view.querySelectorAll("a"), (a) => a.getAttribute("href")))
      .toEqual(["#key-takeaways", "#citation-1", "/documents/abc"]);
    expect(view.querySelector("a[target]")).toBeNull();
  });

  it("keeps inline and fenced code literal, and ordinary nonlinks intact", () => {
    const url = "https://example.test/a\\_b";
    const view = renderMarkdown(`Use \`rowid\` and \`${url}\`.\n\n\`\`\`text\n${url}\n\`\`\`\n\nPlain words and snake_case stay text.`);
    expect(view.querySelectorAll("a")).toHaveLength(0);
    expect(Array.from(view.querySelectorAll("code"), (c) => c.textContent)).toEqual(["rowid", url, `${url}\n`]);
    expect(view.querySelectorAll("pre")).toHaveLength(1);
    expect(view.querySelector("p")?.innerHTML).toContain("Use <code>rowid</code> and <code>");
    expect(view.textContent).toContain("Plain words and snake_case stay text.");
  });

  it.each([
    "javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,unsafe",
    "vbscript:unsafe", "file:///tmp/private", "ftp://example.test/report",
  ])("renders an unsafe or unsupported destination as inert text: %s", (url) => {
    const view = renderMarkdown(`[Read report](<${url}>)`);
    expect(view.querySelector("a")).toBeNull();
    expect(view.textContent).toBe("Read report");
  });

  it("does not execute raw HTML or event handlers from source content", () => {
    const view = renderMarkdown('<a href="javascript:alert(1)" onclick="alert(1)">Report</a>\n\n<script>alert(1)</script>\n\n<img src=x onerror="alert(1)">');
    expect(view.querySelector("a, script, img, [onclick], [onerror]")).toBeNull();
  });

  it("allows mail links and makes protocol-relative web links desktop-compatible", () => {
    const view = renderMarkdown("[Contact](mailto:help@example.test) [Report](//example.test/report)");
    expect(Array.from(view.querySelectorAll("a"), (a) => a.getAttribute("href")))
      .toEqual(["mailto:help@example.test", "https://example.test/report"]);
  });

  it("retains caller-supplied link renderers for snippets and citations", () => {
    const html = renderToStaticMarkup(<MarkdownContent
      content="[1](#citation-1)"
      components={{ a: ({ children }) => <button type="button">{children}</button> }}
    />);
    expect(html).toContain('<button type="button">1</button>');
    expect(html).not.toContain("<a");
  });

  it("retains native browser navigation including modified clicks", async () => {
    const view = await mount("[Report](https://example.test/report)");
    const link = view.querySelector("a")!;
    for (const event of [
      new MouseEvent("click", { bubbles: true, cancelable: true }),
      new MouseEvent("click", { bubbles: true, cancelable: true, ctrlKey: true }),
      new MouseEvent("auxclick", { bubbles: true, cancelable: true, button: 1 }),
    ]) {
      // Observe the component's result, then prevent JSDOM's real navigation.
      let componentPrevented = true;
      view.addEventListener(event.type, (e) => {
        componentPrevented = e.defaultPrevented;
        e.preventDefault();
      }, { once: true });
      await act(async () => link.dispatchEvent(event));
      expect(componentPrevented).toBe(false);
    }
    expect(opener.openUrl).not.toHaveBeenCalled();
  });

  it("opens the repaired full destination through Tauri, including middle clicks", async () => {
    desktop();
    const view = await mount("Report: https://example.test/a\\_b?case=001&token=synthetic");
    for (const event of [
      new MouseEvent("click", { bubbles: true, cancelable: true }),
      new MouseEvent("click", { bubbles: true, cancelable: true, metaKey: true }),
      new MouseEvent("auxclick", { bubbles: true, cancelable: true, button: 1 }),
    ]) {
      await act(async () => view.querySelector("a")!.dispatchEvent(event));
      expect(event.defaultPrevented).toBe(true);
    }
    expect(opener.openUrl).toHaveBeenCalledTimes(3);
    expect(opener.openUrl).toHaveBeenLastCalledWith("https://example.test/a_b?case=001&token=synthetic");
  });

  it("leaves fragment navigation in the reader even on desktop", async () => {
    desktop();
    const view = await mount("[Jump](#key-takeaways)");
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    await act(async () => view.querySelector("a")!.dispatchEvent(event));
    expect(event.defaultPrevented).toBe(false);
    expect(opener.openUrl).not.toHaveBeenCalled();
  });

  it("reports an opener failure without an unhandled rejection or private URL in the error", async () => {
    desktop();
    opener.openUrl.mockRejectedValueOnce(new Error("provider detail must stay private"));
    const view = await mount("[Report](https://example.test/report)");
    await act(async () => view.querySelector("a")!.click());
    expect(view.querySelector('[role="status"]')?.textContent).toBe(" Could not open link. Try again.");
    expect(view.textContent).not.toContain("provider detail");
    await act(async () => view.querySelector("a")!.click());
    expect(view.querySelector('[role="status"]')).toBeNull();
  });
});
