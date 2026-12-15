"""Reusable marathon training calculations and workout prescriptions."""

import math


PACE_OFFSETS = {
    "Marathon": 0,
    "Recovery": (1.85, 2.15),
    "Easy": (1.5, 1.75),
    "Long Run": (1, 1.3),
    "Tempo": (-.35, -.3),
    "Interval": (-1.05, -.95)
}

WORKOUT_BANK = {
    "Easy": [
        "{miles} miles easy at a conversational effort",
        "{miles} miles easy, finishing with 4 x 20-second strides",
        "{miles} relaxed easy miles"
    ],
    "Tempo": {
        "short": [
            "2 x 4 minutes at tempo pace with 2-minute easy jogs",
            "8 minutes continuous at tempo pace",
            "4 x 2 minutes at tempo pace with 1-minute easy jogs"
        ],
        "medium": [
            "3 x 5 minutes at tempo pace with 2-minute easy jogs",
            "2 x 8 minutes at tempo pace with 3-minute easy jogs",
            "15 minutes continuous at tempo pace"
        ],
        "long": [
            "3 x 8 minutes at tempo pace with 2-minute easy jogs",
            "20 minutes continuous at tempo pace",
            "2 x 12 minutes at tempo pace with 3-minute easy jogs"
        ]
    },
    "Interval": {
        "short": [
            "4 x 200m at interval pace with 200m easy jogs",
            "6 x 1 minute at interval pace with 90-second easy jogs",
            "6 x 200m at interval pace with 200m easy jogs"
        ],
        "medium": [
            "6 x 400m at interval pace with 200m easy jogs",
            "4 x 600m at interval pace with 300m easy jogs",
            "8 x 400m at interval pace with 200m easy jogs"
        ],
        "long": [
            "5 x 800m at interval pace with 400m easy jogs",
            "4 x 1km at interval pace with 2-minute easy jogs",
            "6 x 800m at interval pace with 400m easy jogs"
        ]
    },
    "Long Run": [
        "{miles} miles at long-run pace",
        "{miles} miles at an even, conversational effort",
        "{miles} relaxed miles; keep the effort easy throughout"
    ]
}

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _validate_integer(value, name, minimum):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be a whole number.")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")


def _validate_positive_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number.")
    if value <= 0 or not math.isfinite(value):
        raise ValueError(f"{name} must be finite and greater than zero.")


def _validate_choice(value, name, choices):
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string.")
    if value not in choices:
        raise ValueError(f"Invalid {name}: {value!r}.")


def _validate_week(week_info, *required):
    if not isinstance(week_info, dict):
        raise TypeError("Training week must be a dictionary.")
    for field in required:
        if field not in week_info:
            raise ValueError(f"Missing training week field: {field}.")

    if "week" in week_info:
        _validate_integer(week_info["week"], "Week number", 1)
    if "label" in week_info:
        _validate_choice(week_info["label"], "week label", (
            "Starting Mileage", "Build Week", "Down Week", "Peak Week",
            "Taper Week 1", "Taper Week 2", "Race Week",
        ))
    if "mileage" in week_info:
        _validate_integer(week_info["mileage"], "Weekly mileage", 0)
    if week_info.get("long_run") is not None:
        _validate_integer(week_info["long_run"], "Long run", 0)
    # Generated weeks can exceed their total with the long run alone.
    # Enforce that lower bound on overrides, not on existing plans.


def calculate_marathon_pace(goal_minutes_total):
    """Return the unrounded pace in minutes per mile for a goal time in minutes."""
    _validate_positive_number(goal_minutes_total, "Goal time")
    return goal_minutes_total / 26.2


def format_pace(pace):
    minutes = math.floor(pace)
    seconds = round((pace - minutes) * 60)
    if seconds == 60:
        minutes += 1
        seconds = 0
    return f"{minutes}:{seconds:02d}"


def workout_pace(workout, marathon_pace):
    offset = PACE_OFFSETS[workout]
    if isinstance(offset, tuple):
        fast_pace = marathon_pace + offset[0]
        slow_pace = marathon_pace + offset[1]
        return f"{format_pace(fast_pace)} - {format_pace(slow_pace)} / mile"
    return f"{format_pace(marathon_pace + offset)} / mile"


