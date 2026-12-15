# Re-export the original training names so existing imports keep working.
from training_engine import (
    DAYS,
    PACE_OFFSETS,
    WORKOUT_BANK,
    allocate_daily_mileage,
    build_current_plan,
    calculate_marathon_pace,
    calculate_weekly_plan,
    format_pace,
    generate_daily_plan,
    minimum_weekly_mileage,
    suggest_next_week_mileage,
    workout_details,
    workout_pace,
)


def read_integer(prompt, minimum=None, maximum=None):
    while True:
        try:
            value = int(input(prompt))
        except ValueError:
            print("Please enter a whole number.")
            continue
        if minimum is not None and value < minimum:
            print(f"Enter a number no smaller than {minimum}.")
            continue
        if maximum is not None and value > maximum:
            print(f"Enter a number no larger than {maximum}.")
            continue
        return value


def show_pace_chart(marathon_pace):
    print("\n" + "=" * 40)
    print("Pace Chart")
    print("=" * 40)
    for workout in PACE_OFFSETS:
        print(f"{workout}: {workout_pace(workout, marathon_pace)}")


def show_weekly_plan(plan, weeks):
    for week_info in plan:
        print(f"\nWeek {week_info['week']}: {week_info['label']}")
        print(f"Target mileage: {week_info['mileage']} miles")
        if week_info["long_run"] is None:
            print("Suggested Long Run: No long run this week!")
        else:
            print(f"Suggested Long Run: {week_info['long_run']} miles")


def show_daily_plan(plan, weeks, marathon_pace):
    week_number = read_integer(f"What week of training are you on (1-{weeks})? ", 1, weeks)
    off_day = input("What day is your rest day? ").strip().capitalize()
    long_run_day = input("What day would you like to do your long run? ").strip().capitalize()
    while off_day not in DAYS:
        off_day = input("Enter a weekday for your rest day: ").strip().capitalize()
    while long_run_day not in DAYS or long_run_day == off_day:
        long_run_day = input("Choose a valid long-run day different from your rest day: ").strip().capitalize()

    week_info = plan[week_number - 1]
    print(f"\nWeek {week_info['week']}: {week_info['label']}")
    print(f"Target mileage: {week_info['mileage']} miles")
    long_run_scheduled = week_info["long_run"] is not None
    if long_run_scheduled:
        print(f"Suggested Long Run: {week_info['long_run']} miles")
    else:
        print("Suggested Long Run: No long run this week!")

    daily_plan = generate_daily_plan(week_info, off_day, long_run_day, marathon_pace)
    labels = {"Easy": "Easy Run", "Tempo": "Tempo Run", "Interval": "Interval Run", "Long Run": "Long Run"}
    for entry in daily_plan:
        day = entry["day"]
        workout = entry["workout"]
        if workout == "Rest":
            print(f"{day}: Rest Day (0 miles)")
        else:
            print(f"{day}: {labels[workout]} - {entry['details']}")


def record_training_checkin(plan, weeks, peak_mileage, weekly_overrides, checkins):
    completed_week = read_integer(f"Which week did you complete (1-{weeks})? ", 1, weeks)
    actual_mileage = read_integer("How many miles did you complete? ", 0)
    print("How did the week feel?\n1. Manageable\n2. Too difficult\n3. Easier than expected")
    effort_choice = read_integer("Select 1, 2, or 3: ", 1, 3)
    effort = {1: "manageable", 2: "too difficult", 3: "easier than expected"}[effort_choice]
    completed_info = plan[completed_week - 1]
    checkins.append({
        "week": completed_week,
        "planned_mileage": completed_info["mileage"],
        "actual_mileage": actual_mileage,
        "effort": effort
    })
    print(
        f"Logged week {completed_week}: {actual_mileage} of "
        f"{completed_info['mileage']} planned miles; felt {effort}."
    )
    if completed_week == weeks:
        print("There is no following training week to adjust.")
        return

    next_week = plan[completed_week]
    current_target = next_week["mileage"]
    suggested_target = suggest_next_week_mileage(
        next_week, actual_mileage, effort, peak_mileage
    )

    print(
        f"Week {completed_week + 1} is currently planned for {current_target} miles. "
        f"Suggested target: {suggested_target} miles."
    )
    choice = input("Apply suggestion, edit target, or keep plan? [A/E/K]: ").strip().upper()
    if choice == "A":
        if suggested_target != current_target:
            if suggested_target < minimum_weekly_mileage(next_week):
                print("Suggested target is below the scheduled long run. Plan unchanged.")
                return
            weekly_overrides[completed_week + 1] = suggested_target
        print("Next week's target updated for this session.")
    elif choice == "E":
        minimum_target = minimum_weekly_mileage(next_week)
        edited_target = read_integer("Enter the new weekly target: ", minimum_target, peak_mileage)
        weekly_overrides[completed_week + 1] = edited_target
        print("Next week's target updated for this session.")
    else:
        print("Plan unchanged.")


def show_checkin_history(checkins):
    print("\nTraining Check-In History")
    if not checkins:
        print("No check-ins recorded this session.")
        return
    for checkin in checkins:
        print(
            f"Week {checkin['week']}: {checkin['actual_mileage']} of "
            f"{checkin['planned_mileage']} miles; felt {checkin['effort']}"
        )


def main():
    print("=" * 40)
    print("Welcome to Lindsey's Marathon Planner!")
    print("=" * 40)
    name = input("Please enter your name: ").strip()
    mileage = read_integer("Current weekly mileage: ", 1)
    peak_mileage = read_integer("Goal peak mileage? ", mileage)
    weeks = read_integer("How many weeks until the race? ", 4)
    print("Enter goal time.")
    goal_hours = read_integer("Hours: ", 0)
    goal_minutes = read_integer("Minutes: ", 0, 59)
    goal_minutes_total = goal_hours * 60 + goal_minutes
    while goal_minutes_total <= 0:
        print("Goal time must be greater than zero.")
        goal_hours = read_integer("Hours: ", 0)
        goal_minutes = read_integer("Minutes: ", 0, 59)
        goal_minutes_total = goal_hours * 60 + goal_minutes

    marathon_pace = calculate_marathon_pace(goal_minutes_total)
    weekly_overrides = {}
    checkins = []
    print(f"\nRunner: {name}")
    print(f"Starting weekly mileage: {mileage}")

    while True:
        print("\nMenu\n1. Pace Chart\n2. Weekly Mileage Plan")
        print("3. Create This Week's Training Plan\n4. Training Check-In")
        print("5. View Check-In History\n0. Quit")
        option = read_integer("Select an option: ", 0, 5)
        if option == 0:
            print("Training session ended.")
            break

        plan = build_current_plan(mileage, peak_mileage, weeks, weekly_overrides)
        if option == 1:
            show_pace_chart(marathon_pace)
        elif option == 2:
            show_weekly_plan(plan, weeks)
        elif option == 3:
            show_daily_plan(plan, weeks, marathon_pace)
        elif option == 4:
            record_training_checkin(plan, weeks, peak_mileage, weekly_overrides, checkins)
        else:
            show_checkin_history(checkins)


if __name__ == "__main__":
    main()