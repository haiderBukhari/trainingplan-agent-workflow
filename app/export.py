import hashlib
import json
from datetime import datetime, timedelta, timezone

from .models import Plan, Profile


def escape_ics(value):
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,").replace("\r", "")


def fold_ics(line):
    # RFC 5545 physical lines are limited by UTF-8 octets, not Python characters.
    result, current, limit = [], "", 75
    for char in line:
        if len((current + char).encode("utf-8")) > limit:
            result.append(current)
            current = " " + char
        else:
            current += char
    result.append(current)
    return result


def export(profile: Profile, plan: Plan):
    payload = json.dumps({"athlete": profile.athlete_id, "week": str(profile.week_start), "plan": plan.model_dump(mode="json")}, sort_keys=True)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Training Plan Workflow Demo//EN", "CALSCALE:GREGORIAN"]
    markdown = [f"# {profile.sport.title()} week of {profile.week_start}", "", "Synthetic demo. Constraint checks are not medical or coaching clearance.", "", plan.rationale, ""]
    for session in sorted(plan.sessions, key=lambda s: s.day):
        # Stable identity for repeated import of the same athlete/week/day, including repairs.
        identity = hashlib.sha256(f"{profile.athlete_id}:{profile.week_start}:{session.day}".encode()).hexdigest()[:24]
        description = f"{session.minutes} minutes; {session.intensity}. {session.instructions} Demo only; review before use."
        lines.extend(["BEGIN:VEVENT", f"UID:{identity}@trainingplan-demo.local", f"DTSTAMP:{stamp}",
                      f"DTSTART;VALUE=DATE:{session.day.strftime('%Y%m%d')}",
                      f"DTEND;VALUE=DATE:{(session.day + timedelta(days=1)).strftime('%Y%m%d')}",
                      f"SUMMARY:{escape_ics(session.title)}", f"DESCRIPTION:{escape_ics(description)}", "END:VEVENT"])
        markdown.extend([f"## {session.day} - {session.title}", f"{session.minutes} minutes, {session.intensity}.", session.instructions, ""])
    lines.append("END:VCALENDAR")
    return {"plan_hash": digest, "total_minutes": sum(s.minutes for s in plan.sessions),
            "calendar": "\r\n".join(part for line in lines for part in fold_ics(line)) + "\r\n",
            "markdown": "\n".join(markdown), "calendar_note": "All-day dates in your local calendar; importing is manual. This is not a calendar-sync or email-send service."}