def workout_details(workout, week_info, daily_miles, marathon_pace):
    _validate_week(week_info, "week")
    if workout in ("Tempo", "Interval"):
        if daily_miles < 3:
            return f"{daily_miles:g} miles easy; too short for a quality session"
        warmup_cooldown_miles = 1 if daily_miles >= 5 else .5
        workout_miles = min(3, daily_miles - 2 * warmup_cooldown_miles)
        if workout_miles <= 1:
            level = "short"
        elif workout_miles <= 2:
            level = "medium"
        else:
            level = "long"
        options = WORKOUT_BANK[workout][level]
        prescription = options[(week_info["week"] - 1) % len(options)]
        easy_miles = daily_miles - workout_miles - 2 * warmup_cooldown_miles
        warmup_miles = warmup_cooldown_miles + easy_miles / 2
        cooldown_miles = warmup_cooldown_miles + easy_miles / 2
        details = (
            f"{warmup_miles:g}-mile easy warm-up, "
            f"{workout_miles:g} miles of {workout.lower()} work ({prescription}), "
            f"{cooldown_miles:g}-mile easy cool-down"
        )
        return f"{details}; {daily_miles:g} miles total ({workout_pace(workout, marathon_pace)})"

    options = WORKOUT_BANK[workout]
    details = options[(week_info["week"] - 1) % len(options)]
    details = details.format(miles=daily_miles)
    return f"{details} ({workout_pace(workout, marathon_pace)})"


def calculate_weekly_plan(mileage, peak_mileage, weeks):
    _validate_integer(mileage, "Starting mileage", 1)
    _validate_integer(peak_mileage, "Peak mileage", mileage)
    _validate_integer(weeks, "Training weeks", 4)

    plan = []
    current = mileage
    highest = mileage
    max_long_run = 22
    starting_long_run = min(round(current * .30), max_long_run)
    peak_long_run = max(starting_long_run, min(round(peak_mileage * .40), max_long_run))
    long_run = starting_long_run
    peak_week = weeks - 3

    for week in range(1, weeks + 1):
        if week == weeks - 3:
            current = peak_mileage
            label = "Peak Week"
        elif week == weeks - 2:
            current = math.floor(peak_mileage * .85)
            label = "Taper Week 1"
            long_run = round(peak_long_run * .50)
        elif week == weeks - 1:
            current = math.floor(peak_mileage * .75)
            label = "Taper Week 2"
            long_run = round(current * .18)
        elif week == weeks:
            current = math.floor(peak_mileage * .5)
            label = "Race Week"
            long_run = None
        elif week == 1:
            current = mileage
            label = "Starting Mileage"
        else:
            label = "Build Week"
            remaining_weeks = peak_week - week
            remaining_miles = peak_mileage - current
            needed_increase = remaining_miles / remaining_weeks
            ten_percent_increase = current * .1
            if week % 4 == 0 and week < peak_week - 1:
                label = "Down Week"
                current = math.floor(highest * .9)
            else:
                previous = current
                guided_increase = needed_increase * 1.5
                increase = min(ten_percent_increase, guided_increase)
                current = math.floor(current + increase)
                if week < peak_week and current >= peak_mileage:
                    current = math.floor((previous + peak_mileage) / 2)
            highest = max(highest, current)

        if week <= peak_week:
            if week == peak_week:
                long_run = peak_long_run
            elif week == 1:
                long_run = starting_long_run
            elif label == "Down Week":
                long_run = max(starting_long_run, long_run - 1)
            elif peak_week > 1:
                weeks_to_peak = peak_week - week + 1
                miles_to_peak = peak_long_run - long_run
                increase = min(2, max(1, round(miles_to_peak / weeks_to_peak)))
                long_run += min(increase, miles_to_peak)

        plan.append({
            "week": week,
            "label": label,
            "mileage": current,
            "long_run": long_run
        })
    return plan


