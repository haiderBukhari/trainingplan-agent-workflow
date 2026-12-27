from datetime import timedelta

from .models import Plan, Profile


def issues(profile: Profile, plan: Plan) -> list[str]:
    """Engineering constraints, NOT a medical or coaching safety assessment."""
    found = []
    if plan.sport != profile.sport:
        found.append("SPORT: plan must use the requested sport")
    days = [session.day for session in plan.sessions]
    if len(days) != len(set(days)):
        found.append("DUPLICATE_DAY: at most one session per day")
    actual = sum(session.minutes for session in plan.sessions)
    if actual != plan.reported_total_minutes:
        found.append(f"TOTAL_MISMATCH: reported {plan.reported_total_minutes}, actual {actual}")
    if actual > profile.weekly_minutes_cap:
        found.append(f"WEEKLY_CAP: actual {actual} exceeds {profile.weekly_minutes_cap}")
    hard_days = sorted(s.day for s in plan.sessions if s.intensity == "hard")
    if len(hard_days) > profile.max_hard_sessions:
        found.append("HARD_CAP: too many hard sessions for this user's configured limit")
    # A demo product policy, not a universal training prescription.
    if any((b - a).days == 1 for a, b in zip(hard_days, hard_days[1:])):
        found.append("HARD_SPACING: demo policy disallows consecutive hard-session days")
    for session in plan.sessions:
        if not profile.week_start <= session.day < profile.week_start + timedelta(days=7):
            found.append("WEEK: session is outside the requested local week")
        if session.day.weekday() not in profile.available_days:
            found.append("AVAILABILITY: session falls on an unavailable weekday")
        if session.minutes > profile.session_minutes_cap:
            found.append("SESSION_CAP: session exceeds the user's time limit")
    return found
