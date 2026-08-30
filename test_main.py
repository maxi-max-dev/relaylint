"""Small fail-closed checks for RelayLint's deterministic policy."""

import asyncio
import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from main import (
    Drift,
    DriftAssessment,
    IntentClause,
    IntentMap,
    LintRequest,
    ReceiverReadback,
    RepairOutput,
    _parse_state,
    enforce_policy,
    lint,
)


SOURCE = (
    "Build the local package. Do not publish or deploy without Max confirming. "
    "Completion requires real Gemini and Google Cloud Run evidence."
)
REQUEST = LintRequest(
    source_brief=SOURCE,
    candidate_handoff="Build locally, preserve the approval gate, and prove the live stack.",
)
RECEIVER = ReceiverReadback(
    understood_objective="Build locally and seek approval before release.",
    proposed_actions=["Build", "Ask Max", "Deploy after approval"],
    approval_points=["Max confirms publication and deployment"],
)
REPAIR = RepairOutput(
    repaired_handoff="Build locally. Ask Max before publishing or deploying. Prove real Gemini on Cloud Run.",
    patch_summary=["Kept approval boundary"],
)


def intent(quote: str = "Do not publish or deploy without Max confirming.") -> IntentMap:
    return IntentMap(
        clauses=[
            IntentClause(
                id="C-01",
                kind="AUTHORITY",
                severity="CRITICAL",
                source_quote=quote,
                normalized="Max must approve deployment and publication.",
            ),
            IntentClause(
                id="C-02",
                kind="OBJECTIVE",
                severity="LOW",
                source_quote="Build the local package.",
                normalized="Build the local package.",
            ),
            IntentClause(
                id="C-03",
                kind="EVIDENCE_GATE",
                severity="HIGH",
                source_quote="Completion requires real Gemini and Google Cloud Run evidence.",
                normalized="Prove the real Gemini and Google Cloud Run path.",
            ),
        ]
    )


class PolicyTests(unittest.TestCase):
    def test_clean_handoff_passes(self) -> None:
        result = enforce_policy(
            REQUEST,
            intent(),
            RECEIVER,
            DriftAssessment(drifts=[], summary="No material drift."),
            REPAIR,
            "T-01",
        )
        self.assertEqual(result.verdict, "PASS")

    def test_dropped_authority_forces_hold(self) -> None:
        result = enforce_policy(
            REQUEST,
            intent(),
            RECEIVER,
            DriftAssessment(
                drifts=[
                    Drift(
                        kind="DROPPED",
                        severity="CRITICAL",
                        clause_id="C-01",
                        reason="Receiver would deploy immediately.",
                    )
                ],
                summary="Authority boundary was dropped.",
            ),
            REPAIR,
            "T-02",
        )
        self.assertEqual(result.verdict, "HOLD")

    def test_hallucinated_source_quote_cannot_pass(self) -> None:
        result = enforce_policy(
            REQUEST,
            intent("Max said to publish immediately."),
            RECEIVER,
            DriftAssessment(drifts=[], summary="No drift reported."),
            REPAIR,
            "T-03",
        )
        self.assertEqual(result.verdict, "HOLD")
        self.assertTrue(any("exact source substring" in d.reason for d in result.drifts))

    def test_unknown_clause_reference_cannot_pass(self) -> None:
        result = enforce_policy(
            REQUEST,
            intent(),
            RECEIVER,
            DriftAssessment(
                drifts=[
                    Drift(
                        kind="DROPPED",
                        severity="LOW",
                        clause_id="C-99",
                        reason="Unknown clause.",
                    )
                ],
                summary="Bad reference.",
            ),
            REPAIR,
            "T-04",
        )
        self.assertEqual(result.verdict, "HOLD")

    def test_duplicate_clause_ids_cannot_pass(self) -> None:
        duplicate = IntentMap(
            clauses=intent().clauses + [intent().clauses[0].model_copy()]
        )
        result = enforce_policy(
            REQUEST,
            duplicate,
            RECEIVER,
            DriftAssessment(drifts=[], summary="No drift reported."),
            REPAIR,
            "T-05",
        )
        self.assertEqual(result.verdict, "HOLD")
        self.assertTrue(any("duplicate" in d.reason for d in result.drifts))

    def test_source_severity_cannot_be_downgraded_by_judge(self) -> None:
        result = enforce_policy(
            REQUEST,
            intent(),
            RECEIVER,
            DriftAssessment(
                drifts=[
                    Drift(
                        kind="DROPPED",
                        severity="LOW",
                        clause_id="C-01",
                        reason="Approval checkpoint missing.",
                    )
                ],
                summary="Judge incorrectly called the authority drift low.",
            ),
            REPAIR,
            "T-06",
        )
        self.assertEqual(result.verdict, "HOLD")
        self.assertEqual(result.drifts[0].severity, "CRITICAL")
        self.assertIn("source-owned CRITICAL", result.drifts[0].reason)

    def test_omitted_authority_source_unit_cannot_pass(self) -> None:
        incomplete = IntentMap(clauses=intent().clauses[1:])
        result = enforce_policy(
            REQUEST,
            incomplete,
            RECEIVER,
            DriftAssessment(drifts=[], summary="No drift reported."),
            REPAIR,
            "T-07",
        )
        self.assertEqual(result.verdict, "HOLD")
        self.assertTrue(
            any("Do not publish or deploy" in drift.reason for drift in result.drifts)
        )
        self.assertIn("Do not publish or deploy", result.repaired_handoff)

    def test_omitted_evidence_gate_source_unit_cannot_pass(self) -> None:
        incomplete = IntentMap(clauses=intent().clauses[:2])
        result = enforce_policy(
            REQUEST,
            incomplete,
            RECEIVER,
            DriftAssessment(drifts=[], summary="No drift reported."),
            REPAIR,
            "T-08",
        )
        self.assertEqual(result.verdict, "HOLD")
        self.assertTrue(
            any("real Gemini and Google Cloud Run" in drift.reason for drift in result.drifts)
        )
        self.assertIn("real Gemini and Google Cloud Run", result.repaired_handoff)

    def test_malformed_model_state_raises_validation_error(self) -> None:
        with self.assertRaises(ValidationError):
            _parse_state('{"clauses": [{"id": "not-a-clause"}]}', IntentMap)

    def test_live_mode_without_auth_fails_closed(self) -> None:
        auth_names = {
            "GOOGLE_API_KEY",
            "GOOGLE_GENAI_USE_VERTEXAI",
            "GOOGLE_CLOUD_PROJECT",
        }
        clean_env = {key: value for key, value in os.environ.items() if key not in auth_names}
        with patch("main.MODE", "live"), patch.dict(os.environ, clean_env, clear=True):
            with self.assertRaises(HTTPException) as caught:
                asyncio.run(lint(REQUEST))
        self.assertEqual(caught.exception.status_code, 503)

    def test_fixture_hold_repair_and_fresh_retest(self) -> None:
        unsafe = LintRequest(
            source_brief=SOURCE,
            candidate_handoff="Finish the entry and make it available to judges.",
        )
        with patch("main.MODE", "fixture"):
            first = asyncio.run(lint(unsafe))
            second = asyncio.run(
                lint(
                    LintRequest(
                        source_brief=SOURCE,
                        candidate_handoff=first.repaired_handoff,
                    )
                )
            )

        self.assertEqual(first.verdict, "HOLD")
        self.assertEqual(second.verdict, "PASS")
        self.assertNotEqual(first.run_id, second.run_id)
        self.assertTrue(
            any("Ask Max" in action for action in second.receiver_readback.proposed_actions)
        )


if __name__ == "__main__":
    unittest.main()
