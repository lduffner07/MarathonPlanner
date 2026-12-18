import { useState } from "react";
import { ArrowRight, Check as Tick } from "lucide-react";
import { Link } from "react-router-dom";
import {
  api,
  add,
  monday,
  days,
  today,
  weekday,
  time,
  diff,
  type Day,
  type RequestPlan,
  type Plan,
} from "./data";
export function Logo() {
  return (
    <div className="logo">
      extramile<span>.</span>
    </div>
  );
}
const steps = [
  "The runner",
  "The race",
  "Your foundation",
  "Your week",
  "Review",
];
export default function Onboard({
  save,
  existing,
}: {
  save: (p: Plan) => void;
  existing: boolean;
}) {
  const [step, set] = useState(0),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const [fields, update] = useState<Record<string, string>>({
    experience: "intermediate",
    weeks: "16",
    start: monday(today()),
    race: add(monday(today()), 111),
    hours: "3",
    minutes: "30",
    speed: "Automatic",
    taper: "3",
  });
  const [running, run] = useState<Day[]>(
      days.filter((_, i) => ![0, 4].includes(i)),
    ),
    [long, choose] = useState<Day>("Sunday"),
    [speed, pick] = useState<Day[]>([]);
  const f = fields;
  function change(k: string, v: string) {
    const next = { ...f, [k]: v };
    if (k === "race" && v && +f.weeks >= 4 && +f.weeks <= 52)
      next.start = add(monday(v), 7 * (1 - +f.weeks));
    if (k === "weeks" && +v >= 4 && +v <= 52 && f.race)
      next.start = add(monday(f.race), 7 * (1 - +v));
    if (k === "start" && v && f.race)
      next.weeks = String(1 + diff(monday(f.race), monday(v)) / 7);
    update(next);
    fail("");
  }
  function input(
    k: string,
    label: string,
    type = "text",
    min = 0,
    max?: number,
    optional = false,
  ) {
    return (
      <label>
        {label}
        <input
          type={type}
          required={!optional}
          value={f[k] ?? ""}
          onChange={(e) => change(k, e.target.value)}
          min={type === "number" ? min : undefined}
          max={max}
          step={type === "number" && max === undefined ? "any" : undefined}
          maxLength={k === "name" ? 80 : k === "why" ? 500 : 120}
        />
      </label>
    );
  }
  function select(k: string, label: string, options: string[]) {
    return (
      <label>
        {label}
        <select value={f[k]} onChange={(e) => change(k, e.target.value)}>
          {options.map((o) => (
            <option key={o}>{o}</option>
          ))}
        </select>
      </label>
    );
  }
  function toggles(speedMode = false) {
    const selected = speedMode ? speed : running;
    return (
      <div className="days">
        {days.map((d) => (
          <button
            type="button"
            key={d}
            aria-label={d}
            disabled={speedMode && (!running.includes(d) || long === d)}
            aria-pressed={selected.includes(d)}
            onClick={() => {
              const next = days.filter((x) =>
                x === d ? !selected.includes(x) : selected.includes(x),
              );
              if (speedMode) return pick(next);
              run(next);
              pick(speed.filter((x) => next.includes(x)));
              if (!next.includes(long)) choose(next.at(-1) ?? "Sunday");
            }}
          >
            {d.slice(0, 3)}
          </button>
        ))}
      </div>
    );
  }
  const goal = +f.hours * 60 + +f.minutes;
  const manual = f.speed === "Preferred days";
  const prefs = manual ? speed.join(", ") : f.speed;
  const titles = [
    "Who’s running?",
    "Set your sights.",
    "Where are you now?",
    "Find your rhythm.",
    "Ready to run?",
  ];
  async function submit() {
    if (!step && !f.name?.trim()) return fail("Enter your display name.");
    if (step === 1) {
      if (!f.title?.trim() || !goal)
        return fail("Enter a race name and positive goal time.");
      if (
        weekday(f.start) !== 0 ||
        diff(monday(f.race), f.start) !== 7 * (+f.weeks - 1)
      )
        return fail(
          "Start on the Monday of week one. Race day must fall in the last week.",
        );
    }
    if (
      step === 2 &&
      (+f.peak < +f.base ||
        +f.target < +f.long ||
        +f.long > +f.base ||
        +f.target > +f.peak)
    )
      return fail(
        "Peak distances must match or exceed current distances. Each long run must fit within its weekly mileage.",
      );
    if (step === 3 && (!running.length || (manual && !speed.length)))
      return fail(
        "Select your running days and at least one preferred speed day in manual mode.",
      );
    fail("");
    if (step < 4) return set(step + 1);
    wait(true);
    try {
      save(
        await api.create({
          display_name: f.name.trim(),
          motivation: f.why,
          race_name: f.title.trim(),
          race_location: f.place,
          experience: f.experience as RequestPlan["experience"],
          starting_mileage: +f.base,
          desired_peak_mileage: +f.peak,
          current_long_run: +f.long,
          desired_peak_long_run: +f.target,
          weeks: +f.weeks,
          goal_minutes_total: goal,
          long_run_day: long,
          running_days: running,
          automatic_speed_workouts: f.speed === "Automatic",
          speed_workout_days: manual ? speed : [],
          race_day: days[weekday(f.race)],
          start_date: f.start,
          taper_weeks: +f.taper,
        }),
      );
    } catch (e) {
      fail((e as Error).message);
      wait(false);
    }
  }
  return (
    <main className="welcome">
      <aside>
        <Logo />
        <h1>
          Built for the
          <br /> miles that
          <br /> matter.
        </h1>
      </aside>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="between">
          <small>
            Step 0{step + 1} / 05 · {steps[step]}
          </small>
          {existing && <Link to="/">Cancel</Link>}
        </div>
        <progress aria-label="Onboarding progress" value={step + 1} max={5} />
        <h1>{titles[step]}</h1>
        <section key={step}>
          {step === 0 && (
            <>
              <p>
                Start with your story. We’ll build a marathon plan that adapts
                as you train.
              </p>
              {input("name", "Display name")}
              {select("experience", "Running experience", [
                "beginner",
                "intermediate",
                "advanced",
              ])}
              {input(
                "why",
                "What keeps you running? (optional)",
                "text",
                0,
                undefined,
                true,
              )}
            </>
          )}
          {step === 1 && (
            <>
              {input("title", "Race name")}
              {input(
                "place",
                "Location (optional)",
                "text",
                0,
                undefined,
                true,
              )}
              <div className="pair">
                {input("race", "Race date", "date")}
                {input("weeks", "Training weeks", "number", 4, 52)}
                {input("hours", "Goal hours", "number", 0, 99)}
                {input("minutes", "Goal minutes", "number", 0, 59)}
              </div>
              {input("start", "Training start · Monday", "date")}
              <p>
                Changing the race or duration moves your start. Changing the
                start updates the duration.
              </p>
            </>
          )}
          {step === 2 && (
            <>
              <p>Enter distances in miles. Decimals are welcome.</p>
              {input("base", "Current weekly miles", "number", 0.001)}
              {input("peak", "Desired peak weekly miles", "number", 0.001)}
              {input("long", "Current long run", "number", 0.001)}
              {input("target", "Desired peak long run", "number", 0.001)}
            </>
          )}
          {step === 3 && (
            <>
              Available running days{toggles()}
              <label>
                Long run
                <select
                  value={long}
                  onChange={(e) => {
                    choose(e.target.value as Day);
                    pick(speed.filter((d) => d !== e.target.value));
                  }}
                >
                  {running.map((d) => (
                    <option key={d}>{d}</option>
                  ))}
                </select>
              </label>
              {select("speed", "Speed workouts", [
                "Automatic",
                "Preferred days",
                "Disabled",
              ])}
              {manual && toggles(true)}
              {select("taper", "Taper weeks including race week", ["2", "3"])}
            </>
          )}
          {step === 4 && (
            <>
              <h2>
                {f.title} · {time(goal)}
              </h2>
              <p>
                {f.name} · {f.experience} · {f.place}
              </p>
              <p>
                {f.start} → {f.race} · {f.weeks} weeks
              </p>
              <p>
                Weekly mileage {f.base} → {f.peak} mi
                <br />
                Long runs {f.long} → {f.target} mi
              </p>
              <p>
                {running.join(", ")}
                <br />
                {long} long runs · Speed workouts · {prefs}
                <br />
                {f.taper}-week taper
              </p>
              <div className="note">
                We’ll prioritize sustainable progression. Your scheduled peaks
                may be lower than your goals. Review them on your dashboard.
              </div>
            </>
          )}
        </section>
        {error && <p role="alert">{error}</p>}
        <div className="between">
          {step > 0 && (
            <button
              disabled={busy}
              type="button"
              onClick={() => {
                set(step - 1);
                fail("");
              }}
            >
              Back
            </button>
          )}
          <button className="primary ml-auto" disabled={busy}>
            {busy ? "Building…" : step === 4 ? "Generate plan" : "Continue"}
            {step === 4 ? <Tick /> : <ArrowRight />}
          </button>
        </div>
        <p className="fine">
          Local single-user planner · No account or sign-in
        </p>
      </form>
    </main>
  );
}
