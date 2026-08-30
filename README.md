# RelayLint

**Unit tests for agent handoffs.**

RelayLint catches what a downstream AI agent would misunderstand *before* it acts. It maps the authoritative intent in a source brief, gives only the candidate handoff to a blind receiver agent, detects dropped/mutated/invented intent, asks at most one decision-changing question, and proposes the smallest repair.

Built from scratch on 2026-08-30 for the Google All Things Agentic Hackathon.

## Why it exists

Multi-agent systems can show that an agent ran without proving that the next agent understood the assignment. A buried approval boundary, deadline, or real-runtime requirement can disappear in one handoff and turn into a confident wrong action.

RelayLint makes that failure visible as a before/after test:

```text
authoritative brief → intent map ───────────────┐
                                                ├→ drift judge → minimal repair
candidate handoff → blind receiver → action plan┘
```

The included fixture walkthrough deliberately drops two critical clauses. RelayLint shows that the receiver would publish without approval and would treat “cloud-ready” as equivalent to actually deployed. The repaired handoff changes the receiver's proposed actions and passes the second run. Fixture results validate the interface and deterministic policy only; the final runtime proof must repeat this path with Gemini on Cloud Run.

## Google stack

- **Model:** `gemini-3.5-flash` (explicit, not an SDK default)
- **Agent framework:** Google ADK `2.8.0`
- **Agent design:** ADK `Workflow` with four specialized `Agent` nodes
- **Infrastructure:** Google Cloud Run
- **Application:** Python 3.11, FastAPI, one HTML/CSS/JS interface

The repository pins direct dependencies in `pyproject.toml` and the full resolved graph and artifact hashes in `uv.lock`.

## Architecture

```mermaid
flowchart LR
    U["User · source brief + candidate handoff"] --> API["FastAPI · /api/lint"]
    API --> W["Google ADK Workflow"]
    W --> A1["Intent Mapper\nGemini 3.5 Flash"]
    A1 --> A2["Blind Receiver\nGemini 3.5 Flash"]
    A2 --> A3["Drift Judge\nGemini 3.5 Flash"]
    A3 --> A4["Handoff Repairer\nGemini 3.5 Flash"]
    A4 --> P["Deterministic policy\nsource coverage + severity floor"]
    P --> UI["Relay Line UI\nPASS / HOLD / one question"]
    CR["Google Cloud Run\nK_SERVICE + K_REVISION proof"] -. hosts .-> API
```

See [docs/architecture.md](docs/architecture.md) for component contracts and trust boundaries.

## Reproduce locally

