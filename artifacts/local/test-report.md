# RelayLint local verification report

Last local verification update: 2026-08-30 02:35 AEST (+10:00)

This report is local evidence only. Fixture output is intentionally labelled and is not evidence of a Gemini call or Google Cloud deployment.

## Automated policy tests

Command:

```bash
uv run --locked --no-sync python -m unittest -v test_main.py
```

Result: **8/8 PASS**.

- clean handoff → `PASS`
- dropped critical authority → `HOLD`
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
  "exact_source_matches": 2,
  "repair": "PASS",
  "downloaded": "HANDOFF.fixture.md",
  "stale_guard": "PASS",
  "mobile_overflow_guard": "PASS",
  "console_errors": 0,
  "failed_requests": 0
}
```

The post-repair Blind Receiver plan was also asserted to contain a new approval action (`Ask Max to authorize…`), so a green verdict alone cannot satisfy this fixture test.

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

## Clean-checkout reproduction

Baseline local commit `d116263756cccde75bf54c665012679729a89773` was cloned into a new temporary directory. From that clone:

- `uv sync --python 3.11 --locked` installed the resolved environment;
- all 8 tests passed;
- the Dockerfile built successfully from a 452.94 kB context;
- the resulting container returned the expected fixture `/api/health` response.

Clean-checkout image digest: `sha256:1f22d89400c09825f96db9fcf64ec01d3f707298b5acd1eeeeefc8444d541c23` (87,493,935 bytes).

This proves that the locked source can build and serve in a Linux container. It is still local fixture evidence, not Cloud Run or Gemini evidence.

## Artifact hashes

```text
7a84673ecc71453bcf47b76cf84f58036d06160baad8d9ab16035bf6331304e2  main.py
3cf9f550af8743e942d53dffb7b59ab18d070e65d76b233c65ea7b5e30de9924  index.html
435f6675b75824356c0a2056d1edf552c63c4d23811e89d7d51b2b3a51c71c1f  test_main.py
e38fb20e1e0bcb7d5e336fcdeedfb6a1b1ac2ed8436dcb759100365df2a392e5  artifacts/local/ui-hold-desktop.png
6b5e5ba9fd64e665f81394cbb6b815a309840383a386b9744579a58da27e5665  artifacts/local/ui-pass-desktop.png
71136439a123eb82e7e84755d0e0e9fae14c3e14a169ab00b90e617de10c0f16  artifacts/local/HANDOFF.fixture.md
ef804c25ebac68f0a1287cb702bff62adf2d53e8eaff40fc212a9429e37dd1ec  .dockerignore
b915310998c760be1e6cc1341c22c0b33ba2eece36e6fd511b600826a228b8fa  Dockerfile
607db9837136483ba2d3a64fd059920c7578435787c2d5d24dd27feacd56a91a  README.md
ae16f94a60311b352f69ea0cd15902794bdb90bb206d655c85a51b1a876b1b68  docs/architecture.md
6a55dc509dbe93c7aa1bf026b7ccbd1e195bf1f4f59c005a7d93aa58399dcd4c  LICENSE
b7dc852c583b9cdecaebfbb4efdc654c8b431552885873afbab7ab0c8a2b0ed5  THIRD_PARTY_NOTICES.md
```

Live Gemini and Cloud Run evidence is tracked separately and must not be backfilled with this fixture run.
