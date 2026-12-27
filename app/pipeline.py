import hashlib
import json
import time
import uuid

from pydantic import ValidationError

from .export import export
from .gate import issues
from .models import Plan, Review, RunRequest
from .providers import ProviderFailure


class RunInProgress(Exception):
    pass


async def run(request: RunRequest, provider, store):
    run_id = uuid.uuid4().hex
    # Model identity is part of the cache key; a new model must be re-evaluated.
    identity = {"request": request.model_dump(mode="json"), "provider": provider.label, "model": getattr(provider, "model", "fixtures-v1"), "pipeline_version": 1}
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    state, cached = store.claim(key, run_id)
    if state == "finished":
        return {**cached, "cache_hit": True}
    if state == "running":
        raise RunInProgress("Identical run is already in progress. Wait and retry; no second run was started.")
    started = time.perf_counter()
    trace = []

    def event(step, status, message, artifact=None):
        trace.append({"step": step, "status": status, "message": message,
                      "elapsed_ms": round((time.perf_counter() - started) * 1000), "artifact": artifact})

    result = {"run_id": run_id, "mode": request.mode, "provider": provider.label, "cache_hit": False,
              "status": "blocked", "trace": trace, "plan": None, "export": None, "role_calls": 0}
    profile = request.profile
    event("intake", "passed", "Validated local week, available days and user-configured caps", profile.model_dump(mode="json"))
    if profile.needs_professional_review:
        event("intake", "blocked", "User flagged professional review. No model call or export is permitted.")
        store.finish(key, result)
        return result
    feedback = None
    candidate = None
    try:
        for attempt in range(2):
            role = "repairer" if attempt else "planner"
            candidate = await provider.call(role, profile, candidate=candidate, feedback=feedback)
            event(role, "completed", f"Separate {role} step returned a structured draft", candidate)
            try:
                plan = Plan.model_validate(candidate)
            except ValidationError as exc:
                feedback = [f"SCHEMA: {e['loc']} {e['msg']}" for e in exc.errors()]
                event("schema", "rejected", "Draft does not match the plan contract", feedback)
                continue
            review_data = await provider.call("reviewer", profile, candidate=plan.model_dump(mode="json"))
            review = Review.model_validate(review_data)
            event("reviewer", "accepted" if review.accepted else "rejected", "Independent reviewer decision; never sufficient on its own", review.model_dump())
            feedback = issues(profile, plan)
            if not review.accepted:
                feedback += ["REVIEW: " + reason for reason in (review.reasons or ["Reviewer rejected without a reason"])]
            event("constraint_gate", "rejected" if feedback else "passed", "Recomputed workload and checked availability, dates, duplicates and intensity policy", feedback)
            if feedback:
                continue
            result["plan"] = plan.model_dump(mode="json")
            result["export"] = export(profile, plan)
            result["status"] = "ready_for_review"
            event("export", "completed", "Created local Markdown and ICS artifacts. Nothing emailed, booked or uploaded.", {"plan_hash": result["export"]["plan_hash"], "total_minutes": result["export"]["total_minutes"]})
            break
        if result["export"] is None:
            event("human_review", "blocked", "Repair budget exhausted. No plan or calendar was exported.", feedback)
        result["role_calls"] = provider.calls
        store.finish(key, result)
        return result
    except (ProviderFailure, ValidationError, ValueError, KeyError) as exc:
        result["status"] = "provider_error"
        event("provider", "blocked", str(exc) if isinstance(exc, ProviderFailure) else "Provider output failed its structured contract")
        result["role_calls"] = provider.calls
        store.release(key)
        return result
    except BaseException:
        # Do not leave a live in-process error permanently owning the reservation.
        store.release(key)
        raise