Prerequisites: [`uv`](https://docs.astral.sh/uv/) and Python 3.11.

```bash
uv sync --python 3.11 --locked
uv run --locked --no-sync pytest -q
uv run --locked --no-sync python -m unittest -v test_main.py
```

### UI preview (fixture mode)

Fixture mode is deterministic, visibly labeled in the UI/API, and exists only for local interface and failure-path testing. It is **not** the hackathon runtime proof.

```bash
RELAYLINT_MODE=fixture uv run --locked --no-sync \
  uvicorn main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`.

### Local container parity check

This uses the same Dockerfile intended for Cloud Run but remains a local fixture check:

```bash
docker build --tag relaylint:local .
docker run --rm -d --name relaylint-local-smoke \
  -p 127.0.0.1:18080:8080 -e RELAYLINT_MODE=fixture relaylint:local
curl -sS http://127.0.0.1:18080/api/health | jq
curl -sS -X POST http://127.0.0.1:18080/api/lint \
  -H 'content-type: application/json' --data @sample-request.json | jq
docker stop relaylint-local-smoke
```

### Live Gemini API

```bash
export GOOGLE_API_KEY="your-key"
export RELAYLINT_MODE=live
export RELAYLINT_MODEL=gemini-3.5-flash
uv run --locked --no-sync uvicorn main:app --host 127.0.0.1 --port 8000
```

Or use Vertex AI/Application Default Credentials:

```bash
export GOOGLE_GENAI_USE_VERTEXAI=true
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GOOGLE_CLOUD_LOCATION=global
export RELAYLINT_MODE=live
uv run --locked --no-sync uvicorn main:app --host 127.0.0.1 --port 8000
```

No live request is silently replaced by a fixture. Missing live auth returns HTTP `503`; malformed model output or a timed-out workflow returns a retryable `502` and never a false PASS.

## API

```bash
curl -sS http://127.0.0.1:8000/api/health | jq

curl -sS -X POST http://127.0.0.1:8000/api/lint \
  -H 'content-type: application/json' \
  --data @sample-request.json | jq
```

`GET /api/health` exposes the runtime mode, explicit model, ADK version, and, on Cloud Run, the platform-provided `K_SERVICE` and `K_REVISION`. The final runtime-proof recording must show this response together with the public Cloud Run URL, a real lint request, and logs for the same revision. That evidence remains pending until the project owner authorizes deployment.

## Deploy to Cloud Run

Deployment enables Google Cloud APIs, creates IAM/service resources, makes a public service, and can incur charges. It is intentionally scripted but not performed without the project owner's confirmation.

```bash
GOOGLE_CLOUD_PROJECT="your-project-id" \
GOOGLE_CLOUD_REGION="us-central1" \
./scripts/deploy-cloud-run.sh
```

After deployment:

```bash
SERVICE_URL="$(gcloud run services describe relaylint \
  --project "$GOOGLE_CLOUD_PROJECT" \
  --region "${GOOGLE_CLOUD_REGION:-us-central1}" \
  --format='value(status.url)')"
curl -sS "$SERVICE_URL/api/health" | jq
```

## Tests and failure paths

The deterministic layer is deliberately outside the model:

- every distinct source sentence or bullet must be anchored by a sufficiently
  complete exact quote before `PASS`;
- a referenced source clause owns its severity, so the Drift Judge cannot
  downgrade `CRITICAL` or `HIGH` intent into a passing result;
- a critical/high effective drift always forces `HOLD`;
- an Intent Mapper quote not found verbatim in the source forces `HOLD`;
- a Drift Judge reference to an unknown clause forces `HOLD`;
- invalid stage schemas never become PASS;
- fixture/live/cloud runtime modes are exposed, not hidden.

`test_main.py` covers a clean PASS, dropped authority boundary, a model attempt
to downgrade source-owned severity, omitted authority and evidence source
units, hallucinated source citation, duplicate/unknown clause IDs, malformed
model state, a live-mode request with missing auth, and a complete fixture HOLD
→ repair → fresh PASS re-test that asserts the receiver's action plan changed.
`artifacts/local/` records the exact local commands and outputs. After an
authorized deployment, `artifacts/live/` must record the real Gemini response,
Cloud Run health response, revision, logs, and reproduction commands; it must
never be backfilled with fixture output.

## Evidence status

- Local automated policy tests: complete.
- Local fixture HOLD → repair → PASS browser path: complete and clearly labelled.
- Live Gemini through Google ADK: pending authorized credentials/runtime call.
- Google Cloud Run deployment and same-revision proof: pending authorized deployment.
- Public repository, public video, and Devpost submission: not performed.

## Honest limits

- RelayLint tests what a receiver currently understood; it does not prove future execution will be correct.
- Source-unit coverage is a structural fail-closed check, not a claim that code
  can prove the model's natural-language interpretation is semantically perfect.
- The v1 demo is stateless. Each request uses an in-memory ADK session and returns/downloads its report; no durable database is claimed.
- The public demo has no user accounts or arbitrary tool execution.
- Fixture mode is never used as evidence of Gemini or Google Cloud behavior.

## New-work and assistance disclosure

- All competition code, prompts, visual design, diagrams, tests, and demo assets in this repository were created during the event submission period.
- No source code or visual assets from Max's earlier UNSEEN or MAX OPS projects were reused.
- The product problem was informed by Max's prior experience coordinating AI-agent work. That experience is context, not reused project implementation.
- OpenAI Codex assisted research, coding, testing, documentation, design, and video production. Google Gemini is the product's live model runtime.
- Third-party packages are used under their own licenses; the project adds the new RelayLint workflow, deterministic policy, interface, tests, and demo.
