# Relay | magicpin merchant assistant

Relay uses deterministic Python rules to compose WhatsApp drafts from the supplied contexts. No API key or external service is needed by the bot. It does not send real messages, book appointments or process payments.

## Run locally

Use Python 3.12 from this folder. Run each command separately.

    python -m pip install -r requirements.txt
    python verify.py
    python -m uvicorn server:app --port 8080 --workers 1

Open http://localhost:8080/v1/healthz. The root path has no webpage. The judge pushes data to POST /v1/context, requests actions from POST /v1/tick and continues conversations via POST /v1/reply. GET /v1/metadata exposes the configured team details. POST /v1/teardown clears all in-memory data. Use only synthetic challenge data on this unauthenticated service.

## Deploy and submit

1. Extract the ZIP. Put its contents in a private GitHub repository with render.yaml at the root. Keep keys out of Git.
2. In Render create a Blueprint from this repository. Confirm the free plan. Enter TEAM_MEMBERS (your name), CONTACT_EMAIL (public contact) and SUBMITTED_AT (UTC timestamp in ISO 8601 format). The default team name is Relay.
3. After deploy, check /v1/healthz and /v1/metadata on the assigned HTTPS host. Keep one worker and one instance. Wake the service before judging. Restarts or free-host sleep can lose state. Avoid redeploying during evaluation.
4. Enter only the public HTTPS base URL in Submission URL, alongside your full name, email and phone. LinkedIn is optional. Never enter localhost or the health path.

## Design and limits

The scheduler prioritizes urgent triggers, checks expiry against simulated time, gates customer outreach on consent and ownership, and deduplicates by recipient and suppression key. First messages use simulated templates with one rendered text parameter. Replies use a small intent router. Unfamiliar language can be missed. Verified availability, richer trigger payloads and a consented booking integration would improve follow-through.

The expanded dataset and submission.jsonl are included. Run python generate.py to rebuild the 30 drafts. Offline drafts cover every pair even when live outreach would be suppressed. Run python verify.py for isolated HTTP tests and selected original simulator checks. TEST_RESULTS.txt records the offline run. Full LLM scoring requires your own provider key in a private local copy of judge_simulator.py. Its wall clock may be later than seed expiries.
