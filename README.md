# Relay | Magicpin Merchant Assistant

Relay uses deterministic Python rules to draft WhatsApp messages from merchant, category, trigger, and optional customer data. It runs without an AI API key and simulates messaging and bookings.

## Verify the live bot

- [Health](https://relay-merchant-bot.onrender.com/v1/healthz) should return `"status": "ok"`. Zero context counts are expected before the judge loads data.
- [Metadata](https://relay-merchant-bot.onrender.com/v1/metadata) shows the team and version details.
- The root URL returns HTTP 404 because the service has no homepage.

Check the three POST routes from PowerShell:

```powershell
$base = "https://relay-merchant-bot.onrender.com"
foreach ($route in "context", "tick", "reply") {
    Write-Host "Checking /v1/$route"
    curl.exe -sS -i -H "Content-Type: application/json" --data "{}" "$base/v1/$route"
}
```

Each request should return HTTP 400 because the body is missing required fields. This checks route availability. Run the local tests to exercise valid requests and the full flow.

## Run the local tests

```powershell
python -m pip install -r requirements.txt
python verify.py
```

The tests cover context versions, duplicate suppression, consent, replies, and teardown. The official LLM judge requires a separate provider key.

## Submit to Magicpin

Enter `https://relay-merchant-bot.onrender.com` as the Submission URL. Fill in your full name, email, and phone number. LinkedIn is optional.

- `bot.py` provides the required `compose` function.
- `submission.jsonl` contains 30 canonical outputs. Run `python generate.py` to regenerate it.
- `README.md` documents the approach and verification.
- `conversation_handlers.py` implements the optional reply handling.

## Design and hosting

The scheduler prioritizes urgent triggers, checks expiry and consent, and prevents duplicate outreach. The free Render service uses one worker and stores state in memory, so restarts clear it. Use synthetic challenge data only. Richer trigger details and verified availability would improve the drafts.
