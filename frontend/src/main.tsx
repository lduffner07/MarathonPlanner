import { LogProvider } from "./Log";
import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Routes,
  Route,
  NavLink,
  Link,
  Navigate,
  useNavigate,
  useLocation,
} from "react-router-dom";
import {
  House,
  CalendarDays,
  Activity as Pulse,
  ChartNoAxesColumn,
  UserRound,
  Plus,
  Trash2,
} from "lucide-react";
import {
  api,
  race,
  time,
  type Plan,
  type Proposal,
  type Summary,
} from "./data";
import Onboard, { Logo } from "./Onboard";
import { Insights } from "./Insights";
import { Home, Calendar, Goals } from "./Training";
import { Activity, Review } from "./Activity";
import "@fontsource-variable/inter";
import "@fontsource/barlow-condensed/700.css";
import "./style.css";
const links = [
  ["/", "Home", House],
  ["/plan", "Plan", CalendarDays],
  ["/activity", "Activity", Pulse],
  ["/insights", "Insights", ChartNoAxesColumn],
  ["/profile", "Profile", UserRound],
] as const;
const storage = "extramile.plan";
function App() {
  const [plans, list] = useState<Summary[]>([]),
    [p, set] = useState<Plan>(),
    [a, proposal] = useState<Proposal>(),
    [error, fail] = useState(""),
    [busy, wait] = useState(true),
    [message, notify] = useState("");
  const nav = useNavigate(),
    { pathname, hash } = useLocation();
  function store(plan: Plan) {
    localStorage.setItem(storage, plan.plan_id);
    set(plan);
    proposal(plan.pending?.[0]);
    list((prev) => [plan, ...prev.filter((s) => s.plan_id !== plan.plan_id)]);
  }
  async function load() {
    wait(true);
    fail("");
    try {
      const all = await api.list();
      list(all);
      const selected =
        all.find((s) => s.plan_id === localStorage.getItem(storage)) || all[0];
      if (selected) store(await api.load(selected.plan_id));
      else {
        set(undefined);
        localStorage.removeItem(storage);
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    void load();
  }, []);
  useEffect(() => {
    if (hash === "#checkin")
      document.getElementById("checkin")?.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [pathname, hash, busy]);
  useEffect(() => {
    if (message) window.scrollTo(0, 0);
  }, [message]);
  useEffect(() => {
    if (message) {
      const id = setTimeout(() => notify(""), 6500);
      return () => clearTimeout(id);
    }
  }, [message]);
  function finish(plan: Plan, msg: string) {
    store(plan);
    notify(msg);
    nav("/");
  }
  async function choose(s: Summary, remove = false) {
    if (
      remove &&
      !window.confirm(
        "Permanently delete " +
          (s.race_name || s.start_date) +
          " and all its check-ins and revisions?",
      )
    )
      return;
    wait(true);
    try {
      if (remove) {
        await api.remove(s.plan_id);
        await load();
        notify("Plan deleted.");
      } else finish(await api.load(s.plan_id), "Plan selected.");
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  if (busy || error)
    return (
      <main className="center">
        <Logo />
        {error ? (
          <>
            <p role="alert">{error}</p>
            <button onClick={load}>Retry</button>
          </>
        ) : (
          <p role="status">Loading training plans…</p>
        )}
      </main>
    );
  if (!p || pathname === "/new")
    return (
      <Onboard
        existing={!!p}
        save={(plan) =>
          finish(
            plan,
            "Plan created. Review your scheduled peaks and coaching notes.",
          )
        }
      />
    );
  const f = p.profile;
  return (
    <div className="shell">
      <aside>
        <Logo />
        <nav aria-label="Main">
          {links.map(([path, name, Icon]) => (
            <NavLink key={path} to={path}>
              <Icon />
              {name}
            </NavLink>
          ))}
        </nav>
        <Link className="person" to="/profile">
          <b>{p.display_name?.[0] || "R"}</b>
          <div>
            {p.display_name || "Runner"}
            <p>{f.experience}</p>
          </div>
        </Link>
      </aside>
      <main key={p.plan_id}>
        <div className="top">
          <Logo />
          <span>Revision {p.revision}</span>
          <Link className="primary" to="/activity#checkin">
            <Plus /> Check-in
          </Link>
        </div>
        {message && (
          <p className="note" role="status">
            {message}
          </p>
        )}
        <LogProvider plan={p} refresh={store}>
          <Routes>
            <Route path="/" element={<Home p={p} />} />
            <Route path="/plan" element={<Calendar p={p} />} />
            <Route
              path="/activity"
              element={
                <>
                  {a && <Link to="/review">Return to proposal →</Link>}
                  <Activity
                    p={p}
                    review={(v) => {
                      proposal(v);
                      nav("/review");
                    }}
                    refresh={(v, msg) => {
                      store(v);
                      notify(msg);
                    }}
                  />
                </>
              }
            />
            <Route
              path="/review"
              element={
                a ? (
                  <Review
                    a={a}
                    done={(v, msg) => finish({ ...v, log: p.log }, msg)}
                  />
                ) : (
                  <Link to="/activity">
                    No current proposal. Return to Activity →
                  </Link>
                )
              }
            />
            <Route path="/insights" element={<Insights p={p} />} />
            <Route
              path="/profile"
              element={
                <>
                  <h1>Profile</h1>
                  <p>
                    Local single-user app · No account protection. Create a new
                    plan to change preferences.
                  </p>
                  <div className="pair">
                    <article>
                      <small>{p.experience}</small>
                      <h2>{p.display_name || "Runner"}</h2>
                      <p>{p.motivation}</p>
                      <b>
                        {p.race_name} · {race(p)} · {time(f.goal_minutes_total)}
                      </b>
                      <p>{p.race_location}</p>
                      <p>
                        {p.duration_weeks} weeks from {p.start_date} ·{" "}
                        {p.taper_weeks}-week taper
                      </p>
                      <p>
                        {f.running_days.join(", ")} · {f.long_run_day} long run
                      </p>
                      <p>
                        Speed workouts ·{" "}
                        {f.automatic_speed_workouts
                          ? "Automatic"
                          : f.speed_workout_days?.join(", ") || "Disabled"}
                      </p>
                      <p>
                        Starting mileage {f.starting_mileage} · Long run{" "}
                        {f.current_long_run} mi
                      </p>
                    </article>
                    <Goals p={p} />
                  </div>
                  <article>
                    <div className="between">
                      <h2>Saved plans</h2>
                      <Link to="/new">+ New plan</Link>
                    </div>
                    {plans.map((s) => (
                      <div className="between" key={s.plan_id}>
                        <button
                          disabled={s.plan_id === p.plan_id}
                          onClick={() => choose(s)}
                        >
                          {s.race_name || "Marathon"} · {s.start_date} ·{" "}
                          {s.display_name || s.experience}{" "}
                          {s.plan_id === p.plan_id ? "(active)" : ""}
                        </button>
                        <button
                          aria-label={"Delete " + (s.race_name || s.start_date)}
                          onClick={() => choose(s, true)}
                        >
                          <Trash2 />
                        </button>
                      </div>
                    ))}
                  </article>
                </>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </LogProvider>
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
);
