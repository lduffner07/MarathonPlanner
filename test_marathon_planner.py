"""Check the training engine against the original planner behavior."""

import unittest

import training_engine as planner


class WeeklyPlanTests(unittest.TestCase):
    def setUp(self):
        # Each test starts with a fresh 16-week plan.
        self.plan = planner.calculate_weekly_plan(30, 50, 16)

    def test_weekly_progression(self):
        self.assertEqual([w["week"] for w in self.plan], list(range(1, 17)))
        self.assertEqual(
            [w["mileage"] for w in self.plan[:12]],
            [30, 32, 34, 30, 33, 36, 39, 35, 38, 41, 45, 49],
        )
        down_weeks = [w["week"] for w in self.plan if w["label"] == "Down Week"]
        self.assertEqual(down_weeks, [4, 8])

    def test_peak_taper_and_race_weeks(self):
        self.assertEqual(
            self.plan[12:],
            [
                {"week": 13, "label": "Peak Week", "mileage": 50, "long_run": 20},
                {"week": 14, "label": "Taper Week 1", "mileage": 42, "long_run": 10},
                {"week": 15, "label": "Taper Week 2", "mileage": 37, "long_run": 7},
                {"week": 16, "label": "Race Week", "mileage": 25, "long_run": None},
            ],
        )

    def test_long_run_cap(self):
        plan = planner.calculate_weekly_plan(40, 70, 16)
        self.assertEqual(max(w["long_run"] for w in plan[:-1]), 22)

    def test_overrides_change_only_selected_mileage(self):
        actual = planner.build_current_plan(30, 50, 16, {2: 31, 5: 32})
        # Week numbers start at 1, but list indexes start at 0.
        self.plan[1]["mileage"] = 31
        self.plan[4]["mileage"] = 32
        self.assertEqual(actual, self.plan)


class DailyMileageTests(unittest.TestCase):
    def test_rest_day_long_run_and_remainder(self):
        week = {"mileage": 30, "long_run": 9}
        daily = planner.allocate_daily_mileage(week, planner.DAYS, "Monday", "Sunday")
        # The first of five remaining days gets the extra mile.
        self.assertEqual(daily, {
            "Monday": 0, "Tuesday": 5, "Wednesday": 4, "Thursday": 4,
            "Friday": 4, "Saturday": 4, "Sunday": 9,
        })
        self.assertEqual(sum(daily.values()), 30)

    def test_race_week_without_long_run(self):
        week = {"mileage": 25, "long_run": None}
        daily = planner.allocate_daily_mileage(week, planner.DAYS, "Monday", "Sunday")
        self.assertEqual(daily["Monday"], 0)
        self.assertEqual(daily["Tuesday"], 5)
        self.assertEqual(daily["Sunday"], 4)
        self.assertEqual(sum(daily.values()), 25)


class PaceTests(unittest.TestCase):
    def test_three_hour_marathon(self):
        self.assertAlmostEqual(planner.calculate_marathon_pace(180), 6.8702290076)

    def test_three_and_a_half_hour_marathon(self):
        self.assertAlmostEqual(planner.calculate_marathon_pace(210), 8.0152671756)

    def test_four_hour_marathon(self):
        self.assertAlmostEqual(planner.calculate_marathon_pace(240), 9.1603053435)

    def test_four_hours_twenty_two_minutes_is_ten_minute_pace(self):
        self.assertEqual(planner.calculate_marathon_pace(262), 10.0)

    def test_format_pace(self):
        self.assertEqual(planner.format_pace(8.5), "8:30")
        self.assertEqual(planner.format_pace(8.05), "8:03")

    def test_seconds_round_up_to_next_minute(self):
        self.assertEqual(planner.format_pace(7.999), "8:00")

    def test_workout_paces(self):
        expected = {
            "Marathon": "8:00 / mile",
            "Recovery": "9:51 - 10:09 / mile",
            "Easy": "9:30 - 9:45 / mile",
            "Long Run": "9:00 - 9:18 / mile",
            "Tempo": "7:39 - 7:42 / mile",
            "Interval": "6:57 - 7:03 / mile",
        }
        for workout, pace in expected.items():
            with self.subTest(workout=workout):
                self.assertEqual(planner.workout_pace(workout, 8.0), pace)


