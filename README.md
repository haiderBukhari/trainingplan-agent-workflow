# Weekwise - a task-specific training-plan agent workflow

Built for the **aitrainingplan.app engineering application task**. This is an independent exercise, not a change to that website or an affiliated product.

**What runs:** a Python/FastAPI application with a planner role, an independent reviewer role, a deterministic constraint gate, one bounded repair, and Markdown + ICS exports. A small browser interface exposes each handoff and its artifacts.

**Important evidence boundary:** the checked-in examples and local test results use explicit, hand-authored **offline fixtures**, not recorded LLM responses. The Anthropic adapter makes separate model calls in live mode but has not been run against a real account in this environment. No API key was available. Fixtures prove the orchestration and constraint checks; they do not prove model quality or training safety.

## Run locally

Python 3.12 recommended. Use synthetic data only.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Select **Reviewer approves an overloaded draft**, then **Run workflow**. The reviewer accepts it, the code gate rejects it, the repairer fixes it, and only the checked result gets export buttons. Select **Repair fails** to see exports remain blocked.

To call actual models, set server-side environment variables before starting the server:

```bash
export ANTHROPIC_API_KEY='your-own-key'
export ANTHROPIC_MODEL='a-model-id-available-in-your-account'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use **live model calls** in the interface. The server does not load `.env` automatically. The example file documents variable names only. Keep your key out of source control, screenshots and exported traces.

The adapter uses the [Anthropic Messages API tool definition](https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools), asks for `submit_result`, and locally validates its arguments. `tool_choice: auto` avoids assuming that forced tool use is supported by the selected model. Missing or malformed tool output blocks export.

## The handoffs

| Step | Trigger and tool | Output / next step |
| --- | --- | --- |
| Intake | `POST /api/run`; Pydantic | Validated profile, local Monday, completed activity and user caps. A professional-review flag stops here. |
| Planner | Separate provider call with the `Plan` schema | A structured candidate, passed to the reviewer. Goal text is data, not permission to change the system. |
| Reviewer | A new call and a separate reviewer instruction, with profile + candidate | An accept/reject decision and reasons. It has no export or sending tool. |
| Code gate | `app/gate.py`, independently of reviewer approval | Recomputed totals, dates, availability, unique days, sport and configured intensity constraints. |
| Repair | On rejection, one fresh planner call with candidate + exact feedback | A replacement candidate, reviewed and checked again. No third attempt. |
| Export | Only after reviewer acceptance AND a clear gate | Markdown and an all-day ICS calendar plus an audit trace. No email or calendar account is contacted. |

Normal live path: two role calls. Repair path: at most four. A malformed first draft is repaired before calling the reviewer. Provider errors fail closed. Transport retries are limited to one retry on timeout/connection error, HTTP 429 or 5xx; they can increase HTTP requests to eight in the longest path. Calls use a bounded output token allowance. There is no claimed dollar budget or measured live cost.

## A failure you can reproduce

The `overload` exercise deliberately returns sessions totalling **720 minutes** while reporting **120 minutes**. The user's weekly cap is **180 minutes**, and the scripted reviewer approves it.

The code gate recalculates 720 from the sessions, emits `TOTAL_MISMATCH`, `WEEKLY_CAP` and session-limit errors, and passes those errors to the repairer. The repaired plan totals 120 minutes. The second review and gate pass, then one export is produced. This is injected bad data, not a claim that a live model made this exact mistake.

See [the actual fixture-run trace](examples/overload.json), [the blocked repair trace](examples/repair_exhausted.json), and [the calendar output](examples/training-week.ics).

A separate implementation bug did appear during testing: raising an HTTP exception inside the host-check middleware escaped the normal response path. It was fixed by returning a JSON 403 directly; the regression test checks both invalid hosts and cross-origin POSTs.

## Tests and evidence

```bash
python -m unittest discover -s tests -v
```

**25 tests passed locally**: two-step orchestration; a wrongly approved overloaded draft; unavailable and duplicate dates; malformed output; rejected reviews; exhausted repair budget; professional-review stop; provider timeout; replayed requests; changed inputs; concurrent claims; different sports and caps; local dates across a DST week; schema contracts; calendar injection/UTF-8 folding; HTTP guards; missing keys; and a mocked provider retry/structured-output contract.

The browser check is included, but **was not executable in the build environment**: Chromium was missing and its download was denied. HTTP tests ran; no browser-pass or visual-review claim is made.

```bash
pip install playwright
python -m playwright install chromium
# Start the app in another terminal, then:
python tests/browser_check.py
```

It checks the repaired path, download contents, repeated requests, blocked downloads, professional-review flag, malformed output and mobile overflow. It uses Playwright's installed browser by default; `CHROMIUM_PATH` can select a working local Chromium.

## Deliberate boundaries and trade-offs

- **Not clinical clearance.** These are software constraints and a demo product policy, not validated endurance coaching. No fixed progression percentage is presented as a universal safety rule. Real athlete use needs qualified review, a fuller intake and clinical escalation rules.
- **Not a deployed email job.** Export is local and manual. No messages, bookings or calendar writes happen automatically. Stable ICS UIDs help identify the same athlete/week/day, but importing is not a tested calendar-sync service; removed events need explicit reconciliation.
- **Not a multi-user SaaS.** This is localhost-only, with host/origin checks, no accounts and a synthetic profile. Do not expose it by removing the guard: add authentication, tenant isolation, quotas and retention first. Run traces contain profile information.
- **Local persistence.** SQLite reserves a fingerprint and caches the result. Replaying identical completed inputs returns the same receipt without calling providers again. This prevents duplicate local computation, not exactly-once external delivery. A hard process crash can leave a reservation running; lease expiry and a durable queue are follow-up work.
- **Bounded autonomy.** One repair only. Repeated rejection escalates to review, without exporting a fallback plan.
- **No fake metrics.** Fixture tests, provider contract tests and eventual live-model evals are different evidence. Token usage, p95 latency, live pass rates and downstream delivery are not measured here.

## Repository map

```text
app/models.py       typed input, plan and review contracts
app/providers.py    fixture provider and live Anthropic adapter
app/gate.py         independent arithmetic and constraint checks
app/pipeline.py     handoffs, repair bound, trace and export gate
app/store.py        local atomic reservation and saved result
app/export.py       Markdown and ICS, escaping and line folding
web/index.html      no-build interface with explicit fixture/live label
tests/              unit, orchestration, HTTP and optional browser checks
examples/           outputs from actual local fixture runs
APPLICATION.md      proposed form answers and honest remaining work
```
