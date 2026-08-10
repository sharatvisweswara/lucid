import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TriageExplanation } from "@/components/shared/TriageExplanation";

describe("TriageExplanation", () => {
  it("exposes the real score and matched rule through a focusable explanation control", () => {
    const html = renderToStaticMarkup(
      <TriageExplanation
        labels={["needs-reply"]}
        classifierScore={0.83}
        decidedByRule="classifier:needs_reply"
      />,
    );

    expect(html).toContain('aria-label="Why this item has triage labels: Needs reply"');
    expect(html).toContain("Triage explanation");
    expect(html).toContain("Needs reply");
    expect(html).toContain("83%");
    expect(html).toContain("classifier:needs_reply");
  });

  it("does not render an explanation trigger without real rationale data", () => {
    const html = renderToStaticMarkup(<TriageExplanation labels={["informational"]} />);

    expect(html).toBe("");
  });
});