class DailyPlanTests(unittest.TestCase):
    def test_full_week_and_workout_details(self):
        week = planner.calculate_weekly_plan(30, 50, 16)[0]
        days = planner.generate_daily_plan(week, "Monday", "Sunday", 8.0)
        self.assertEqual([d["day"] for d in days], planner.DAYS)
        self.assertEqual([d["mileage"] for d in days], [0, 5, 4, 4, 4, 4, 9])
        self.assertEqual(
            [d["workout"] for d in days],
            ["Rest", "Tempo", "Easy", "Interval", "Easy", "Easy", "Long Run"],
        )
        self.assertIsNone(days[0]["details"])
        self.assertEqual(days[2]["details"], "4 miles easy at a conversational effort (9:30 - 9:45 / mile)")

    def test_rest_and_long_run_take_priority(self):
        week = planner.calculate_weekly_plan(30, 50, 16)[0]
        days = planner.generate_daily_plan(week, "Thursday", "Tuesday", 8.0)
        self.assertEqual(days[1]["workout"], "Long Run")
        self.assertEqual(days[3]["workout"], "Rest")

    def test_three_mile_threshold(self):
        week = {"week": 2, "label": "Build Week", "mileage": 21, "long_run": 9}
        days = planner.generate_daily_plan(week, "Monday", "Sunday", 8.0)
        self.assertEqual((days[1]["mileage"], days[1]["workout"]), (3, "Tempo"))
        self.assertEqual((days[3]["mileage"], days[3]["workout"]), (2, "Easy"))

    def test_race_week_has_only_easy_runs_and_rest(self):
        week = planner.calculate_weekly_plan(30, 50, 16)[-1]
        days = planner.generate_daily_plan(week, "Monday", "Sunday", 8.0)
        self.assertEqual([d["workout"] for d in days], ["Rest"] + ["Easy"] * 6)


class MileageSuggestionTests(unittest.TestCase):
    def setUp(self):
        self.week = {"label": "Build Week", "mileage": 32, "long_run": 10}

    def test_difficult_week_rounds_reduced_target_down(self):
        target = planner.suggest_next_week_mileage(self.week, 30, "too difficult", 50)
        self.assertEqual(target, 28)

    def test_difficult_week_limits_target_using_actual_mileage(self):
        target = planner.suggest_next_week_mileage(self.week, 17, "too difficult", 50)
        self.assertEqual(target, 19)

    def test_easy_build_week_rounds_increase_up_without_applying_it(self):
        original = self.week.copy()
        target = planner.suggest_next_week_mileage(self.week, 30, "easier than expected", 50)
        self.assertEqual(target, 34)
        self.assertEqual(self.week, original)

    def test_manageable_week_keeps_target(self):
        target = planner.suggest_next_week_mileage(self.week, 27, "manageable", 50)
        self.assertEqual(target, 32)

    def test_increase_stops_at_peak(self):
        target = planner.suggest_next_week_mileage(self.week, 30, "easier than expected", 33)
        self.assertEqual(target, 33)

    def test_reduction_reserves_long_run(self):
        target = planner.suggest_next_week_mileage(self.week, 2, "too difficult", 50)
        self.assertEqual(target, 10)

    def test_easy_effort_only_increases_build_weeks(self):
        plan = planner.calculate_weekly_plan(30, 50, 16)
        for week in plan:
            if week["label"] != "Build Week":
                with self.subTest(week=week["week"]):
                    target = planner.suggest_next_week_mileage(week, 30, "easier than expected", 50)
                    self.assertEqual(target, week["mileage"])

    def test_difficult_effort_can_still_reduce_taper_and_race_targets(self):
        plan = planner.calculate_weekly_plan(30, 50, 16)
        for week, expected in zip(plan[-3:], [10, 7, 0]):
            with self.subTest(week=week["week"]):
                target = planner.suggest_next_week_mileage(week, 0, "too difficult", 50)
                self.assertEqual(target, expected)


