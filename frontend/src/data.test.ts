import { describe, it, expect } from "vitest";
import { pace, add, monday, time, metrics, type Plan } from "./data";
describe("calendar and pace", () => {
  it("uses Monday across year and daylight saving boundaries", () => {
    expect(monday("2027-01-01")).toBe("2026-12-28");
    expect(add("2027-03-08", 7)).toBe("2027-03-15");
  });
  it("rolls seconds into the next minute", () => {
    expect(pace(7.9999)).toBe("8:00");
    expect(pace(210 / 26.2)).toBe("8:01");
    expect(time(185)).toBe("3:05");
  });
});
const plan = {
  start_date: "2027-01-04",
  profile: { race_day: "Sunday" },
  duration_weeks: 4,
  weeks: [1, 2, 3, 4].map((week) => ({ week, training_miles: 30 })),
  checkins: [],
} as unknown as Plan;
it("keeps an empty training log distinct from zero", () => {
  const m = metrics(plan, "2027-01-02");
  expect(m.current).toBe(0);
  expect(m.total).toBeNull();
  expect(m.longest).toBeNull();
  expect(m.left).toBe(29);
});
it("uses original scheduled miles and preserves gaps", () => {
  const p = {
    ...plan,
    checkins: [
      {
        week: 1,
        planned_mileage: 20,
        actual_mileage: 15,
        actual_long_run: 6,
        sessions: [{ miles: 7 }],
      },
      { week: 3, planned_mileage: 30, actual_mileage: 0, actual_long_run: 0 },
    ],
  } as Plan;
  const m = metrics(p, "2027-01-20");
  expect(m.current).toBe(2);
  expect(m.longest).toBe(7);
  expect(m.total).toBe(15);
  expect(m.rows.map((r) => r.adherence)).toEqual([75, null, 0, null]);
  expect(m.rows.map((r) => r.cumulative)).toEqual([15, null, 15, null]);
});
it("uses partial log totals until the report takes precedence", () => {
  const partial = {
    ...plan,
    log: [
      { training_miles: 8, count: 2, longest: 4, average_pace_seconds: 480 },
    ],
  } as Plan;
  const open = metrics(partial);
  expect(open.total).toBe(8);
  expect(open.rows[0]).toMatchObject({
    status: "Partial",
    count: 2,
    speed: 480,
    completed: 4,
  });
  const final = metrics({
    ...partial,
    checkins: [
      { week: 1, planned_mileage: 30, actual_mileage: 14, actual_long_run: 6 },
    ],
  } as Plan);
  expect(final.total).toBe(14);
  expect(final.rows[0].status).toBe("Final");
  expect(final.longest).toBe(6);
});
