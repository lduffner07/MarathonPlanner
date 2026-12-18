import type { components } from "./schema";
type S = components["schemas"];
export type Run = S["ActivityResponse"];
export type Input = S["ActivityInput"];
export type LogWeek = S["ActivityWeek"];
export type Plan = S["PlanResponse"] & {
  log?: LogWeek[];
  pending?: Proposal[];
};
export type Summary = S["Summary"];
export type RequestPlan = S["PlanRequest"];
export type Day = RequestPlan["race_day"];
export type Check = S["CheckInSubmission"];
export type Proposal = S["ProposalResponse"];
export type Revision = S["RevisionSummary"];
export type Week = S["WeekResponse"];
export const days: Day[] = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];
const base =
  (import.meta.env.VITE_API_BASE_URL || "/api/v1").replace(/\/$/, "") +
  "/plans";
async function call<T>(path = "", method = "GET", body?: unknown): Promise<T> {
  const result = await fetch(base + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: JSON.stringify(body),
  }).catch(() => {
    throw Error(
      "Unable to connect. Check that FastAPI is running and try again.",
    );
  });
  if (!result.ok) {
    const error = await result.json().catch(() => null);
    throw Error(
      [
        error?.message ||
          "Cannot reach ExtraMile. Check the server and try again.",
        ...(error?.fields || []),
      ].join(" "),
    );
  }
  return result.status === 204 ? (undefined as T) : result.json();
}
export const api = {
  list: () => call<Summary[]>(),
  async load(id: string): Promise<Plan> {
    const [plan, log, pending] = await Promise.all([
      call<Plan>("/" + id),
      call<LogWeek[]>("/" + id + "/activity-weeks"),
      call<Proposal[]>("/" + id + "/adjustments/pending"),
    ]);
    return { ...plan, log, pending };
  },
  saveRun: (id: string, body: Input, key?: string) =>
    call<Run>(
      "/" + id + "/activities" + (key ? "/" + key : ""),
      key ? "PUT" : "POST",
      body,
    ),
  removeRun: (a: Run) =>
    call<void>("/" + a.plan_id + "/activities/" + a.id, "DELETE"),
  skip: (id: string, day: string, remove: boolean) =>
    call<void>("/" + id + "/skips/" + day, remove ? "DELETE" : "PUT"),
  create: (data: RequestPlan) => call<Plan>("", "POST", data),
  remove: (id: string) => call<void>("/" + id, "DELETE"),
  check: (id: string, data: Check) =>
    call<S["CheckInResponse"]>("/" + id + "/checkins", "POST", data),
  propose: (id: string) => call<Proposal>("/" + id + "/adjustments", "POST"),
  decide: (p: Proposal, choice: "accept" | "reject") =>
    call<Plan>(
      "/" +
        p.original.plan_id +
        "/adjustments/" +
        p.adjustment_id +
        "/" +
        choice,
      "POST",
    ),
  revisions: (id: string) => call<Revision[]>("/" + id + "/revisions"),
};
export const today = () => {
  const d = new Date();
  return new Date(d.valueOf() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
};
export const add = (iso: string, n: number) =>
  new Date(Date.parse(iso) + 86400000 * n).toISOString().slice(0, 10);
export const diff = (a: string, b: string) =>
  (Date.parse(a) - Date.parse(b)) / 86400000;
export const weekday = (iso: string) => (new Date(iso).getUTCDay() + 6) % 7;
export const monday = (iso: string) => add(iso, -weekday(iso));
export const date = (iso: string) =>
  new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
export const time = (minutes: number) =>
  Math.floor(minutes / 60) + ":" + String(minutes % 60).padStart(2, "0");
export const pace = (minutes: number) => time(Math.round(minutes * 60));
export const fmt = (n?: number | null) =>
  n == null ? "—" : String(+n.toFixed(2));
export const race = (p: Plan) =>
  add(
    p.start_date,
    (p.duration_weeks - 1) * 7 + days.indexOf(p.profile.race_day),
  );
export function metrics(p: Plan, now = today()) {
  const elapsed = diff(now, p.start_date);
  const current = Math.min(
    p.weeks.length - 1,
    Math.max(0, Math.floor(elapsed / 7)),
  );
  const week = p.weeks[current];
  let total = 0;
  const rows = p.weeks.map((w) => {
    const c = p.checkins.find((r) => r.week === w.week);
    const live = p.log?.[w.week - 1];
    const actual = c?.actual_mileage ?? live?.training_miles ?? null;
    const planned = c?.planned_mileage ?? w.training_miles;
    const runs = [
      c?.actual_long_run,
      live?.longest,
      ...(c?.sessions || []).map((s) => s.miles),
    ].filter((n): n is number => n != null);
    if (actual != null) total += actual;
    return {
      week: w.week,
      phase: w.week_type,
      planned,
      actual,
      long: w.long_run_miles,
      completed: runs.length ? Math.max(...runs) : null,
      count: live?.count ?? (c?.sessions?.length || null),
      speed: live?.average_pace_seconds ?? null,
      status: c ? "Final" : actual == null ? "Unreported" : "Partial",
      cumulative: actual != null ? +total.toFixed(2) : null,
      adherence:
        actual != null && planned ? Math.round((actual / planned) * 100) : null,
    };
  });
  const runs = rows.flatMap((r) => (r.completed == null ? [] : [r.completed]));
  return {
    current,
    week,
    rows,
    total: rows.some((r) => r.actual != null) ? total : null,
    longest: runs.length ? Math.max(...runs) : null,
    elapsed,
    left: diff(race(p), now),
  };
}

export function workoutState(
  d: Week["days"][number],
  log?: LogWeek,
  now = today(),
) {
  const linked = log?.activities.filter((a) => a.scheduled_day === d.day) ?? [];
  const actual = linked.reduce((n, a) => n + a.miles, 0);
  if (log?.skipped.includes(d.day)) return "Skipped";
  if (linked.length)
    return actual + 1e-9 >= d.total_miles ? "Completed" : "Partial";
  if (d.kind === "Rest") return "Rest day";
  return d.day < now ? "Unlogged" : d.day === now ? "Today" : "Upcoming";
}
