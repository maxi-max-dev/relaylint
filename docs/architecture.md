# Architecture and trust boundaries

## Runtime

RelayLint is one Cloud Run service. FastAPI serves the static interface and the `/api/lint`, `/api/repair`, and `/api/health` endpoints. Every live lint creates a fresh in-memory ADK session and runs the same explicit workflow:

```text
START
  → intent_mapper        (sees source brief only)
  → blind_receiver       (sees candidate handoff only)
  → drift_judge          (sees intent map + receiver readback)
  → repairer             (sees handoff + verified stage outputs)
  → deterministic policy (application code, not an LLM)
```

All four agent nodes explicitly use `gemini-3.5-flash`. The workflow runs through Google ADK `2.8.0`; it is not a UI simulation of multiple agents.

## Information boundaries

| Component | May read | Must not receive | Output |
|---|---|---|---|
| Intent Mapper | Authoritative source brief | Candidate handoff, receiver plan | Exact-quote intent clauses |
| Blind Receiver | Candidate handoff | Source brief, intent map | The plan it would execute |
| Drift Judge | Intent map, receiver readback, optional human answer | Product verdict | Dropped/mutated/invented drift |
| Repairer | Handoff, intent map, drift assessment, optional answer | Hidden external context | Minimal repaired handoff |
| Deterministic policy | Typed outputs + original source string | Model authority to override checks | PASS/HOLD/NEEDS_CLARIFICATION |

`include_contents="none"` is set on every agent node, and each instruction injects only its allowed state. This is an application-level separation, not a cryptographic isolation claim.

## Fail-closed checks

The final verdict is computed in Python after the agents run:

1. Every Intent Mapper `source_quote` must be an exact substring of the supplied source brief.
2. Every distinct source sentence or bullet must be anchored by an exact quote
   containing at least half of that unit's words. An uncovered unit forces
   `HOLD` and is appended verbatim to the proposed repair.
3. Every non-invented drift must reference a real extracted clause ID.
4. A referenced source clause owns its severity. The Drift Judge cannot lower
   a source-owned `CRITICAL` or `HIGH` clause into a passing result.
5. Any critical/high effective drift forces `HOLD`.
6. A material ambiguity can produce `NEEDS_CLARIFICATION` only when no critical/high drift already blocks the handoff.
7. Any stage schema error, timeout, or missing ADK session state returns an error, not PASS.

The coverage rule is structural. It proves that the model did not silently
omit a whole source unit; it does not claim that deterministic code can prove
the semantic quality of a natural-language interpretation.

## Cloud proof

Cloud Run supplies `K_SERVICE` and `K_REVISION` to the container. `/api/health` returns those values along with the explicit model and framework version. The runtime evidence gate requires one unedited sequence showing the public service URL, that health response, a successful live lint, and the matching Cloud Run revision log. This evidence is intentionally marked pending until the project owner authorizes deployment.

## Why there is no database

The judged vertical slice tests one handoff, returns its complete report, and lets the browser download `HANDOFF.md`. Durable history would add Firestore/IAM/migrations without improving the core before/after proof. Add persistence only when multiple users need to revisit or compare runs.
