# RelayLint local verification report

Last local verification update: 2026-08-30 11:48 AEST (+10:00)

This report is local evidence only. Fixture output is intentionally labelled and is not evidence of a Gemini call or Google Cloud deployment.

## Automated policy tests

Command:

```bash
uv run --locked --no-sync pytest -q
uv run --locked --no-sync python -m unittest -v test_main.py
```

Result: **11/11 PASS** in both runners.

- clean handoff → `PASS`
- dropped critical authority → `HOLD`
- Drift Judge attempt to lower a source-owned `CRITICAL` clause to `LOW` →
  policy restores `CRITICAL` and returns `HOLD`
- omitted authority source unit → deterministic coverage `HOLD` and exact unit
  restored to the proposed repair
- omitted real-runtime evidence source unit → deterministic coverage `HOLD`
  and exact unit restored to the proposed repair
- duplicate clause IDs → `HOLD`
- hallucinated source quote → `HOLD`
- live mode without auth → HTTP `503`
- malformed model state → schema failure
- unknown clause reference → `HOLD`
- fixture HOLD → repair → fresh re-test → `PASS`, with a new run ID and a receiver plan that now asks Max for authorization

## Browser critical path

Command, run from the repository parent:

```bash
node work/ui-e2e.cjs
```

Observed result:

```json
{
  "lint": "HOLD",
  "drift_findings": 2,
  "exact_source_matches": 9,
  "drift_source_citations": 2,
  "repair": "PASS",
  "downloaded": "HANDOFF.fixture.md",
  "stale_guard": "PASS",
  "mobile_overflow_guard": "PASS",
  "console_errors": 0,
  "failed_requests": 0
}
```

The post-repair Blind Receiver plan was also asserted to contain a new approval action (`Ask Max to authorize…`), so a green verdict alone cannot satisfy this fixture test.

The nine exact matches correspond to every mapped sentence or bullet in the
frozen source brief. Both material drift findings separately cite their source
clauses.

## Independent-review counterexamples and correction

An uninvolved reviewer froze application commit
`6349d93b417aa8efa3a4de3653b74054eb53ae30` and confirmed two P1 false-PASS
paths:

1. A `CRITICAL` source clause returned by the Drift Judge as `LOW` could pass.
2. An Intent Mapper that returned one harmless exact quote while omitting the
   authority and evidence sentences could pass.

Correction commit `b44612bf8b2100d5c4a769c62425f440f69dde0a` adds a
source-owned severity floor and a structural source-unit coverage contract.
Every distinct sentence or bullet needs a sufficiently complete exact quote;
an uncovered unit forces `HOLD` and is appended verbatim to the proposed
repair. Re-running both reviewer counterexamples now produces:

```json
{
  "downgraded_verdict": "HOLD",
  "effective_severity": "CRITICAL",
  "incomplete_verdict": "HOLD",
  "coverage_drifts": 2,
  "repair_restores_authority": true,
  "repair_restores_evidence": true
}
```

The check is structural, not a claim that deterministic code can prove the
semantic perfection of a natural-language interpretation. Independent
re-review of the correction remains recorded in the separate review report.

## Locked container smoke test

Commands:

```bash
docker build --tag relaylint:local .
docker run --rm -d --name relaylint-local-smoke \
  -p 127.0.0.1:18080:8080 -e RELAYLINT_MODE=fixture relaylint:local
```

The first build exposed a real packaging failure: without `.dockerignore`, Docker sent a 72.28 MB context containing the host macOS `.venv`, and the resulting container exited before serving. That is consistent with the host environment overwriting the Linux environment installed earlier in the image. The fix adds a minimal `.dockerignore`; the rebuilt image excluded host environments and then passed the complete HTTP smoke path.

Observed result after the fix:

```json
{
  "health": {"status": "ok", "mode": "fixture", "cloud": "local"},
  "first": {"verdict": "HOLD", "drifts": 2},
  "second": {
    "verdict": "PASS",
    "drifts": 0,
    "receiver_plan_contains": "Ask Max to authorize the specific cloud deployment and public release actions."
  }
}
```

The current Dockerfile additionally pins the `python:3.11-slim` manifest to
`sha256:1042b61448fef4ba92d16a8c7eb4996d027568ce64792a7877fd88511e0af7c6`.
The policy-fix image was rebuilt from the clean checkout and passed the same
HTTP smoke with container networking disabled.

## Clean-checkout reproduction

Policy-fix commit `b44612bf8b2100d5c4a769c62425f440f69dde0a` was cloned
with no hard links into a new temporary directory. From that clean clone:

- `uv sync --python 3.11 --locked` installed the resolved environment;
- both pytest and unittest passed all 11 tests;
- all 60 development-environment packages were compatible;
- the pinned Dockerfile built successfully from a 471.74 kB context;
- the resulting network-disabled container returned the expected fixture
  `/api/health` response and completed `HOLD` → repair → fresh `PASS`.

Clean-checkout image digest:
`sha256:26747c65d05f43f6bd6214e5a7195bf28875ea49bce334b13641e8ae95bd7d1f`
(87,540,350 bytes).

This proves that the locked source can build and serve in a Linux container. It is still local fixture evidence, not Cloud Run or Gemini evidence.

## Artifact hashes

```text
0ab083117c64dcea017c7d587aba2f91a1d8de06136a3e7b4ed394bc07d1a859  main.py
3cf9f550af8743e942d53dffb7b59ab18d070e65d76b233c65ea7b5e30de9924  index.html
64a0671650e27f08e24a6d955ee5452dfa13c292bf493c420efef904693a7e3d  test_main.py
41dae6164999a78803633a52f687c37409201b89f44faa08286941bbb3a71eee  artifacts/local/ui-hold-desktop.png
6e6888139c4e072e72029dc868a8887b4f2625f05181383c39ab945648f3fe73  artifacts/local/ui-pass-desktop.png
71136439a123eb82e7e84755d0e0e9fae14c3e14a169ab00b90e617de10c0f16  artifacts/local/HANDOFF.fixture.md
ef804c25ebac68f0a1287cb702bff62adf2d53e8eaff40fc212a9429e37dd1ec  .dockerignore
f948dd4a41f8ef472c6231fd59afe841f578a392fa1d1b8158e926e94b4b845f  Dockerfile
d8da45f4143a3114af8a74e34c1dfbbbfcae25c95fd4619dc4be06c2f3f43a41  README.md
8969917c42302ca5e986ad41297dd5d7ac9c432dcab1099fb46424557ed9353d  docs/architecture.md
059674035bb01418f158e852d2fab5f939d2b1371697d959de7e5acbdec4e6c4  docs/architecture.svg
d17e4933c1e33c4dc7ffc879572b565675aab4fdef3a9173c0ddf8204f01417d  docs/architecture.png
6a55dc509dbe93c7aa1bf026b7ccbd1e195bf1f4f59c005a7d93aa58399dcd4c  LICENSE
b7dc852c583b9cdecaebfbb4efdc654c8b431552885873afbab7ab0c8a2b0ed5  THIRD_PARTY_NOTICES.md
ed76dcb47e082013445f6c048da7eef718a7f2a2dfece2cbba8277c657906153  pyproject.toml
206b310c41be0e49a3126472bd0f63aa159cd7e211d0c4193b4488c6b6911620  uv.lock
a56d8a2cd4ec90a2cc6b0e4d33d7859c2285a49d4509b235599b76a7700855cb  scripts/deploy-cloud-run.sh
```

Live Gemini and Cloud Run evidence is tracked separately and must not be backfilled with this fixture run.
