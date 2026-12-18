import {
  createContext,
  useContext,
  useState,
  useEffect,
  useRef,
  type ReactNode,
} from "react";
import { Footprints, X } from "lucide-react";
import {
  api,
  fmt,
  race,
  today,
  time,
  workoutState,
  type Input,
  type Plan,
  type Run,
  type Week,
} from "./data";
type Workout = Week["days"][number];
type Editor = { run?: Run; day?: Workout };
const Context = createContext<{
  p: Plan;
  open: (data: Editor) => void;
  change: (task: Promise<unknown>, msg: string) => Promise<void>;
  busy: boolean;
} | null>(null);
function useLog() {
  const log = useContext(Context);
  if (!log) throw Error("Missing log provider");
  return log;
}
const kinds: Input["kind"][] = [
  "Easy",
  "Tempo",
  "Interval",
  "Long Run",
  "Recovery",
  "Race",
  "Other",
];
const elapsed = (s: number) =>
  time(Math.floor(s / 60)) + ":" + String(s % 60).padStart(2, "0");
const speed = (s: number | null) =>
  s == null ? "—" : time(Math.round(s)) + " /mi";
export function LogProvider({
  plan,
  refresh,
  children,
}: {
  plan: Plan;
  refresh: (p: Plan) => void;
  children: ReactNode;
}) {
  const [editor, open] = useState<Editor>(),
    [busy, setBusy] = useState(false),
    [error, fail] = useState(""),
    [status, notify] = useState("");
  useEffect(() => {
    if (status) {
      const t = setTimeout(() => notify(""), 4000);
      return () => clearTimeout(t);
    }
  }, [status]);
  async function change(task: Promise<unknown>, msg: string) {
    setBusy(true);
    fail("");
    try {
      await task;
      open(undefined);
      const next = await api.load(plan.plan_id).catch(() => {
        throw Error("Change saved. Reload the page to refresh the log.");
      });
      refresh(next);
      notify(msg);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Context.Provider
      value={{
        p: plan,
        open: (v) => {
          fail("");
          notify("");
          open(v);
        },
        change,
        busy,
      }}
    >
      {status && (
        <div className="toast" role="status">
          {status}
        </div>
      )}
      {error && !editor && (
        <div role="alert" className="toast">
          {error}
          <button onClick={() => fail("")}>Dismiss</button>
        </div>
      )}
      {children}
      {editor && (
        <RunForm {...editor} error={error} close={() => open(undefined)} />
      )}
    </Context.Provider>
  );
}
function Planned({ d }: { d: Workout }) {
  return (
    <div className="note">
      <b>
        {d.day} · {d.kind} · {d.total_miles} mi planned
      </b>
      <p>{d.pace}</p>
      {d.details}
    </div>
  );
}
function RunForm({
  day,
  run,
  error,
  close,
}: Editor & { error: string; close: () => void }) {
  const { p, change, busy } = useLog();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  const last = race(p);
  const initial =
    day?.day ||
    run?.day ||
    (today() < p.start_date ? p.start_date : today() > last ? last : today());
  const [actual, set] = useState(initial),
    [miles, distance] = useState(run?.miles.toString() || "");
  const [link, associate] = useState(
    run?.scheduled_day ?? (day?.total_miles ? day.day : ""),
  );
  const [kind, select] = useState<Input["kind"]>(
    run?.kind ??
      (day && day.kind !== "Rest"
        ? day.kind
        : initial === last
          ? "Race"
          : "Easy"),
  );
  const duration = run?.duration_seconds || 0;
  const [parts, clock] = useState(
    duration
      ? [
          Math.floor(duration / 3600),
          Math.floor(duration / 60) % 60,
          duration % 60,
        ].map(String)
      : ["", "", ""],
  );
  const seconds =
    Number(parts[0]) * 3600 + Number(parts[1]) * 60 + Number(parts[2]);
  const options = p.weeks.flatMap((w) => w.days).filter((d) => d.total_miles);
  const planned =
    run?.scheduled && link === run.scheduled_day
      ? run.scheduled
      : options.find((d) => d.day === link);
  return (
    <dialog
      ref={dialog}
      aria-label="Log workout"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          void change(
            api.saveRun(
              p.plan_id,
              {
                day: actual,
                miles: +miles,
                kind,
                scheduled_day: link || null,
                duration_seconds: parts.some(Boolean) ? seconds : null,
                effort: (data.get("effort") || null) as Input["effort"],
                feeling: (data.get("feeling") || null) as Input["feeling"],
                notes: String(data.get("notes")),
              },
              run?.id,
            ),
            run ? "Workout updated" : "Workout logged",
          );
        }}
      >
        <div className="between">
          <h2>{run ? "Edit workout" : "Log Workout"}</h2>
          <button
            type="button"
            onClick={close}
            disabled={busy}
            aria-label="Close"
          >
            <X />
          </button>
        </div>
        <label>
          Scheduled workout
          <select value={link} onChange={(e) => associate(e.target.value)}>
            <option value="">Unscheduled run</option>
            {planned && !options.some((d) => d.day === link) && (
              <option value={link}>{link} · Original workout</option>
            )}
            {options.map((d) => (
              <option key={d.day} value={d.day}>
                {d.day} · {d.kind} · {d.total_miles} mi
              </option>
            ))}
          </select>
        </label>
        {planned && <Planned d={planned} />}
        <div className="pair">
          <label>
            Activity date
            <input
              type="date"
              required
              value={actual}
              min={p.start_date}
              max={last}
              onChange={(e) => set(e.target.value)}
            />
          </label>
          <label>
            Distance (mi)
            <input
              autoFocus
              required
              type="number"
              step="any"
              min="0.000001"
              max="10000"
              value={miles}
              onChange={(e) => distance(e.target.value)}
            />
          </label>
        </div>
        <label>
          Actual workout
          <select
            value={kind}
            onChange={(e) => select(e.target.value as Input["kind"])}
          >
            {kinds.map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>
        <fieldset>
          <legend>Elapsed time · optional</legend>
          <div className="grid grid-cols-3 gap-2">
            {["Hours", "Minutes", "Seconds"].map((k, i) => (
              <label key={k}>
                {k}
                <input
                  type="number"
                  min="0"
                  placeholder="00"
                  max={i ? 59 : 596522}
                  value={parts[i]}
                  onChange={(e) =>
                    clock(parts.map((x, j) => (i === j ? e.target.value : x)))
                  }
                />
              </label>
            ))}
          </div>
          <b>
            Average pace ·{" "}
            {speed(seconds > 0 && +miles > 0 ? seconds / +miles : null)}
          </b>
        </fieldset>
        <div className="pair">
          {Object.entries({
            effort: ["Easy", "Moderate", "Hard", "Very Hard"],
            feeling: ["Great", "Good", "Okay", "Poor"],
          }).map(([name, values]) => (
            <label key={name}>
              {name}
              <select
                name={name}
                defaultValue={
                  name === "effort" ? run?.effort || "" : run?.feeling || ""
                }
              >
                <option value="">Optional</option>
                {values.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
          ))}
        </div>
        <label>
          Run notes
          <textarea name="notes" defaultValue={run?.notes} maxLength={4000} />
        </label>
        {error && <p role="alert">{error}</p>}
        <div className="between">
          <button disabled={busy} type="button" onClick={close}>
            Cancel
          </button>
          <button disabled={busy} className="primary">
            Save workout
          </button>
        </div>
      </form>
    </dialog>
  );
}
export function LogButton({ day }: { day?: Workout }) {
  const { open, busy } = useLog();
  return (
    <button className="primary" disabled={busy} onClick={() => open({ day })}>
      <Footprints /> Log Workout
    </button>
  );
}
function Entry({ run }: { run: Run }) {
  const { p, open, change, busy } = useLog();
  const locked = p.log?.[run.week - 1]?.locked;
  return (
    <details className="run">
      <summary>
        <span>
          {run.kind} · {fmt(run.miles)} mi
        </span>{" "}
        <span>{speed(run.average_pace_seconds)}</span>
      </summary>
      <p>
        {run.day} ·{" "}
        {run.duration_seconds ? elapsed(run.duration_seconds) : "Untimed"} ·{" "}
        {run.effort || "Effort unreported"} ·{" "}
        {run.feeling || "Feeling unreported"}
      </p>
      {run.notes && <p>{run.notes}</p>}
      {run.scheduled ? <Planned d={run.scheduled} /> : <p>Unscheduled run</p>}
      {locked ? (
        <p>Closed week · This log is locked to preserve submitted history.</p>
      ) : (
        <div className="actions">
          <button disabled={busy} onClick={() => open({ run })}>
            Edit
          </button>
          <button
            disabled={busy}
            onClick={() => {
              if (
                confirm(
                  "Delete this " +
                    run.miles +
                    " mi activity on " +
                    run.day +
                    "?",
                )
              )
                void change(api.removeRun(run), "Activity deleted");
            }}
          >
            Delete
          </button>
        </div>
      )}
    </details>
  );
}
export function DayLog({ d, week }: { d: Workout; week: number }) {
  const { p, change, busy } = useLog();
  const log = p.log?.[week - 1];
  const runs =
    log?.activities.filter(
      (a) => a.scheduled_day === d.day || a.day === d.day,
    ) ?? [];
  const skipped = !!log?.skipped.includes(d.day);
  const actual = runs.filter((a) => a.day === d.day);
  return (
    <div>
      <p>
        {actual.length
          ? fmt(actual.reduce((n, a) => n + a.miles, 0)) + " mi on this date"
          : "No daily activity on this date"}
      </p>
      {runs.map((a) => (
        <Entry run={a} key={a.id} />
      ))}
      {log?.locked ? (
        <p>Closed week · Training history is locked.</p>
      ) : (
        d.day <= race(p) && (
          <div className="actions">
            {!skipped && <LogButton day={d} />}
            {!!d.total_miles &&
              !runs.some((r) => r.scheduled_day === d.day) && (
                <button
                  disabled={busy}
                  onClick={() =>
                    change(
                      api.skip(p.plan_id, d.day, skipped),
                      skipped ? "Skip removed" : "Workout skipped",
                    )
                  }
                >
                  {skipped ? "Undo skip" : "Skip workout"}
                </button>
              )}
          </div>
        )
      )}
    </div>
  );
}
export function Status({ d, week }: { d: Workout; week: number }) {
  const { p } = useLog();
  const log = p.log?.[week - 1];
  const linked = log?.activities.filter((a) => a.scheduled_day === d.day) ?? [];
  const total = linked.reduce((n, a) => n + a.miles, 0);
  return (
    <span className="state">
      {workoutState(d, log)}
      {linked.length ? " · " + fmt(total) + " mi actual" : ""}
    </span>
  );
}
export function Feed({ recent = false }: { recent?: boolean }) {
  const { p } = useLog();
  const [week, choose] = useState(""),
    [start, from] = useState(""),
    [end, to] = useState("");
  const all = (p.log ?? []).flatMap((w) => w.activities).reverse();
  const runs = all
    .filter(
      (r) =>
        (!week || r.week === +week) &&
        (!start || r.day >= start) &&
        (!end || r.day <= end),
    )
    .slice(0, recent ? 3 : undefined);
  return (
    <article>
      <div className="between">
        <h2>{recent ? "Recent runs" : "Running log"}</h2>
        {!recent && <LogButton />}
      </div>
      {!recent && (
        <div className="filters">
          <label>
            Filter week
            <select value={week} onChange={(e) => choose(e.target.value)}>
              <option value="">All weeks</option>
              {p.weeks.map((w) => (
                <option key={w.week} value={w.week}>
                  Week {w.week}
                </option>
              ))}
            </select>
          </label>
          <label>
            From
            <input
              type="date"
              value={start}
              onChange={(e) => from(e.target.value)}
            />
          </label>
          <label>
            Through
            <input
              type="date"
              value={end}
              onChange={(e) => to(e.target.value)}
            />
          </label>
        </div>
      )}
      {start && end && start > end ? (
        <p role="alert">Choose an end date on or after the start.</p>
      ) : !runs.length ? (
        <p>
          {all.length
            ? "No matching runs."
            : "No individual activities recorded. Previous weekly reports remain in Activity."}
        </p>
      ) : (
        runs.map((r, i) => (
          <div key={r.id}>
            {runs[i - 1]?.day !== r.day && (
              <small className="mt-5">
                {r.day} · Week {r.week}
              </small>
            )}
            <Entry run={r} />
          </div>
        ))
      )}
    </article>
  );
}
