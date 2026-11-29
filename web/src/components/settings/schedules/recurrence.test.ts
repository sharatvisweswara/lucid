import { describe, expect, it } from "vitest";
import { makeCron, readCron, repeatLabel, scheduleTime } from "./recurrence";

describe("schedule recurrence controls", () => {
  it.each([
    ["0 7 * * *", "daily"],
    ["5 15 * * 1-5", "weekdays"],
    ["30 1 * * 0", "weekly"],
    ["*/15 8-15 * * 1-5", "custom"],
  ])("round trips %s", (cron, frequency) => {
    expect(readCron(cron).frequency).toBe(frequency);
    expect(makeCron(readCron(cron))).toBe(cron);
  });
  it("keeps invalid inputs in the custom control for the backend to validate", () => {
    expect(readCron("60 2 * * *").frequency).toBe("custom");
    expect(readCron("3 4 * *")).toMatchObject({ frequency: "custom", custom: "3 4 * *" });
  });
  it("formats exact instants in the saved zone across the repeated hour", () => {
    expect(scheduleTime("2026-11-01T08:30:00Z", "America/Los_Angeles")).toContain("GMT-7");
    expect(scheduleTime("2026-11-01T09:30:00Z", "America/Los_Angeles")).toContain("GMT-8");
    expect(repeatLabel("0 7 * * 7")).toBe("Every Sunday at 07:00");
  });
});
