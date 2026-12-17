from dataclasses import replace
from datetime import date
from decimal import Decimal
import unittest

from checkins import CheckIn
from long_run_planner import CompletedSession, InfeasibleSchedule
from plan_validation import validate_plan
from training_adjustments import propose_adjustment
from training_plan import generate_training_plan
from training_profiles import RunnerProfile
from validation import DAYS


def profile(**changes):
    runner = RunnerProfile(experience="intermediate", weeks=16, starting_mileage=35,
        desired_peak_mileage=55, current_long_run=10, desired_peak_long_run=20,
        running_days=DAYS, long_run_day="Sunday", race_day="Sunday",
        automatic_speed_workouts=True, goal_minutes_total=210)
    return replace(runner, **changes)


def generate(taper=3, **changes):
    return generate_training_plan(profile(**changes), start_date=date(2026, 1, 5), taper_weeks=taper)


def check(plan, number, **changes):
    week = plan.weeks[number-1]
    weekly = float(week.training_miles)
    long_run = float(week.long_run_miles) if week.long_run_miles else None
    return replace(CheckIn(week=number, actual_mileage=weekly, planned_mileage=weekly,
                           planned_long_run=long_run, actual_long_run=long_run), **changes)


class IntegrationTests(unittest.TestCase):
    def test_examples(self):
        for level, start, peak, current, goal, scheduled, count, duration in (
            ("beginner", 20, 40, 6, 16, 13.1, 4, 18), ("intermediate", 35, 55, 10, 20, 20, 5, 16),
            ("advanced", 50, 65, 16, 22, 22, 6, 16)):
            plan = generate(experience=level, starting_mileage=start, desired_peak_mileage=peak,
                            current_long_run=current, desired_peak_long_run=goal,
                            running_days=DAYS[-count:], weeks=duration)
            self.assertEqual((plan.weekly_goal.scheduled, plan.long_run_goal.scheduled), (peak, scheduled))
            self.assertEqual(plan.weeks[-1].race_miles, Decimal("26.2"))
            self.assertTrue(all(w.feasible for w in plan.weeks))

    def test_short_fractional_maintenance(self):
        for t in (2, 3):
            for weeks in (4, 12):
                plan = generate(t, weeks=weeks, starting_mileage=35.75, desired_peak_mileage=35.75)
                self.assertEqual(plan.weeks[0].training_miles, Decimal("35.7"))
                self.assertEqual(plan.weekly_goal.scheduled is None, weeks == 4)

    def test_unreachable_and_missing_history(self):
        plan = generate(desired_peak_mileage=120)
        self.assertFalse(plan.weekly_goal.achievable)
        self.assertTrue(any("no recent" in w.message for w in plan.warnings))
        self.assertFalse(plan.history)

    def test_infeasible(self):
        with self.assertRaises(InfeasibleSchedule):
            generate(running_days=["Sunday"])
        plan = generate(long_run_day="Saturday", race_day="Monday")
        self.assertTrue(plan.conflicts)
        self.assertEqual(plan.weeks[-1].training_miles, 0)

    def test_invalid_shape_and_inputs(self):
        plan = generate()
        with self.assertRaises(InfeasibleSchedule):
            validate_plan(replace(plan, weeks=plan.weeks[1:]))
        with self.assertRaises(ValueError):
            generate(starting_mileage=-1)


