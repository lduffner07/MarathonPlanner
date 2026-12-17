"""Generate proposals without mutating active plans or their recorded history."""

from dataclasses import dataclass, replace
from decimal import Decimal

from checkins import CheckIn, review_required, validate_history
from long_run_planner import InfeasibleSchedule
from training_calendar import WeekType
from training_plan import Notice, TrainingPlan, _build


@dataclass(frozen=True)
class WeekChange:
    week: int
    previous_miles: Decimal
    updated_miles: Decimal
    previous_long_run: Decimal | None
    updated_long_run: Decimal | None


@dataclass(frozen=True)
class Adjustment:
    original: TrainingPlan
    proposed: TrainingPlan
    changes: tuple[WeekChange, ...]
    reasons: tuple[str, ...]

    def decide(self, accept: bool) -> TrainingPlan:
        if type(accept) is not bool:
            raise TypeError("Choose whether to accept the proposal.")
        return self.proposed if accept else self.original


def validate_checkin(plan: TrainingPlan, history: tuple[CheckIn, ...], report: CheckIn) -> None:
    validate_history(history + (report,), plan.start_date, plan.profile.weeks)
    week = plan.weeks[report.week - 1]
    if report.planned_mileage != float(week.training_miles):
        raise ValueError("Planned mileage must match the active scheduled training target.")
    if report.planned_long_run != (float(week.long_run_miles) if week.long_run_miles is not None else None):
        raise ValueError("Planned long run must match the active plan.")
    if report.recovery_reduction is not None and (
            report.week >= len(plan.weeks) or plan.weeks[report.week].week_type != WeekType.RECOVERY):
        raise ValueError("Custom reduction requires a recovery week immediately after this check-in.")
    if week.week_type == WeekType.RACE:
        if report.actual_long_run is not None:
            raise ValueError("Race week has no long run. Exclude the marathon from training.")
        race = next(d.day for d in week.days if d.race_miles)
        if any(s.day >= race for s in report.sessions):
            raise ValueError("Only pre-race training sessions belong in this report.")
    elif report.actual_long_run is None:
        raise ValueError("Supply the completed long run, using zero for a missed run.")


def propose_adjustment(plan: TrainingPlan, reports: tuple[CheckIn, ...]) -> Adjustment:
    """Pass all observations in order, including those in the accepted revision."""
    reports = tuple(reports)
    if reports[:len(plan.history)] != plan.history or len(reports) <= len(plan.history):
        raise ValueError("Preserve recorded check-ins and supply at least one new week.")
    reasons = []
    for i in range(len(plan.history), len(reports)):
        report = reports[i]
        validate_checkin(plan, reports[:i], report)
        if report.actual_mileage < report.planned_mileage:
            reasons.append(f"Week {report.week}: lower mileage resets the baseline without catch-up.")
        if report.actual_mileage > report.planned_mileage:
            reasons.append(f"Week {report.week}: extra mileage recorded without raising the goal.")
        if report.actual_long_run is not None and report.actual_long_run < report.planned_long_run:
            reasons.append(f"Week {report.week}: missed or shortened long run limits long-run progression.")
        if report.recovery_reduction is not None:
            reasons.append(f"Week {report.week + 1}: requested {report.recovery_reduction:.1%} recovery reduction.")
        if report.tired:
            reasons.append(f"Week {report.week}: hold progression and omit speed work next week.")
    if review_required(reports):
        message = "Progression paused. Review health or zero training and provide an updated healthy check-in before resuming."
        reasons.append(message)
        updated = replace(plan, history=reports, revision=plan.revision + 1, requires_review=True,
                          warnings=plan.warnings + (Notice("review", message),))
    elif report.week == plan.profile.weeks:
        reasons.append("Final week recorded. No remaining training.")
        updated = replace(plan, history=reports, revision=plan.revision + 1, requires_review=False)
    else:
        try:
            updated = _build(plan.profile, plan.start_date, plan.taper_weeks, plan.prior_sessions,
                             reports, plan)
        except InfeasibleSchedule as exc:
            message = f"Progression paused for review: {exc}"
            reasons.append(message)
            updated = replace(plan, history=reports, revision=plan.revision + 1, requires_review=True,
                              warnings=plan.warnings + (Notice("review", message),))
    changes = tuple(WeekChange(a.week, a.training_miles, b.training_miles, a.long_run_miles, b.long_run_miles)
                    for a, b in zip(plan.weeks, updated.weeks) if a.week > report.week and
                    (a.training_miles != b.training_miles or a.long_run_miles != b.long_run_miles
                     or [(d.kind, d.training_miles) for d in a.days] != [(d.kind, d.training_miles) for d in b.days]))
    if not reasons:
        reasons.append("Continue from the reported training without increasing the growth rate.")
    return Adjustment(plan, updated, changes, tuple(reasons))
