// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { createMemoryHistory, createRootRoute, createRoute, createRouter, Link, Outlet, RouterProvider } from "@tanstack/react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GoBackButton } from "./GoBackButton";
import { matchesGoBack } from "@/lib/keyboardShortcuts";
import { useSetSelectedId } from "@/hooks/useSelection";

function Selection() {
  const select = useSetSelectedId();
  return <><button onClick={() => select("a")}>Record A</button><button onClick={() => select("b")}>Related B</button></>;
}
async function setup(entry = "/library?q=synthetic&category=research") {
  const rootRoute = createRootRoute({ component: () => <><GoBackButton /><Link to="/">Inbox</Link><Selection /><Outlet /></> });
  const routeTree = rootRoute.addChildren([
    createRoute({ getParentRoute: () => rootRoute, path: "/", component: () => <p>Inbox page</p> }),
    createRoute({ getParentRoute: () => rootRoute, path: "/library", component: () => <p>Library page</p> }),
  ]);
  const history = createMemoryHistory({ initialEntries: [entry] });
  const router = createRouter({ routeTree, history });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  await act(async () => { await router.load(); root.render(<RouterProvider router={router} />); });
  const button = container.querySelector<HTMLButtonElement>('[aria-label="Go back"]')!;
  const click = async (label: string) => { await act(async () => { [...container.querySelectorAll<HTMLButtonElement>("button")].find(b => b.textContent === label)!.click(); }); };
  return { router, history, container, button, click, close: async () => { await act(async () => root.unmount()); } };
}
const key = (init: KeyboardEventInit, target: EventTarget = window) => {
  const event = new KeyboardEvent("keydown", { bubbles: true, cancelable: true, ...init });
  target.dispatchEvent(event);
  return event;
};
beforeEach(() => {
  (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
afterEach(() => { document.body.innerHTML = ""; vi.restoreAllMocks(); });

describe("Go back navigation", () => {
  it("keeps deep links at the boundary and exposes a focusable disabled control with its shortcut", async () => {
    const v = await setup("/library?selected=a&q=synthetic");
    expect(v.button.getAttribute("aria-disabled")).toBe("true");
    expect(v.button.getAttribute("aria-keyshortcuts")).toBe("Alt+ArrowLeft");
    expect(v.button.title).toBe("Go back (Alt+Left)");
    await act(async () => v.button.focus());
    expect(document.activeElement).toBe(v.button);
    await act(async () => v.button.click());
    expect(v.history.location.href).toBe("/library?selected=a&q=synthetic");
    expect(key({ key: "ArrowLeft", altKey: true }).defaultPrevented).toBe(true);
    await v.close();
  });
  it("traverses record/context selections repeatedly with query/filter state and normal links/back/forward", async () => {
    const v = await setup();
    await v.click("Record A");
    await v.click("Related B");
    expect(v.router.state.location.search).toEqual({ q: "synthetic", category: "research", selected: "b" });
    await act(async () => v.button.click());
    expect(v.router.state.location.search.selected).toBe("a");
    await act(async () => v.button.click());
    expect(v.router.state.location.search).toEqual({ q: "synthetic", category: "research" });
    expect(v.button.getAttribute("aria-disabled")).toBe("true");
    await act(async () => v.history.forward());
    expect(v.router.state.location.search.selected).toBe("a");
    await act(async () => v.container.querySelector<HTMLAnchorElement>("a")!.click());
    expect(v.router.state.location.pathname).toBe("/");
    await act(async () => v.history.back());
    expect(v.router.state.location.pathname).toBe("/library");
    expect(v.router.state.location.search.selected).toBe("a");
    await v.close();
  });
  it.each([false, true])("handles one platform chord (mac=%s), leaving editing and overlays alone", async (mac) => {
    vi.spyOn(navigator, "platform", "get").mockReturnValue(mac ? "MacIntel" : "Linux x86_64");
    const v = await setup();
    await v.click("Record A");
    await v.click("Related B");
    const list = document.createElement("div");
    list.setAttribute("role", "listbox");
    document.body.append(list);
    const back = vi.spyOn(v.history, "back");
    const chord = mac ? { key: "[", metaKey: true } : { key: "ArrowLeft", altKey: true };
    for (const tag of ["input", "textarea", "select", "div"]) {
      const editable = document.createElement(tag);
      if (tag === "div") editable.setAttribute("contenteditable", "true");
      document.body.append(editable);
      expect(key(chord, editable).defaultPrevented).toBe(false);
      editable.remove();
    }
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.append(dialog);
    expect(key(chord).defaultPrevented).toBe(false);
    dialog.setAttribute("inert", "");
    dialog.setAttribute("data-state", "closed");
    key({ ...chord, repeat: true });
    key({ key: "Backspace" });
    key({ ...chord, shiftKey: true });
    const prevented = new KeyboardEvent("keydown", { ...chord, cancelable: true });
    prevented.preventDefault();
    window.dispatchEvent(prevented);
    expect(back).not.toHaveBeenCalled();
    await act(async () => { expect(key(chord).defaultPrevented).toBe(true); });
    expect(back).toHaveBeenCalledTimes(1);
    expect(v.router.state.location.search.selected).toBe("a");
    expect(v.button.getAttribute("aria-keyshortcuts")).toBe(mac ? "Meta+[" : "Alt+ArrowLeft");
    await v.close();
  });
  it("matches exact platform modifiers only", () => {
    expect(matchesGoBack(new KeyboardEvent("keydown", { key: "[", metaKey: true }), false)).toBe(false);
    expect(matchesGoBack(new KeyboardEvent("keydown", { key: "ArrowLeft", altKey: true }), true)).toBe(false);
    expect(matchesGoBack(new KeyboardEvent("keydown", { key: "ArrowLeft", altKey: true, ctrlKey: true }), false)).toBe(false);
  });
});
