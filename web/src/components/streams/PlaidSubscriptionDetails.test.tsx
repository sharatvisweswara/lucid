// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Stream } from "@/data/types";
import { PlaidRetryTime, PlaidSubscriptionDetails } from "./PlaidSubscriptionDetails";

function render(stream: Pick<Stream, "title" | "selected_accounts">) {
  const root = document.createElement("div");
  root.innerHTML = renderToStaticMarkup(<PlaidSubscriptionDetails stream={stream} />);
  return root;
}

describe("Plaid subscription details", () => {
  it("renders the connection heading and one row per selected account in API order", () => {
    const root = render({
      title: "Personal banking", selected_accounts: [
        { name: "Checking", last_four: "0012" },
        { name: "Checking", last_four: "9900" },
        { name: "Selected account", last_four: null },
      ],
    });
    expect(root.querySelector("h3")?.textContent).toBe("Personal banking");
    const list = root.querySelector("ul[aria-label='Selected accounts']");
    const accounts = [...list!.children];
    expect(accounts).toHaveLength(3);
    expect(accounts[0].textContent).toContain("ending in 0012");
    expect(accounts[1].textContent).toContain("ending in 9900");
    expect(accounts[2].textContent).toBe("Selected account");
  });

  it("distinguishes an empty selection from an older response that lacks account details", () => {
    const empty = render({ title: "Plaid connection", selected_accounts: [] });
    expect(empty.textContent).toContain("No accounts selected.");
    const old = render({ title: null });
    expect(old.querySelector("h3")?.textContent).toBe("Plaid connection");
    expect(old.textContent).toContain("Selected account details unavailable.");
    expect(old.querySelector("li")).toBeNull();
  });
});

describe("Plaid automatic retry eligibility", () => {
  it("shows a localized time with its UTC timestamp for an enabled bank", () => {
    const ts = "2026-11-29T12:00:00Z";
    const root = document.createElement("div");
    root.innerHTML = renderToStaticMarkup(<PlaidRetryTime stream={{ enabled: true, retry_at: ts, last_error: "Temporary service outage" }} />);
    expect(root.textContent).toContain("Eligible for automatic retry after");
    expect(root.querySelector("time")?.dateTime).toBe(new Date(ts).toISOString());
  });
  it("describes healthy catch-up as an automatic sync", () => {
    expect(renderToStaticMarkup(<PlaidRetryTime stream={{ enabled: true, retry_at: "2026-11-29T12:00:00Z" }} />)).toContain("Eligible for next automatic sync after");
  });
  it("omits undated and disabled retries", () => {
    for (const stream of [{ enabled: false, retry_at: "2026-11-29T12:00:00Z" }, { enabled: true }, { enabled: true, retry_at: "invalid" }]) {
      expect(renderToStaticMarkup(<PlaidRetryTime stream={stream} />)).toBe("");
    }
  });
});
