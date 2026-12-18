import { Feed } from "./Log";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  date,
  fmt,
  type Plan,
  type Check,
  type Proposal,
  race,
} from "./data";
import { Chart } from "./Chart";
import { Coach, Goals } from "./Training";
export function Activity({
  p,
  refresh,
  review,
}: {
  p: Plan;
  refresh: (p: Plan, message: string) => void;
  review: (a: Proposal) => void;
}) {
  const first = (p.checkins.at(-1)?.week || 0) + 1;
  const [week, set] = useState(
      p.log?.find((w) => !w.locked && w.activities.length)?.week ?? first,
    ),
    [sessions, count] = useState<number[]>([]),
    [error, fail] = useState(""),
    [pending, wait] = useState(false);
  const w = p.weeks[week - 1];
  const log = p.log?.[week - 1];
  const dated = log?.sessions || [];
  const [reconcile, adjust] = useState(false);
  const [confirmed, confirmReview] = useState(false);

  const recovery = p.weeks[week]?.week_type === "recovery";
  const reviewKey = JSON.stringify(dated);
  useEffect(() => {
    adjust(false);
    confirmReview(false);
  }, [reviewKey]);
  const racing = w?.week_type === "race";
  async function submit(form?: HTMLFormElement) {
    wait(true);
    fail("");
    try {
      if (!form) return review(await api.propose(p.plan_id));
      const f = new FormData(form);
      const get = (key: string) => String(f.get(key) || "");
      const report: Check = {
        week,
        activity_ids:
          log?.activities.filter((a) => a.kind !== "Race").map((a) => a.id) ??
          [],
        actual_mileage: +get("total"),
        actual_long_run: racing ? null : +get("long"),
        effort: get("effort") as Check["effort"],
        fatigue: get("fatigue") as Check["fatigue"],
        health: get("health") as Check["health"],
        recovery_successful: !f.has("tired"),
        resume_after_review: f.has("resume"),
        notes: get("notes"),
        sessions: dated.length
          ? dated
          : sessions.map((i) => ({
              day: get("day" + i),
              miles: +get("miles" + i),
            })),
      };
      if (recovery && get("reduction"))
        report.recovery_reduction = +get("reduction") / 100;
      if ((report.actual_long_run ?? 0) > report.actual_mileage)
        throw Error("Long run exceeds weekly miles.");
      await api.check(p.plan_id, report);
      const updated = await api.load(p.plan_id).catch(() => {
        throw Error("Check-in saved. Reload to retrieve your updated plan.");
      });
      form.reset();
      adjust(false);
      confirmReview(false);
      count([]);
      set(week + 1);
      refresh(
        updated,
        "Week " + week + " saved. Review your adjustment when ready.",
      );
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <>
      <h1>Activity</h1>
      <Feed />
      {p.checkins.at(-1)?.plan_revision === p.revision && (
        <article className="between">
          <h2>Adaptive training</h2>
          <button
            className="primary"
            disabled={pending}
            onClick={() => submit()}
          >
            Generate adjustment
          </button>
        </article>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="split">
        <article>
          <h2 id="checkin">Weekly check-in</h2>
          {w ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void submit(e.currentTarget);
              }}
            >
              <label>
                Training week
                <select
                  value={week}
                  onChange={(e) => {
                    adjust(false);
                    confirmReview(false);
                    set(+e.target.value);
                    count([]);
                  }}
                >
                  {p.weeks.slice(first - 1).map((x) => (
                    <option key={x.week} value={x.week}>
                      Week {x.week} · {date(x.days[0].day)} · {x.week_type}
                    </option>
                  ))}
                </select>
              </label>
              <p>
                Reports are final and chronological.{" "}
                {week > first && "Skipped weeks cannot be filled in later."}{" "}
                Enter 0 for missed runs. Exclude the marathon.
              </p>
              <section key={week}>
                {dated.length > 0 && (
                  <div className="note">
                    <b>Recorded · {log?.training_miles} mi</b>
                    {dated.map((s, i) => (
                      <p key={i}>
                        {s.day} · {s.miles} mi
                      </p>
                    ))}
                    <label>
                      <input
                        type="checkbox"
                        checked={reconcile}
                        onChange={(e) => adjust(e.target.checked)}
                      />{" "}
                      Include missing training
                    </label>
                    {reconcile && (
                      <p>
                        Enter the full weekly total and longest run including
                        any unlogged miles. This adds no invented dates. To
                        correct a logged run, edit it above first.
                      </p>
                    )}
                  </div>
                )}
                <div key={String(reconcile) + reviewKey}>
                  <div className="pair">
                    <label>
                      Actual weekly miles
                      <input
                        required
                        type="number"
                        min="0"
                        step="any"
                        name="total"
                        defaultValue={log?.training_miles ?? ""}
                        readOnly={!!dated.length && !reconcile}
                      />
                    </label>
                    {!racing && (
                      <label>
                        Actual long run
                        <input
                          required
                          type="number"
                          min="0"
                          step="any"
                          name="long"
                          defaultValue={log?.longest ?? ""}
                          readOnly={!!dated.length && !reconcile}
                        />
                      </label>
                    )}
                  </div>
                </div>
                <div className="pair">
                  {Object.entries({
                    effort: ["manageable", "easy", "difficult"],
                    fatigue: ["normal", "elevated", "high"],
                    health: ["healthy", "illness", "injury"],
                  }).map(([key, options]) => (
                    <label key={key}>
                      {key}
                      <select name={key}>
                        {options.map((o) => (
                          <option key={o}>{o}</option>
                        ))}
                      </select>
                    </label>
                  ))}
                  {recovery && (
                    <label>
                      Next recovery cut % (optional)
                      <input
                        type="number"
                        name="reduction"
                        min="15"
                        max="99.99"
                        step="any"
                      />
                    </label>
                  )}
                </div>
                <label>
                  <input name="tired" type="checkbox" /> Recovery was
                  unsuccessful
                </label>
                {p.requires_review && (
                  <label>
                    <input type="checkbox" name="resume" /> Resume after review
                  </label>
                )}
                {!dated.length && (
                  <>
                    {sessions.map((i) => (
                      <div className="flex items-end gap-2" key={i}>
                        <label>
                          Date
                          <input
                            type="date"
                            name={"day" + i}
                            min={w.days[0].day}
                            max={
                              racing
                                ? new Date(Date.parse(race(p)) - 86400000)
                                    .toISOString()
                                    .slice(0, 10)
                                : w.days[6].day
                            }
                            required
                          />
                        </label>
                        <label>
                          Miles
                          <input
                            required
                            type="number"
                            name={"miles" + i}
                            min=".001"
                            step="any"
                          />
                        </label>
                        <button
                          type="button"
                          onClick={() => count(sessions.filter((x) => x !== i))}
                        >
                          Remove
                        </button>
                      </div>
                    ))}
                    <button
                      type="button"
                      disabled={
                        sessions.length >= 100 ||
                        (racing && p.profile.race_day === "Monday")
                      }
                      onClick={() =>
                        count([...sessions, (sessions.at(-1) ?? 0) + 1])
                      }
                    >
                      + Add completed session
                    </button>
                  </>
                )}
                <p>
                  Saving closes this week and all earlier weeks. Activities
                  cannot be changed afterward.
                </p>
                {dated.length > 0 && (
                  <label>
                    <input
                      type="checkbox"
                      required
                      checked={confirmed}
                      onChange={(e) => confirmReview(e.target.checked)}
                    />{" "}
                    I reviewed these sessions and totals
                  </label>
                )}
                <label>
                  Training notes
                  <textarea name="notes" maxLength={4000} />
                </label>
              </section>
              <button disabled={pending} className="primary">
                Save check-in
              </button>
              {error && <p role="alert">{error}</p>}
            </form>
          ) : (
            <p>No further weeks to log.</p>
          )}
        </article>
        <section>
          <Coach p={p} />
          <article>
            <h2>Submitted weeks</h2>
            {!p.checkins.length && <p>No reports yet.</p>}
            {[...p.checkins].reverse().map((c) => (
              <details key={c.week}>
                <summary>
                  Week {c.week} · {c.actual_mileage} / {c.planned_mileage} mi
                </summary>
                <p>
                  Long run {fmt(c.actual_long_run)} mi · {c.effort} ·{" "}
                  {c.fatigue} fatigue · {c.health}
                </p>
                <p>{c.notes}</p>
                {c.sessions?.map((s, i) => (
                  <p key={i}>
                    {s.day} · {s.miles} mi
                  </p>
                ))}
              </details>
            ))}
            {!!p.prior_sessions.length && (
              <>
                <h2>Before this block</h2>
                {p.prior_sessions.map((s, i) => (
                  <p key={i}>
                    {s.day} · {s.miles} mi
                  </p>
                ))}
              </>
            )}
          </article>
        </section>
      </div>
    </>
  );
}
export function Review({
  a,
  done,
}: {
  a: Proposal;
  done: (p: Plan, message: string) => void;
}) {
  const [error, fail] = useState(""),
    [busy, wait] = useState(false);
  async function decide(action: "accept" | "reject") {
    wait(true);
    try {
      done(
        await api.decide(a, action),
        action === "accept"
          ? "Adjustment accepted. Revision " +
              a.proposed.revision +
              " is active."
          : "Adjustment rejected. Your plan is unchanged.",
      );
    } catch (e) {
      fail((e as Error).message);
      wait(false);
    }
  }
  return (
    <>
      <h1>Review adjustment</h1>
      <article>
        <small>Proposal · Revision {a.proposed.revision}</small>
        <p>Your current schedule stays active until you accept.</p>
        {a.reasons.map((s) => (
          <p key={s}>{s}</p>
        ))}
      </article>
      <div className="pair">
        <Goals p={a.proposed} />
        <Coach p={a.proposed} />
        <Chart title="Weekly miles" p={a.original} proposal={a.proposed} />
        <Chart
          title="Long runs"
          mode="long"
          p={a.original}
          proposal={a.proposed}
        />
      </div>
      <article>
        <h2>Affected weeks</h2>
        {a.changes.length ? (
          <table>
            <thead>
              <tr>
                <th>Week</th>
                <th>Training mi</th>
                <th>Long run mi</th>
              </tr>
            </thead>
            <tbody>
              {a.changes.map((c) => (
                <tr key={c.week}>
                  <td>{c.week}</td>
                  <td>
                    {c.previous_miles} → {c.updated_miles}
                  </td>
                  <td>
                    {fmt(c.previous_long_run)} → {fmt(c.updated_long_run)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p>No mileage changes.</p>
        )}
      </article>
      {error && (
        <p role="alert">
          {error}{" "}
          <Link reloadDocument to="/activity">
            Refresh training log
          </Link>
        </p>
      )}
      <div className="between">
        <button disabled={busy} onClick={() => decide("reject")}>
          Reject
        </button>
        <button
          disabled={busy}
          className="primary"
          onClick={() => decide("accept")}
        >
          Accept adjustment
        </button>
      </div>
    </>
  );
}
