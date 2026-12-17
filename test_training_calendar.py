"""Calendar tests intentionally make no assumptions about weekly mileage."""

from dataclasses import replace
import unittest

from training_calendar import WeekType, generate_training_calendar
from training_profiles import RunnerProfile


class TrainingCalendarTests(unittest.TestCase):
    def setUp(self):
        self.profile = RunnerProfile(
            experience="beginner", starting_mileage=20, desired_peak_mileage=40,
            current_long_run=6, desired_peak_long_run=16, weeks=18,
            running_days=["Tuesday", "Thursday", "Sunday"],
            long_run_day="Sunday", speed_workout_days=["Tuesday"],
            race_day="Saturday", goal_minutes_total=240,
        )

    def calendar(self, weeks, taper):
        return generate_training_calendar(replace(self.profile, weeks=weeks), taper_weeks=taper)

    def test_day_lists_are_stored_as_immutable_tuples(self):
        self.assertIsInstance(self.profile.running_days, tuple)
        self.assertIsInstance(self.profile.speed_workout_days, tuple)
        self.assertEqual(self.profile.running_days, ("Tuesday", "Thursday", "Sunday"))
        self.assertEqual(self.profile.speed_workout_days, ("Tuesday",))

    def test_three_builds_then_recovery_repeat_until_peak(self):
        phases = [w.week_type for w in self.calendar(18, 3)]
        cycle = [WeekType.BUILD] * 3 + [WeekType.RECOVERY]
        self.assertEqual(phases[:12], cycle * 3)
        self.assertEqual(phases[12:], [
            WeekType.BUILD, WeekType.BUILD, WeekType.PEAK,
            WeekType.TAPER, WeekType.TAPER, WeekType.RACE,
        ])

    def test_taper_includes_race_and_supersedes_recovery(self):
        for taper in (2, 3):
            with self.subTest(taper=taper):
                phases = [w.week_type for w in self.calendar(16, taper)]
                self.assertEqual(phases[-taper-1:], [WeekType.PEAK] +
                                 [WeekType.TAPER] * (taper - 1) + [WeekType.RACE])
        self.assertEqual(self.calendar(17, 2)[15].week_type, WeekType.TAPER)

    def test_conflicting_recovery_moves_one_week_earlier(self):
        phases = [w.week_type for w in self.calendar(15, 3)]
        self.assertEqual(phases[10:12], [WeekType.RECOVERY, WeekType.PEAK])
        phases = [w.week_type for w in self.calendar(18, 2)]
        self.assertEqual(phases[14:16], [WeekType.RECOVERY, WeekType.PEAK])

    def test_four_week_calendar_never_forces_peak(self):
        self.assertEqual([w.week_type for w in self.calendar(4, 3)],
                         [WeekType.BUILD, WeekType.TAPER, WeekType.TAPER, WeekType.RACE])
        self.assertEqual([w.week_type for w in self.calendar(4, 2)],
                         [WeekType.BUILD, WeekType.BUILD, WeekType.TAPER, WeekType.RACE])

    def test_peak_requires_room_after_a_full_cycle(self):
        for taper in (2, 3):
            with self.subTest(taper=taper):
                self.assertNotIn(WeekType.PEAK, [w.week_type for w in self.calendar(4 + taper, taper)])
                self.assertEqual(self.calendar(5 + taper, taper)[4].week_type, WeekType.PEAK)

    def test_numbering_peak_count_and_single_final_race(self):
        for duration in range(4, 53):
            for taper in (2, 3):
                with self.subTest(duration=duration, taper=taper):
                    weeks = self.calendar(duration, taper)
                    self.assertEqual([w.week for w in weeks], list(range(1, duration + 1)))
                    self.assertEqual([w.week for w in weeks if w.week_type == WeekType.RACE], [duration])
                    self.assertEqual([w.race_day for w in weeks], [None] * (duration - 1) + ["Saturday"])
                    peaks = [w for w in weeks if w.week_type == WeekType.PEAK]
                    self.assertEqual(len(peaks), 1 if duration >= taper + 5 else 0)

    def test_loading_streaks_recoveries_and_peak_placement(self):
        for duration in range(4, 53):
            for taper in (2, 3):
                with self.subTest(duration=duration, taper=taper):
                    weeks = self.calendar(duration, taper)
                    end = duration - taper
                    phases = [w.week_type for w in weeks]
                    self.assertEqual(phases[end:], [WeekType.TAPER] * (taper - 1) + [WeekType.RACE])
                    peaks = [w.week for w in weeks if w.week_type == WeekType.PEAK]
                    self.assertEqual(peaks, [end] if end >= 5 else [])
                    recoveries = [w.week for w in weeks if w.week_type == WeekType.RECOVERY]
                    self.assertEqual(len(recoveries), end // 4)
                    for index, week in enumerate(recoveries, start=1):
                        scheduled = 4 * index
                        expected = scheduled - 1 if scheduled in peaks else scheduled
                        self.assertEqual(week, expected)

                    streak = 0
                    for phase in phases[:end]:
                        if phase == WeekType.RECOVERY:
                            streak = 0
                        else:
                            self.assertIn(phase, (WeekType.BUILD, WeekType.PEAK))
                            streak += 1
                            self.assertLessEqual(streak, 3)

    def test_experience_does_not_override_selected_taper(self):
        advanced = replace(self.profile, experience="advanced")
        self.assertEqual(generate_training_calendar(advanced, taper_weeks=3), self.calendar(18, 3))

    def test_invalid_taper_lengths_and_types(self):
        for value, error in ((1, ValueError), (4, ValueError), (True, TypeError),
                             ("3", TypeError), (2.0, TypeError)):
            with self.subTest(value=value), self.assertRaises(error):
                self.calendar(16, value)
