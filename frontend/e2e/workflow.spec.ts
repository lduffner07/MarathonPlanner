import { test, expect } from "@playwright/test";
import { spawn, execFileSync } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
test("loading, API failure and retry", async ({ page }) => {
  let respond!: () => void;
  const gate = new Promise<void>((r) => (respond = r));
  await page.route("**/api/v1/plans", async (route) => {
    await gate;
    await route.fulfill({
      status: 500,
      json: { message: "Storage unavailable" },
    });
  });
  await page.goto("/");
  await expect(page.getByText("Loading training plans…")).toBeVisible();
  respond();
  await expect(page.getByRole("alert")).toContainText("Storage unavailable");
  await page.route("**/api/v1/plans", (r) => r.fulfill({ json: [] }));
  await page.getByText("Retry").click();
  await expect(page.getByLabel("Display name")).toBeVisible();
});
for (const daily of [false, true])
  test(
    daily
      ? "daily log, calendar, snapshots and restored adjustment"
      : "personalized training, revisions, restart and responsive plan selection",
    async ({ page }) => {
      if (
        await fetch("http://127.0.0.1:8198/health")
          .then(() => true)
          .catch(() => false)
      )
        throw Error("Test port 8198 is already in use");
      const folder = mkdtempSync(join(tmpdir(), "extramile-"));
      const options = {
        cwd: "..",
        env: {
          ...process.env,
          DATABASE_URL: "sqlite:///" + folder + "/test.sqlite3",
        },
      };
      const python = ".venv/bin/python";
      const start = () =>
        spawn(
          python,
          [
            "-m",
            "uvicorn",
            "backend.main:app",
            "--port",
            "8198",
            "--host",
            "127.0.0.1",
          ],
          { ...options, stdio: "inherit" },
        );
      execFileSync(python, ["-m", "alembic", "upgrade", "head"], options);
      let server = start();
      async function ready() {
        await expect
          .poll(async () => {
            if (server.exitCode !== null) return false;
            return fetch("http://127.0.0.1:8198/health")
              .then((r) => r.ok)
              .catch(() => false);
          })
          .toBe(true);
      }
      async function stop() {
        if (server.exitCode === null && server.kill())
          await once(server, "exit");
      }
      try {
        await ready();
        const errors: string[] = [];
        page.on("pageerror", (e) => errors.push(e.message));
        const button = (name: string) =>
          page.getByRole("button", { name, exact: true }).click();
        const fill = (label: string, value: string) =>
          page.getByLabel(label, { exact: true }).fill(value);
        const visit = (name: string) =>
          page.getByRole("navigation").getByText(name, { exact: true }).click();
        async function onboard(name: string) {
          await fill("Display name", "Lindsey");
          await button("Continue");
          await fill("Race name", name);
          await fill("Race date", "2027-04-25");
          await button("Continue");
          await fill("Current weekly miles", "35");
          await fill("Desired peak weekly miles", "30");
          await fill("Current long run", "10");
          await fill("Desired peak long run", "20");
          await button("Continue");
          await expect(page.getByRole("alert")).toContainText("Peak distances");
          await fill("Desired peak weekly miles", "55");
          await button("Continue");
          await button("Continue");
          await button("Generate plan");
          await expect(page.getByRole("heading", { name })).toBeVisible();
        }
        await page.clock.setFixedTime(new Date("2027-02-02T13:00:00Z"));
        await page.goto("/");
        await onboard("Boston 2027");
        if (daily) {
          const save = async (miles: string) => {
            await fill("Distance (mi)", miles);
            await button("Save workout");
            await expect(page.getByRole("dialog")).toHaveCount(0);
            await expect(
              page.getByText(/Workout logged|Workout updated/).first(),
            ).toBeVisible();
          };
          await button("Log Workout");
          await fill("Distance (mi)", "4");
          await fill("Minutes", "32");
          await expect(page.getByText("Average pace · 8:00 /mi")).toBeVisible();
          await save("4");
          await expect(
            page.getByText("4 / 40.7", { exact: true }),
          ).toBeVisible();
          await visit("Plan");
          await page.getByText(/Tue 02/).click();
          await expect(page.getByText(/Partial · 4 mi actual/)).toBeVisible();
          await page.getByText(/Wed 03/).click();
          await button("Skip workout");
          await expect(
            page.getByText("Skipped", { exact: true }),
          ).toBeVisible();
          await button("Undo skip");
          await expect(page.getByText("Skipped", { exact: true })).toHaveCount(
            0,
          );
          await page.getByText(/Wed 03/).click();
          await button("Log Workout");
          await save("4");
          await expect(page.getByText("Completed · 8 mi actual")).toBeVisible();
          await page.setViewportSize({ width: 390, height: 844 });
          await visit("Activity");
          await expect(
            page.getByRole("heading", { name: "Running log" }),
          ).toBeVisible();
          await button("Log Workout");
          await fill("Activity date", "2027-02-01");
          if (process.env.CAPTURE)
            await page.screenshot({ path: "../docs/log.png" });
          await save("6");
          await page.getByText("Easy · 6 mi", { exact: true }).click();
          await button("Edit");
          await save("7");
          await expect(page.getByText("Easy · 7 mi")).toBeVisible();
          page.once("dialog", (d) => d.accept());
          await button("Delete");
          await expect(page.getByText("Easy · 7 mi")).toHaveCount(0);
          await page.getByLabel("Training week").selectOption("5");
          await expect(page.getByLabel("Actual weekly miles")).toHaveValue("8");
          await expect(page.getByLabel("Actual long run")).toHaveValue("4");
          await page.getByLabel("Include missing training").check();
          await fill("Actual weekly miles", "14");
          await fill("Actual long run", "6");
          await page.getByLabel(/I reviewed/).check();
          await button("Save check-in");
          await expect(page.getByText(/Week 5 saved/)).toBeVisible();
          await button("Generate adjustment");
          await expect(page.getByText("Accept adjustment")).toBeVisible();
          await page.reload();
          await button("Accept adjustment");
          await expect(page.getByText(/Adjustment accepted/)).toBeVisible();
          await expect(
            page.getByText("14 / 40.7", { exact: true }),
          ).toBeVisible();
          await visit("Activity");
          await expect(
            page.getByRole("heading", { name: "Running log" }),
          ).toBeVisible();
          await page.getByText("Tempo · 4 mi").first().click();
          await expect(page.getByText(/Closed week/).first()).toBeVisible();
          expect(errors).toEqual([]);
          return;
        }
        await visit("Plan");
        await button("Next week");
        await expect(page.getByLabel("Training week")).toHaveValue("6");
        await visit("Activity");
        await expect(
          page.getByRole("heading", { name: "Weekly check-in" }),
        ).toBeVisible();
        await expect(page.getByLabel(/Next recovery cut/)).toHaveCount(0);
        await page.getByLabel("Training week").selectOption("3");
        await expect(page.getByLabel(/Next recovery cut/)).toBeVisible();
        await page.getByLabel("Training week").selectOption("16");
        await expect(page.getByLabel("Actual long run")).toHaveCount(0);
        await page.getByLabel("Training week").selectOption("1");
        await fill("Actual weekly miles", "30");
        await fill("Actual long run", "8");
        await button("+ Add completed session");
        await fill("Date", "2027-01-10");
        await fill("Miles", "8");
        await button("Save check-in");
        await expect(page.getByText("Week 1 · 30 / 35 mi")).toBeVisible();
        await button("Generate adjustment");
        await button("Reject");
        await expect(
          page.getByText("Revision 1", { exact: true }),
        ).toBeVisible();
        await visit("Activity");
        await expect(
          page.getByRole("heading", { name: "Weekly check-in" }),
        ).toBeVisible();
        await button("Generate adjustment");
        await button("Accept adjustment");
        await expect(
          page.getByText("Revision 2", { exact: true }),
        ).toBeVisible();
        await visit("Insights");
        await expect(page.getByText(/Revision 2 ·/)).toBeVisible();
        await page.reload();
        await expect(page.getByText(/Revision 2 ·/)).toBeVisible();
        await stop();
        server = start();
        await ready();
        await page.goto("/");
        await expect(
          page.getByText("Revision 2", { exact: true }),
        ).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        await page.waitForTimeout(400);
        const shot = async (name: string) => {
          if (process.env.CAPTURE)
            await page.screenshot({ path: "../docs/" + name + ".png" });
        };
        await shot("dashboard");
        await page.setViewportSize({ width: 390, height: 844 });
        await shot("mobile");
        const fits = async () =>
          expect(
            await page.evaluate(() => document.documentElement.scrollWidth),
          ).toBeLessThanOrEqual(390);
        await fits();
        await expect(page.getByRole("navigation")).toHaveCSS(
          "position",
          "fixed",
        );
        for (const name of ["Plan", "Insights", "Activity", "Profile"]) {
          await visit(name);
          await fits();
        }
        await page.getByText("+ New plan").click();
        await onboard("Second marathon");
        await visit("Profile");
        await page.getByRole("button", { name: /^Boston 2027/ }).click();
        await page.getByRole("heading", { name: "Boston 2027" }).waitFor();
        await page.reload();
        await expect(
          page.getByRole("heading", { name: "Boston 2027" }),
        ).toBeVisible();
        await visit("Activity");
        await expect(
          page.getByRole("heading", { name: "Weekly check-in" }),
        ).toBeVisible();
        await fill("Actual weekly miles", "26");
        await fill("Actual long run", "6");
        await button("Save check-in");
        await expect(page.getByText(/Week 2 saved/)).toBeVisible();
        await button("Generate adjustment");
        await expect(
          page.getByRole("heading", { name: "Review adjustment" }),
        ).toBeVisible();
        await fits();
        const id = await page.evaluate(() =>
          localStorage.getItem("extramile.plan"),
        );
        const later = await page.request.post(
          "/api/v1/plans/" + id + "/checkins",
          {
            data: { week: 3, actual_mileage: 29, actual_long_run: 8 },
          },
        );
        expect(later.status()).toBe(201);
        await button("Accept adjustment");
        await expect(page.getByRole("alert")).toContainText("Stale adjustment");
        await page.getByText("Refresh training log").click();
        await expect(page.getByText(/Week 3 · 29/)).toBeVisible();
        await visit("Profile");
        page.once("dialog", (d) => d.accept());
        await button("Delete Second marathon");
        await expect(page.getByText("Plan deleted.")).toBeVisible();
        expect(errors).toEqual([]);
      } finally {
        await stop();
        rmSync(folder, { recursive: true, force: true });
      }
    },
  );
