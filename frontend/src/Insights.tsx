import { Feed } from "./Log";
import {
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
  BarChart,
  Bar,
  Cell,
} from "recharts";
import { useEffect, useState } from "react";
import { api, date, fmt, metrics, pace, time, type Revision } from "./data";
import type { Props } from "./Training";
import { Chart } from "./Chart";
export function Insights({ p }: Props) {
  const [history, set] = useState<Revision[]>(),
    [error, fail] = useState("");
  useEffect(() => {
    api
      .revisions(p.plan_id)
      .then(set)
      .catch((e) => fail(e.message));
  }, [p.plan_id, p.revision]);
  const { elapsed, rows } = metrics(p);
  const due = Math.min(p.duration_weeks, Math.max(0, Math.floor(elapsed / 7)));
  const logged = rows.filter(
    (c) => c.week <= due && (c.actual ?? 0) > 0,
  ).length;
  const speeds = Object.entries(p.paces).map(([name, value]) => {
    const [m, s] = value.split(" ")[0].split(":");
    return { name, value, seconds: Number(m) * 60 + Number(s) };
  });
  return (
    <>
      <h1>Insights</h1>
      <article>
        <small>Consistency · elapsed weeks</small>
        <h2>
          {logged} of {due} weeks with running logged
        </h2>
        <p>
          {due - rows.filter((c) => c.week <= due && c.actual != null).length}{" "}
          unreported · Missing reports appear as gaps. Adherence compares
          completed miles to that week’s scheduled training. Open weeks use
          partial totals. View data for the status of each week. Pace covers
          timed training only.
        </p>
      </article>
      <div className="pair">
        <Chart p={p} title="Weekly miles" />
        <Chart p={p} title="Long runs" mode="long" />
        <Chart p={p} title="Cumulative logged miles" mode="cumulative" />
        <Chart p={p} title="Weekly adherence" mode="adherence" />
        <Chart p={p} title="Dated training activities" mode="count" />
        <Chart p={p} title="Average pace" mode="speed" />
      </div>
      <Feed recent />
      <div className="pair">
        <article>
          <h2>Goal pace · {pace(p.marathon_pace)} /mi</h2>
          <p>Fast end of each target range · min/mi</p>
          <ResponsiveContainer width="100%" height={175}>
            <BarChart data={speeds} layout="vertical">
              <XAxis type="number" tickFormatter={time} allowDecimals={false} />
              <YAxis type="category" dataKey="name" width={85} />
              <Tooltip formatter={(v) => time(Number(v))} />
              <Bar dataKey="seconds" name="Pace">
                {speeds.map((s) => (
                  <Cell fill="#52664a" key={s.name} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          {speeds.map((s) => (
            <p className="between" key={s.name}>
              {s.name}
              <b>{s.value}</b>
            </p>
          ))}
        </article>
        <article>
          <h2>Revision history</h2>
          {error ||
            (!history
              ? "Loading…"
              : history.map((r) => (
                  <section key={r.revision}>
                    <b>
                      Revision {r.revision} · {date(r.created_at)}
                    </b>
                    <p>
                      Scheduled peak {fmt(r.weekly_goal.scheduled)} mi · Long
                      run {fmt(r.long_run_goal.scheduled)} mi
                    </p>
                    {r.changed_weeks.length > 0 && (
                      <p>Changed weeks {r.changed_weeks.join(", ")}</p>
                    )}
                  </section>
                )))}
        </article>
      </div>
    </>
  );
}
