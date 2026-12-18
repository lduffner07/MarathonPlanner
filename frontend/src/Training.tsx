import { DayLog, Status, LogButton, Feed } from "./Log";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowUpRight,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Timer,
  Route,
  Mountain,
  Footprints,
  Flag,
  Sun,
} from "lucide-react";
import {
  date,
  days,
  fmt,
  metrics,
  pace,
  race,
  time,
  today,
  type Plan,
  type Week,
} from "./data";
import { Chart } from "./Chart";
export type Props = { p: Plan };
export function Goals({ p }: Props) {
  return (
    <article>
      <h2>Peak targets</h2>
      <table>
        <thead>
          <tr>
            <th>Miles</th>
            <th>Desired</th>
            <th>Projected</th>
            <th>Scheduled</th>
          </tr>
        </thead>
        <tbody>
          {[p.weekly_goal, p.long_run_goal].map((g, i) => (
            <tr key={i}>
              <td>{i ? "Long run" : "Weekly"}</td>
              <td>{fmt(g.desired)}</td>
              <td>{fmt(g.projected)}</td>
              <td>
                <b>{fmt(g.scheduled)}</b>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </article>
  );
}
export function Coach({ p }: Props) {
  const messages = [
    ...new Set(
      [...p.warnings, ...p.conflicts].map(
        (w) => (w.week ? "Week " + w.week + " · " : "") + w.message,
      ),
    ),
  ];
  return (
    <article className="coach">
      <small>
        <Sun /> Adaptive coach
      </small>
      {p.requires_review && <h2>Review required before resuming</h2>}
      {messages.slice(0, 2).map((m) => (
        <p key={m}>{m}</p>
      ))}
      {messages.length > 2 && (
        <details>
          <summary>All {messages.length} notices</summary>
          {messages.map((m) => (
            <p key={m}>{m}</p>
          ))}
        </details>
      )}
      {!p.requires_review && !messages.length && (
        <p>
          {p.checkins.length
            ? "Check-ins recorded through week " +
              p.checkins.at(-1)?.week +
              ". Compare your logged mileage with the schedule in Insights."
            : "Check in after your first week to compare your plan with what you ran."}
        </p>
      )}
    </article>
  );
}
function Structure({ d }: { d: Week["days"][number] }) {
  return (
    <>
      <div>
        {d.pace && (
          <p>
            <b>{d.pace}</b>
          </p>
        )}
        {d.details && <p>{d.details}</p>}
      </div>
      {!!(d.warmup + d.quality + d.cooldown) && (
        <p>
          Warm-up {d.warmup} mi · Quality {d.quality} mi · Cool-down{" "}
          {d.cooldown} mi{d.easy_miles > 0 && <> · Easy {d.easy_miles} mi</>}
        </p>
      )}
    </>
  );
}
function Schedule({ w, compact = false }: { w: Week; compact?: boolean }) {
  const [q] = useSearchParams();
  return (
    <article>
      <div className="between">
        <h2>{compact ? "Week " + w.week + " schedule" : "Daily workouts"}</h2>
        {compact && <Link to="/plan">Calendar ↗</Link>}
      </div>
      {w.days.map((d, i) => {
        const label = (
          <span className="schedule">
            <span>
              {days[i].slice(0, 3)} {d.day.slice(-2)}
            </span>
            <strong>
              <i
                style={{
                  background:
                    d.kind === "Rest"
                      ? "#ccc"
                      : d.kind === "Easy"
                        ? "#8c9c79"
                        : d.kind === "Long Run"
                          ? "#354d69"
                          : "#da805f",
                }}
              />
              {d.kind}
              <Status d={d} week={w.week} />
            </strong>
            <b>{d.total_miles ? d.total_miles + " mi" : "—"}</b>
          </span>
        );
        const cls = d.day === today() ? "now" : "";
        return compact ? (
          <Link
            className={cls}
            to={"/plan?week=" + w.week + "&day=" + d.day}
            key={d.day}
          >
            {label}
          </Link>
        ) : (
          <details key={d.day} className={cls} open={q.get("day") === d.day}>
            <summary>{label}</summary>
            <Structure d={d} />
            <DayLog d={d} week={w.week} />
          </details>
        );
      })}
    </article>
  );
}
export function Home({ p }: Props) {
  const { current, week, elapsed, left, total, longest, rows } = metrics(p);
  const d = week.days.find((x) => x.day === today() && left >= 0);
  const count = rows.reduce((n, r) => n + (r.count ?? 0), 0);
  const stats = [
    {
      icon: Footprints,
      name: "Week " + week.week + " · logged / plan",
      value: fmt(rows[current].actual) + " / " + week.training_miles,
    },
    { icon: Route, name: "Block miles logged", value: fmt(total) },
    { icon: Mountain, name: "Longest run logged", value: fmt(longest) },
    { icon: Timer, name: "Goal marathon pace", value: pace(p.marathon_pace) },
  ];
  return (
    <>
      <header>
        <small>
          {new Date().toLocaleDateString("en-US", {
            weekday: "long",
            month: "long",
            day: "numeric",
          })}
        </small>
        <h1>
          Let’s get after it{p.display_name ? ", " + p.display_name : ""}.
        </h1>
      </header>
      <div className="split">
        <article className="hero">
          <small>
            <Flag /> The road to
          </small>
          <h2>{p.race_name || "Marathon"}</h2>
          <p>
            {date(race(p))}, {race(p).slice(0, 4)} {p.race_location}
          </p>
          <div className="flex gap-6 mt-auto">
            <div>
              <strong>{left < 0 ? "Past" : left === 0 ? "Today" : left}</strong>
              <div>
                {left < 0
                  ? "Race date passed"
                  : left === 0
                    ? "Race day"
                    : "Days to go"}
              </div>
            </div>
            <div>
              <strong>{time(p.profile.goal_minutes_total)}</strong>
              <div>Goal time</div>
            </div>
          </div>
          <progress
            aria-label="Block progress"
            max={left + elapsed}
            value={Math.min(left + elapsed, Math.max(0, elapsed))}
          />
          <div>
            {elapsed < 0
              ? "Starts " + date(p.start_date)
              : left < 0
                ? "Block ended"
                : "Week " + week.week + " of " + p.duration_weeks}{" "}
            · {week.week_type}
          </div>
        </article>
        <article className="workout">
          <small>
            <CalendarDays /> Today’s workout
          </small>
          <h2>{d?.kind ?? (elapsed < 0 ? "Up next" : "Block ended")}</h2>
          {d ? (
            <>
              {d.total_miles > 0 && <strong>{d.total_miles} mi</strong>}
              <Structure d={d} />
            </>
          ) : (
            <p>
              {elapsed < 0
                ? "Your first week starts " + p.start_date
                : "View your race week or start a new plan."}
            </p>
          )}
          {d && <Status d={d} week={week.week} />}
          <div className="actions">
            {d &&
              !p.log?.[current]?.locked &&
              !p.log?.[current]?.skipped.includes(d.day) && (
                <LogButton day={d} />
              )}
            <Link
              to={
                "/plan?week=" +
                week.week +
                "&day=" +
                (d?.day || week.days[0].day)
              }
            >
              {d ? "Workout details" : "View week"} <ArrowUpRight />
            </Link>
          </div>
        </article>
      </div>
      <div className="stats">
        {stats.map((s) => (
          <article key={s.name}>
            <s.icon />
            <p>{s.name}</p>
            <strong>{s.value}</strong> {s.icon === Timer ? "/mi" : "mi"}
          </article>
        ))}
      </div>
      <div className="between">
        <b>
          Week {week.week} · {rows[current].status} ·{" "}
          {rows[current].adherence == null
            ? "—"
            : rows[current].adherence + "% of plan"}
        </b>
        <span>
          {count} dated training {count === 1 ? "activity" : "activities"}
        </span>
      </div>
      {total == null && (
        <p>
          — No training logged yet.{" "}
          <Link to="/activity">Log an activity →</Link>
        </p>
      )}
      <div className="split">
        <Chart p={p} title="Training progression" />
        <Schedule w={week} compact />
      </div>
      <div className="split">
        <section>
          <Goals p={p} />
          <Feed recent />
        </section>
        <div>
          <Coach p={p} />
          <Link to="/activity">Training check-in & adjustments →</Link>
        </div>
      </div>
    </>
  );
}

export function Calendar({ p }: Props) {
  const [q, set] = useSearchParams();
  const w = p.weeks[Number(q.get("week")) - 1] || metrics(p).week;
  function go(n: number) {
    set({ week: String(n) });
  }
  return (
    <>
      <h1>Training plan</h1>
      <div className="between">
        <button
          disabled={w.week === 1}
          onClick={() => go(w.week - 1)}
          aria-label="Previous week"
        >
          <ChevronLeft />
        </button>
        <select
          aria-label="Training week"
          value={w.week}
          onChange={(e) => go(+e.target.value)}
        >
          {p.weeks.map((x) => (
            <option key={x.week} value={x.week}>
              Week {x.week} · {date(x.days[0].day)} – {date(x.days[6].day)} ·{" "}
              {x.week_type}
            </option>
          ))}
        </select>
        <button
          disabled={w.week === p.duration_weeks}
          onClick={() => go(w.week + 1)}
          aria-label="Next week"
        >
          <ChevronRight />
        </button>
      </div>
      <div className="split">
        <Schedule w={w} />
        <section>
          <article>
            <small>
              {w.week_type} · Week {w.week}
            </small>
            <h2>{w.training_miles} mi training</h2>
            <p>
              {fmt(p.log?.[w.week - 1]?.training_miles)} mi logged ·{" "}
              {metrics(p).rows[w.week - 1].status}
            </p>
            <p>
              Target {w.target_training_miles} mi · Long run{" "}
              {fmt(w.long_run_miles)} mi
            </p>
            {!!w.race_miles && (
              <b>
                + {w.race_miles} mi race = {w.total_miles} mi total
              </b>
            )}
            {w.warnings.map((m) => (
              <p key={m}>{m}</p>
            ))}
          </article>
          <Goals p={p} />
          <Coach p={p} />
        </section>
      </div>
    </>
  );
}