class NumericValidationTests(unittest.TestCase):
    def test_weekly_inputs_require_integers(self):
        for index, field in enumerate(("mileage", "peak_mileage", "weeks")):
            for value in (True, False, 50.0, "50", None):
                with self.subTest(field=field, value=value):
                    args = [30, 50, 16]
                    args[index] = value
                    with self.assertRaises(TypeError):
                        planner.calculate_weekly_plan(*args)

    def test_starting_mileage_must_be_positive(self):
        for mileage in (0, -1):
            with self.subTest(mileage=mileage), self.assertRaises(ValueError):
                planner.calculate_weekly_plan(mileage, 50, 16)

    def test_peak_below_start_is_rejected(self):
        with self.assertRaises(ValueError):
            planner.calculate_weekly_plan(30, 29, 16)

    def test_duration_below_four_weeks_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least 4"):
            planner.calculate_weekly_plan(30, 50, 3)

    def test_minimum_mileage_equal_peak_and_four_weeks_are_valid(self):
        plan = planner.calculate_weekly_plan(1, 1, 4)
        self.assertEqual(len(plan), 4)
        self.assertEqual(plan[0]["mileage"], 1)

    def test_goal_time_rejects_booleans_and_non_numbers(self):
        for value in (True, False, "210", None):
            with self.subTest(value=value), self.assertRaises(TypeError):
                planner.calculate_marathon_pace(value)

    def test_goal_time_must_be_positive_and_finite(self):
        for value in (0, -1, float("inf"), float("-inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                planner.calculate_marathon_pace(value)

    def test_fractional_goal_minutes_are_valid(self):
        self.assertAlmostEqual(planner.calculate_marathon_pace(196.5), 7.5)


class WeekValidationTests(unittest.TestCase):
    def setUp(self):
        self.week = {"week": 2, "label": "Build Week", "mileage": 32, "long_run": 10}

    def test_invalid_day_selections(self):
        for rest, long_day, error in (
            ("Funday", "Sunday", ValueError), ("Monday", "Sun", ValueError),
            ("Tuesday", "Tuesday", ValueError), (None, "Sunday", TypeError),
        ):
            with self.subTest(rest=rest, long_day=long_day), self.assertRaises(error):
                planner.generate_daily_plan(self.week, rest, long_day, 8)

    def test_invalid_calendars(self):
        for days in (["Monday", "Sunday"], ["Monday", "Monday", "Sunday"],
                     ["Monday", "Funday", "Sunday"], ["Monday", "Tuesday", "Friday"]):
            with self.subTest(days=days), self.assertRaises(ValueError):
                planner.allocate_daily_mileage(self.week, days, "Monday", "Sunday")

    def test_two_days_suffice_without_long_run(self):
        week = {"mileage": 1, "long_run": None}
        daily = planner.allocate_daily_mileage(week, ["Monday", "Tuesday"], "Monday", "Tuesday")
        self.assertEqual(daily, {"Monday": 0, "Tuesday": 1})

    def test_missing_week_fields(self):
        for field in self.week:
            week = self.week.copy()
            del week[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                planner.generate_daily_plan(week, "Monday", "Sunday", 8)

    def test_invalid_week_values(self):
        for field, value, error in (
            ("week", 0, ValueError), ("week", True, TypeError),
            ("label", "Unknown", ValueError), ("label", 1, TypeError),
            ("mileage", -1, ValueError), ("mileage", 2.5, TypeError),
            ("long_run", -1, ValueError), ("long_run", False, TypeError),
        ):
            week = {**self.week, field: value}
            with self.subTest(field=field, value=value), self.assertRaises(error):
                planner.generate_daily_plan(week, "Monday", "Sunday", 8)

    def test_direct_week_helpers_validate_inputs(self):
        with self.assertRaises(TypeError):
            planner.minimum_weekly_mileage([])
        with self.assertRaises(ValueError):
            planner.workout_details("Easy", {}, 4, 8)

    def test_generated_week_with_long_run_above_total_remains_usable(self):
        week = planner.calculate_weekly_plan(10, 50, 16)[10]
        self.assertEqual((week["mileage"], week["long_run"]), (14, 15))
        days = planner.generate_daily_plan(week, "Monday", "Sunday", 8)
        self.assertEqual(sum(day["mileage"] for day in days), 14)


class OverrideValidationTests(unittest.TestCase):
    def test_invalid_week_numbers(self):
        for number in (-1, 0, 17):
            with self.subTest(number=number), self.assertRaises(ValueError):
                planner.build_current_plan(30, 50, 16, {number: 30})

    def test_invalid_override_types(self):
        for overrides in ([], {True: 30}, {"2": 30}, {1: False}, {1: 25.5}):
            with self.subTest(overrides=overrides), self.assertRaises(TypeError):
                planner.build_current_plan(30, 50, 16, overrides)

    def test_invalid_targets(self):
        for overrides in ({1: 8}, {1: 51}, {16: -1}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                planner.build_current_plan(30, 50, 16, overrides)

    def test_inclusive_limits(self):
        plan = planner.build_current_plan(30, 50, 16, {1: 9, 2: 50, 16: 0})
        self.assertEqual([plan[i]["mileage"] for i in (0, 1, 15)], [9, 50, 0])


class CheckinValidationTests(unittest.TestCase):
    def setUp(self):
        self.week = {"label": "Build Week", "mileage": 32, "long_run": 10}

    def test_invalid_checkin_numbers(self):
        for actual, peak, error in ((-1, 50, ValueError), (20, 0, ValueError),
                                    (True, 50, TypeError), (20, False, TypeError),
                                    (20.5, 50, TypeError)):
            with self.subTest(actual=actual, peak=peak), self.assertRaises(error):
                planner.suggest_next_week_mileage(self.week, actual, "manageable", peak)

    def test_invalid_effort(self):
        for effort, error in (("easy", ValueError), ("", ValueError), (1, TypeError)):
            with self.subTest(effort=effort), self.assertRaises(error):
                planner.suggest_next_week_mileage(self.week, 30, effort, 50)

    def test_incomplete_upcoming_week(self):
        with self.assertRaises(ValueError):
            planner.suggest_next_week_mileage({"mileage": 32}, 30, "manageable", 50)

    def test_zero_and_above_peak_completed_mileage(self):
        for actual in (0, 51):
            with self.subTest(actual=actual):
                self.assertEqual(planner.suggest_next_week_mileage(
                    self.week, actual, "manageable", 50), 32)
