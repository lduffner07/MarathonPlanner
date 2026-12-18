import { TrendingUp } from "lucide-react";
import {
  ResponsiveContainer,
  LineChart,
  CartesianGrid,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ReferenceLine,
} from "recharts";
import { fmt, metrics, time, type Plan } from "./data";
const colors: Record<string, string> = {
  build: "#52664A",
  recovery: "#354D69",
  peak: "#aa5336",
  taper: "#795c35",
  race: "#202020",
};
export function Chart({
  p,
  title,
  mode = "weekly",
  proposal,
}: {
  p: Plan;
  title: string;
  mode?: "weekly" | "long" | "cumulative" | "adherence" | "count" | "speed";
  proposal?: Plan;
}) {
  const { rows, current, elapsed, left } = metrics(p);
  const single = mode !== "long" && mode !== "weekly";
  const unit =
    mode === "adherence"
      ? "%"
      : mode === "count"
        ? "runs"
        : mode === "speed"
          ? "min/mi"
          : "mi";
  const format = (v: number | null) =>
    mode === "speed" && v != null ? time(Math.round(v)) : fmt(v);
  const first = mode === "long" ? "long" : "planned";
  const second = mode === "long" ? "completed" : single ? mode : "actual";
  const data = rows.map((r, i) => ({
    ...r,
    revised:
      proposal &&
      (mode === "long"
        ? proposal.weeks[i].long_run_miles
        : proposal.weeks[i].training_miles),
  }));
  return (
    <article>
      <div className="between">
        <h2>{title}</h2>
        <TrendingUp />
      </div>
      <div className="legend">
        {!single && <span>━ {proposal ? "Current" : "Planned"}</span>}
        <b>
          ●{" "}
          {proposal
            ? "Proposed"
            : mode === "adherence"
              ? "Adherence"
              : "Completed"}
        </b>
        <span>Week / {unit}</span>
      </div>
      {single && !rows.some((r) => r[second] != null) ? (
        <p>
          {mode === "speed"
            ? "Record elapsed time to see pace."
            : "Log training to see this trend."}
        </p>
      ) : (
        <>
          <ResponsiveContainer width="100%" height={210} minWidth={0}>
            <LineChart
              data={data}
              margin={{ top: 16, right: 14, left: -25, bottom: 0 }}
            >
              <CartesianGrid vertical={false} stroke="#eaeae6" />
              <XAxis
                dataKey="week"
                tickLine={false}
                axisLine={false}
                minTickGap={12}
              />
              <YAxis
                axisLine={false}
                tickLine={false}
                tickFormatter={format}
                allowDecimals={mode !== "count"}
              />
              <Tooltip
                formatter={(v) => format(Number(v))}
                labelFormatter={(v) =>
                  "Week " +
                  v +
                  " · " +
                  rows[Number(v) - 1]?.phase +
                  (proposal ? "" : " · " + rows[Number(v) - 1]?.status)
                }
              />
              {elapsed >= 0 && left >= 0 && (
                <ReferenceLine
                  x={current + 1}
                  stroke="#52664a"
                  strokeDasharray="4 4"
                  label={{ value: "Now", position: "top", fontSize: 11 }}
                />
              )}
              {!single && (
                <Line
                  dataKey={first}
                  name={proposal ? "Current" : "Planned"}
                  stroke="#354D69"
                  strokeWidth={2.5}
                  dot={false}
                  isAnimationActive={false}
                />
              )}
              <Line
                dataKey={proposal ? "revised" : second}
                name={
                  proposal
                    ? "Proposed"
                    : mode === "speed"
                      ? "Pace"
                      : single
                        ? mode
                        : "Completed"
                }
                stroke="#a94c30"
                strokeWidth={3}
                dot={{ r: 3 }}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
          <div className="flex gap-0.5">
            {rows.map((r) => (
              <span
                key={r.week}
                title={"Week " + r.week + " · " + r.phase}
                className="flex-1 h-1.5"
                style={{ backgroundColor: colors[r.phase] }}
              />
            ))}
          </div>
          <div className="legend">
            {Object.keys(colors).map((k) => (
              <span key={k} style={{ color: colors[k] }}>
                ■ {k}
              </span>
            ))}
          </div>
          <details>
            <summary>View data</summary>
            <table>
              <thead>
                <tr>
                  <th>Week</th>
                  <th>Phase</th>
                  {!single && <th>{proposal ? "Current" : "Planned"}</th>}
                  <th>{proposal ? "Proposed" : single ? mode : "Actual"}</th>
                </tr>
              </thead>
              <tbody>
                {data.map((r) => (
                  <tr key={r.week}>
                    <td>{r.week}</td>
                    <td>
                      {r.phase} {!proposal && r.status}
                    </td>
                    {!single && <td>{fmt(r[first])}</td>}
                    <td>
                      {format((proposal ? r.revised : r[second]) ?? null)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </article>
  );
}
