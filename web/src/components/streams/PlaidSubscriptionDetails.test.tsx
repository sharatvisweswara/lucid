// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Stream } from "@/data/types";
import { PlaidSubscriptionDetails } from "./PlaidSubscriptionDetails";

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
