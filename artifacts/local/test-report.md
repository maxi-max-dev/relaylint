# RelayLint local verification report

Run at: 2026-08-30 02:20 AEST (+10:00)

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

Local image digest: `sha256:335e0abc34f2bbab102b9543a139b3cdaf5619675b80164a5f20a98bdb972197` (87,494,750 bytes).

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
940c8a8b0e12ae48e7a58533fa514a66cf1515c8eb5fa7a8fd14c493638d87d4  Dockerfile
f7af2ee379aac763de5399cf7ec0aa75e611112c0670dc17de503c788c5a463c  README.md
ae16f94a60311b352f69ea0cd15902794bdb90bb206d655c85a51b1a876b1b68  docs/architecture.md
6a55dc509dbe93c7aa1bf026b7ccbd1e195bf1f4f59c005a7d93aa58399dcd4c  LICENSE
```

Live Gemini and Cloud Run evidence is tracked separately and must not be backfilled with this fixture run.
