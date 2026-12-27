# Application draft

These are draft answers to review against the code before submission. The public artifact link is still pending. Actual model calls require a server-side Anthropic key and model ID. Do not describe the fixture runs as live model executions.

## 1. What you built - one sentence

I built Weekwise, a training-plan workflow with separate planner and reviewer roles, code-enforced constraints, one repair attempt and a calendar export that stays blocked when validation fails.

### The workflow - steps, tools and handoffs

1. A form sends a synthetic profile to a FastAPI endpoint. Pydantic validates the requested week, available days and user-configured time limits. A professional-review flag stops the run before any model call.
2. The planner returns a typed weekly plan using the Anthropic API's tool-output interface. Its output becomes the reviewer's input. In the tested offline mode, explicit hand-authored fixtures replace model responses.
3. A separate reviewer receives the profile and candidate and returns acceptance or specific concerns. It cannot publish anything.
4. Python independently recalculates duration and checks dates, availability, duplicate workouts, sport and configured intensity limits. Model approval cannot override these checks.
5. A rejected draft gets one repair attempt with the exact validation errors, followed by another review and gate. A second failure stops for human review.
6. An accepted result becomes Markdown and an ICS calendar. SQLite stores the run receipt so an identical completed request returns the saved result without new provider calls. No email or calendar-account write happens automatically.

### Link

Pending: publish this task-specific repository and paste its real public URL. Do not use a portfolio link or an invented repository URL.

### Where the pipeline broke and what changed

I deliberately tested a draft whose sessions added up to 720 minutes while its reported total said 120, with a reviewer that approved it. The independent gate caught the mismatch and the user's 180-minute cap violation. It returned those exact errors to the repairer, then rechecked the replacement before allowing export. The repeated-failure case exports nothing. These are injected failure fixtures, not a claim that a live model made that mistake.

During implementation, the HTTP tests also caught an exception escaping the host-check middleware. I replaced the raised exception with a direct JSON 403 response and verified the regression test.

## 2. Failure autopsy - a previous agent workflow

### What I was building and what failed

At Otto, I worked on a Copilot that translates staff requests into structured operational actions. One difficult failure mode involved shipping rules: the generated action could lose a duration unit, map a supplier incorrectly or change how category conditions applied. Editing only a fee also needed to preserve existing conditions rather than reinterpret them. A plausible response was not enough to establish that the resulting rule meant what the user requested.

### Diagnostic process

I followed the request across the tool contract, structured arguments, normalisation, preview and existing rule representation. I isolated the transformations with focused tests: months must stay months, a missing unit must be rejected, supplier names must resolve against actual choices, and a fee-only edit must retain untouched conditions. I also checked conditional ordering separately, because reordering a simple AND expression and reordering OR or else branches are not equivalent operations.

### What changed and whether it held

I tightened the tool contract, added server-side normalisation and validation, and added regression cases for units, supplier/category resolution and legacy fee-only edits. The fix was merged with those checks. I can show the implementation and test coverage, but I would not claim a measured production failure-rate reduction without supporting run data.

## 3. A recurring weekly workflow

I would use an Inngest weekly job keyed by user and local week. It reads the current profile, preferences and completed activity from Supabase. The planner produces a typed draft; a separate reviewer checks it; Python recalculates totals and enforces availability and product constraints. Rejected plans get one repair, then human review. A formatter creates the email and calendar artifact only after acceptance. A transactional outbox records the approved version before Resend delivery. Retries use a stable delivery identity and provider reconciliation. Before sending, recheck consent and profile version. Monitor blocked plans, repair rate, delivery failures, duplicates, provider latency, token usage and complaints. Pause delivery when inputs are incomplete or professional review is required.

## 4. Toolkit

I use Claude Code for repository-wide investigation and multi-file implementation, and Cursor for focused edits while I inspect the surrounding code. MCP is useful when an assistant needs controlled access to application tools and business data. Python scripts, typed schemas and tests handle repeatable checks that should not depend on model judgement. GitHub Actions runs those checks consistently. I review permission boundaries, migrations and external actions myself; I do not treat an agent's completion message as proof that the workflow works.

## 5. Suggested ranking - adjust to your actual priorities

1. Ownership & autonomy
2. Learning & skill growth
3. Compensation
4. Time & location flexibility
5. Impact & mission alignment
6. Creative freedom
7. Stability & predictability
8. Status & recognition

## 6. What I did not get to

The Anthropic adapter is implemented and its HTTP contract is tested with a mock, but I have not run live model evaluations here because no API key was available. The browser test is included but could not run because Chromium was missing and its download was blocked. With more time, I would run a real-model evaluation set, get qualified coaching review, add durable job leases and tenant isolation, and test actual email delivery. This demo only exports files; it does not send plans or update real calendars.
