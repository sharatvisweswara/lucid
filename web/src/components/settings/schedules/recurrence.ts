export type Frequency = "daily" | "weekdays" | "weekly" | "custom";
export interface Recurrence {
  frequency: Frequency;
  time: string;
  weekday: string;
  custom: string;
}
export const weekdays = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

export function readCron(cron: string): Recurrence {
  const result: Recurrence = { frequency: "custom", time: "07:00", weekday: "1", custom: cron };
  const fields = cron.trim().split(/\s+/);
  if (fields.length !== 5) return result;
  const [minute, hour, day, month, weekday] = fields;
  if (
    day !== "*" ||
    month !== "*" ||
    !/^\d{1,2}$/.test(hour) ||
    !/^\d{1,2}$/.test(minute) ||
    Number(hour) > 23 ||
    Number(minute) > 59
  )
    return result;
  const frequency =
    weekday === "*"
      ? "daily"
      : weekday === "1-5"
        ? "weekdays"
        : /^[0-7]$/.test(weekday)
          ? "weekly"
          : "custom";
  return {
    ...result,
    frequency,
    time: `${hour.padStart(2, "0")}:${minute.padStart(2, "0")}`,
    weekday: frequency === "weekly" ? String(Number(weekday) % 7) : "1",
  };
}

export function makeCron(value: Recurrence) {
  if (value.frequency === "custom") return value.custom.trim();
  if (!/^\d\d:\d\d$/.test(value.time)) return "";
  const [hour, minute] = value.time.split(":").map(Number);
  const weekday = value.frequency === "daily" ? "*" : value.frequency === "weekdays" ? "1-5" : value.weekday;
  return `${minute} ${hour} * * ${weekday}`;
}

export function scheduleTime(instant: string | null, timezone: string) {
  if (!instant) return "—";
  return new Intl.DateTimeFormat(undefined, {
    timeZone: timezone,
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "shortOffset",
  }).format(new Date(instant));
}

export function repeatLabel(cron: string) {
  const value = readCron(cron);
  if (value.frequency === "custom") return cron;
  const type =
    value.frequency === "daily"
      ? "Daily"
      : value.frequency === "weekdays"
        ? "Weekdays"
        : `Every ${weekdays[Number(value.weekday)]}`;
  return `${type} at ${value.time}`;
}