def allocate_daily_mileage(week_info, days, off_day, long_run_day):
    _validate_week(week_info, "mileage", "long_run")
    if isinstance(days, (str, bytes)):
        raise TypeError("Days must be a collection of weekday names.")
    days = tuple(days)
    for day in days:
        _validate_choice(day, "weekday", DAYS)
    if len(set(days)) != len(days):
        raise ValueError("Weekdays must be distinct.")
    _validate_choice(off_day, "rest day", days)
    _validate_choice(long_run_day, "long-run day", days)
    if off_day == long_run_day:
        raise ValueError("Rest day and long-run day must be different.")
    if week_info["long_run"] is not None and len(days) < 3:
        raise ValueError("Include a running day besides the long-run day.")

    daily_mileage = {day: 0 for day in days}
    running_days = [day for day in days if day != off_day]
    long_run_miles = week_info["long_run"]
    if isinstance(long_run_miles, int):
        daily_mileage[long_run_day] = long_run_miles
        running_days.remove(long_run_day)

    miles_left = week_info["mileage"] - sum(daily_mileage.values())
    base_mileage, extra_miles = divmod(miles_left, len(running_days))
    for index, day in enumerate(running_days):
        daily_mileage[day] = base_mileage + (index < extra_miles)
    return daily_mileage


def build_current_plan(mileage, peak_mileage, weeks, weekly_overrides):
    plan = calculate_weekly_plan(mileage, peak_mileage, weeks)
    if not isinstance(weekly_overrides, dict):
        raise TypeError("Weekly overrides must be a dictionary.")
    for week_number, target_mileage in weekly_overrides.items():
        _validate_integer(week_number, "Override week", 1)
        if week_number > weeks:
            raise ValueError("Override week is outside the training plan.")
        minimum = minimum_weekly_mileage(plan[week_number - 1])
        _validate_integer(target_mileage, "Override mileage", minimum)
        if target_mileage > peak_mileage:
            raise ValueError("Override mileage cannot exceed peak mileage.")
        plan[week_number - 1]["mileage"] = target_mileage
    return plan


def generate_daily_plan(week_info, off_day, long_run_day, marathon_pace):
    """Return Monday through Sunday workouts for distinct, valid rest and long-run days."""
    _validate_week(week_info, "week", "label")
    daily_mileage = allocate_daily_mileage(week_info, DAYS, off_day, long_run_day)
    daily_plan = []
    for day in DAYS:
        miles = daily_mileage[day]
        if day == off_day:
            workout = "Rest"
        elif day == long_run_day and week_info["long_run"] is not None:
            workout = "Long Run"
        elif day == "Tuesday" and week_info["label"] != "Race Week" and miles >= 3:
            workout = "Tempo"
        elif day == "Thursday" and week_info["label"] != "Race Week" and miles >= 3:
            workout = "Interval"
        else:
            workout = "Easy"

        details = None
        if workout != "Rest":
            details = workout_details(workout, week_info, miles, marathon_pace)
        daily_plan.append({
            "day": day,
            "mileage": miles,
            "workout": workout,
            "details": details,
        })
    return daily_plan


def minimum_weekly_mileage(week_info):
    """Reserve the scheduled long run for both suggestions and manual edits."""
    _validate_week(week_info, "long_run")
    long_run = week_info["long_run"]
    return long_run if isinstance(long_run, int) else 0


def suggest_next_week_mileage(next_week, actual_mileage, effort, peak_mileage):
    """Return a proposed weekly mileage without changing the runner's plan."""
    _validate_week(next_week, "label", "mileage", "long_run")
    _validate_integer(actual_mileage, "Completed mileage", 0)
    _validate_integer(peak_mileage, "Peak mileage", 1)
    _validate_choice(effort, "effort", ("manageable", "too difficult", "easier than expected"))

    current_target = next_week["mileage"]
    minimum_target = minimum_weekly_mileage(next_week)
    if effort == "too difficult":
        suggested_target = max(
            minimum_target,
            min(current_target, math.floor(current_target * .90), math.ceil(actual_mileage * 1.1))
        )
    elif effort == "easier than expected" and next_week["label"] == "Build Week":
        suggested_target = min(peak_mileage, current_target + max(1, math.ceil(current_target * .05)))
    else:
        suggested_target = current_target
    return suggested_target