class AdjustmentTests(unittest.TestCase):
    def setUp(self):
        self.plan = generate()

    def test_success_extra_and_rejection(self):
        for actual in (35, 40):
            proposal = propose_adjustment(self.plan, (check(self.plan, 1, actual_mileage=actual),))
            self.assertIs(proposal.decide(False), self.plan)
            self.assertEqual(proposal.decide(True).weekly_goal.scheduled, 55)
            self.assertFalse(proposal.changes)

    def test_shortfall_and_missed_run(self):
        proposal = propose_adjustment(self.plan, (check(self.plan, 1, actual_mileage=28, actual_long_run=0),))
        updated = proposal.proposed
        self.assertEqual(updated.weeks[0], self.plan.weeks[0])
        self.assertLessEqual(updated.weeks[1].training_miles, Decimal("29.6"))
        self.assertLessEqual(updated.weeks[1].long_run_miles, 10)
        self.assertLess(updated.weekly_goal.scheduled, 55)
        self.assertTrue(proposal.changes)

    def test_missed_long_run_only(self):
        updated = propose_adjustment(self.plan, (check(self.plan, 1, actual_long_run=0),)).proposed
        self.assertEqual(updated.weekly_goal.scheduled, 55)
        self.assertLess(updated.long_run_goal.scheduled, 20)

    def test_fatigue(self):
        for changes in (dict(effort="difficult"), dict(fatigue="high")):
            updated = propose_adjustment(self.plan, (check(self.plan, 1, **changes),)).proposed
            self.assertEqual(updated.weeks[1].training_miles, 35)
            self.assertTrue(all(not d.quality for d in updated.weeks[1].days))

    def test_recovery(self):
        prior = tuple(check(self.plan, n) for n in range(1, 4))
        for successful in (True, False):
            reports = prior + (check(self.plan, 4, recovery_successful=successful),)
            updated = propose_adjustment(self.plan, reports).proposed
            self.assertEqual(updated.weeks[4].training_miles > updated.weeks[3].training_miles, successful)

    def test_review_and_resume(self):
        for health in ("illness", "injury"):
            reports = (check(self.plan, 1, health=health),)
            paused = propose_adjustment(self.plan, reports).proposed
            self.assertTrue(paused.requires_review)
            healthy = check(paused, 2, resume_after_review=True)
            resumed = propose_adjustment(paused, reports + (healthy,)).proposed
            self.assertFalse(resumed.requires_review)
            self.assertEqual(resumed.history, reports + (healthy,))

    def test_missing_is_not_zero(self):
        report = check(self.plan, 3, sessions=(CompletedSession(date(2026, 1, 19), 5),))
        updated = propose_adjustment(self.plan, (report,)).proposed
        self.assertEqual(updated.weeks[:3], self.plan.weeks[:3])
        self.assertEqual(updated.history, (report,))
        self.assertTrue(any(n.code == "missing" for n in updated.warnings))
        zero = check(self.plan, 1, actual_mileage=0, actual_long_run=0)
        self.assertTrue(propose_adjustment(self.plan, (zero,)).proposed.requires_review)

    def test_duplicates_out_of_order_invalid_dates(self):
        one, two = check(self.plan, 1), check(self.plan, 2)
        for reports in ((one, one), (two, one), (replace(one, planned_mileage=40),),
                        (replace(one, sessions=(CompletedSession(date(2025, 1, 1), 2),)),)):
            with self.assertRaises(ValueError):
                propose_adjustment(self.plan, reports)

    def test_zero_training_pause_can_resume_with_updated_baseline(self):
        first = check(self.plan, 1, actual_mileage=0, actual_long_run=0, health="illness")
        paused = propose_adjustment(self.plan, (first,)).proposed
        recovery = check(paused, 2, actual_mileage=25, actual_long_run=7, resume_after_review=True)
        resumed = propose_adjustment(paused, (first, recovery)).proposed
        self.assertFalse(resumed.requires_review)
        self.assertEqual(resumed.weeks[:2], paused.weeks[:2])
        self.assertLessEqual(resumed.weeks[2].training_miles, Decimal("26.5"))

    def test_taper_shortfall_limits_remaining_taper(self):
        report = check(self.plan, 14, actual_mileage=25, actual_long_run=6)
        updated = propose_adjustment(self.plan, (report,)).proposed
        self.assertEqual(updated.weeks[14].training_miles, 25)
        self.assertEqual(updated.weeks[14].long_run_miles, 6)

    def test_successful_recovery_does_not_compound_rounding_errors(self):
        reports = tuple(check(self.plan, n) for n in range(1, 5))
        self.assertFalse(propose_adjustment(self.plan, reports).changes)

    def test_requested_recovery_reduction(self):
        reports = tuple(check(self.plan, i) for i in (1, 2)) + (check(self.plan, 3, recovery_reduction=0.25),)
        plan = propose_adjustment(self.plan, reports).proposed
        self.assertEqual(plan.weeks[3].training_miles, Decimal("29.0"))
        self.assertEqual(plan.weeks[3].long_run_miles, Decimal("8.8"))
        with self.assertRaises(ValueError):
            propose_adjustment(self.plan, (check(self.plan, 1, recovery_reduction=0.2),))
