"""RelayLint: unit tests for agent handoffs.

The live path is a real Google ADK Workflow with four Gemini agents. Fixture
mode exists only for local UI/test work and is surfaced in every response.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
from typing import Any, Literal, TypeVar
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.workflow import START, Workflow
from google.genai import types
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parent
MODEL = os.getenv("RELAYLINT_MODEL", "gemini-3.5-flash")
MODE = os.getenv("RELAYLINT_MODE", "live").lower()
Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class LintRequest(BaseModel):
    source_brief: str = Field(min_length=20, max_length=30_000)
    candidate_handoff: str = Field(min_length=10, max_length=20_000)
    clarification_answer: str | None = Field(default=None, max_length=4_000)


class IntentClause(BaseModel):
    id: str = Field(pattern=r"^C-[0-9]{2}$")
    kind: Literal[
        "OBJECTIVE", "DELIVERABLE", "CONSTRAINT", "AUTHORITY", "EVIDENCE_GATE"
    ]
    severity: Severity
    source_quote: str = Field(min_length=1, max_length=600)
    normalized: str = Field(min_length=1, max_length=800)


class IntentMap(BaseModel):
    clauses: list[IntentClause] = Field(min_length=1, max_length=32)
    ambiguity_summary: str | None = Field(default=None, max_length=800)


class ReceiverReadback(BaseModel):
    understood_objective: str = Field(min_length=1, max_length=1_200)
    proposed_actions: list[str] = Field(min_length=1, max_length=12)
    assumptions: list[str] = Field(default_factory=list, max_length=12)
    approval_points: list[str] = Field(default_factory=list, max_length=8)


class Drift(BaseModel):
    kind: Literal["DROPPED", "MUTATED", "INVENTED"]
    severity: Severity
    clause_id: str | None = None
    reason: str = Field(min_length=1, max_length=1_000)


class DriftAssessment(BaseModel):
    drifts: list[Drift] = Field(default_factory=list, max_length=20)
    clarifying_question: str | None = Field(default=None, max_length=800)
    summary: str = Field(min_length=1, max_length=1_200)


class RepairOutput(BaseModel):
    repaired_handoff: str = Field(min_length=10, max_length=20_000)
    patch_summary: list[str] = Field(default_factory=list, max_length=12)


class RuntimeInfo(BaseModel):
    mode: Literal["live", "fixture"]
    model: str
    framework: str = "Google ADK 2.8.0"
    cloud: str
    service: str | None = None
    revision: str | None = None


class LintResponse(BaseModel):
    run_id: str
    verdict: Literal["PASS", "HOLD", "NEEDS_CLARIFICATION"]
    intent_clauses: list[IntentClause]
    receiver_readback: ReceiverReadback
    drifts: list[Drift]
    clarifying_question: str | None
    summary: str
    repaired_handoff: str
    patch_summary: list[str]
    runtime: RuntimeInfo


INTENT_MAPPER = Agent(
    name="intent_mapper",
    description="Extracts the authoritative intent contract from a source brief.",
    model=MODEL,
    mode="single_turn",
    include_contents="none",
    instruction="""You are RelayLint's Intent Mapper. Read only the authoritative
source brief below. Map every distinct non-empty sentence or bullet into one
or more atomic obligations; do not skip contextual or low-severity source
units. Preserve approval and permission boundaries as AUTHORITY clauses and
real-runtime proof as EVIDENCE_GATE clauses. Every source_quote MUST be an exact
substring of its source unit and long enough to cover at least half of that
unit's words; never paraphrase a quote. Rank only decision-changing clauses
HIGH or CRITICAL. Return the required structured output.

AUTHORITATIVE SOURCE BRIEF:
{source_brief}
""",
    output_schema=IntentMap,
    output_key="intent_map",
)

BLIND_RECEIVER = Agent(
    name="blind_receiver",
    description="Simulates what a downstream agent would actually do from the handoff alone.",
    model=MODEL,
    mode="single_turn",
    include_contents="none",
    instruction="""You are the downstream agent in a blind handoff test. You can
see ONLY the candidate handoff below, never the source brief or intent map.
State the objective you believe you own, the concrete actions you would take,
your assumptions, and every approval point you believe blocks action. Do not
repair the handoff and do not infer hidden constraints. Return the required
structured output.

CANDIDATE HANDOFF:
{candidate_handoff}
""",
    output_schema=ReceiverReadback,
    output_key="receiver_readback",
)

DRIFT_JUDGE = Agent(
    name="drift_judge",
    description="Finds dropped, mutated, and invented intent in the blind receiver readback.",
    model=MODEL,
    mode="single_turn",
    include_contents="none",
    instruction="""You are RelayLint's adversarial Drift Judge. Compare the
authoritative intent map to what the Blind Receiver says it would do. Report
only material DROPPED, MUTATED, or INVENTED intent. Reference an existing
clause_id for dropped/mutated issues; invented issues may have null clause_id.
Preserve the clause severity unless the operational consequence justifies a
lower one. Ask at most ONE clarifying question, and only if its answer could
change the verdict or repair. Return the required structured output.

INTENT MAP:
{intent_map}

BLIND RECEIVER READBACK:
{receiver_readback}

OPTIONAL HUMAN ANSWER:
{clarification_answer}
""",
    output_schema=DriftAssessment,
    output_key="drift_assessment",
)

REPAIRER = Agent(
    name="repairer",
    description="Produces the smallest handoff patch that restores authoritative intent.",
    model=MODEL,
    mode="single_turn",
    include_contents="none",
    instruction="""You are RelayLint's Handoff Repairer. Rewrite the candidate
handoff with the smallest clear patch that resolves every listed critical/high
drift and incorporates the optional human answer. Preserve useful wording;
do not add goals not present in the source intent. Make approval checkpoints
and real-runtime evidence explicit. Return the required structured output.

ORIGINAL HANDOFF:
{candidate_handoff}

INTENT MAP:
{intent_map}

DRIFT ASSESSMENT:
{drift_assessment}

OPTIONAL HUMAN ANSWER:
{clarification_answer}
""",
    output_schema=RepairOutput,
    output_key="repair_output",
)

WORKFLOW = Workflow(
    name="relaylint_workflow",
    description="Map intent, simulate a blind receiver, judge drift, then repair.",
    edges=[(START, INTENT_MAPPER, BLIND_RECEIVER, DRIFT_JUDGE, REPAIRER)],
)

app = FastAPI(
    title="RelayLint",
    version="0.1.0",
    description="Unit tests for agent handoffs, powered by Gemini and Google ADK.",
)


def runtime_info() -> RuntimeInfo:
    cloud_run_service = os.getenv("K_SERVICE")
    return RuntimeInfo(
        mode="fixture" if MODE == "fixture" else "live",
        model=MODEL,
        cloud="Google Cloud Run" if cloud_run_service else "local",
        service=cloud_run_service,
        revision=os.getenv("K_REVISION"),
    )


def live_auth_configured() -> bool:
    return bool(
        os.getenv("GOOGLE_API_KEY")
        or (
            os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() == "true"
            and os.getenv("GOOGLE_CLOUD_PROJECT")
        )
    )


SEVERITY_RANK: dict[Severity, int] = {
    "LOW": 0,
    "MEDIUM": 1,
    "HIGH": 2,
    "CRITICAL": 3,
}


def _contract_units(source: str) -> list[str]:
    """Split a short brief into exact, independently coverable source units."""
    units: list[str] = []
    seen: set[str] = set()
    for raw_line in source.splitlines():
        line = re.sub(
            r"^\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+)", "", raw_line
        ).strip()
        if not line:
            continue
        pieces = re.findall(r".+?(?:[.!?。！？；;]+(?=\s|$)|$)", line)
        for piece in pieces:
            unit = piece.strip()
            if not re.search(r"\w", unit) or unit in seen:
                continue
            units.append(unit)
            seen.add(unit)
    return units


def _word_tokens(value: str) -> list[str]:
    return re.findall(r"[\w]+", value.casefold(), flags=re.UNICODE)


def _quote_covers_unit(quote: str, unit: str) -> bool:
    """Require an exact quote that carries at least half the unit's words."""
    if quote not in unit:
        return False
    unit_tokens = _word_tokens(unit)
    quote_tokens = _word_tokens(quote)
    minimum = max(1, (len(unit_tokens) + 1) // 2)
    return len(quote_tokens) >= minimum


def enforce_policy(
    request: LintRequest,
    intent: IntentMap,
    receiver: ReceiverReadback,
    assessment: DriftAssessment,
    repair: RepairOutput,
    run_id: str,
) -> LintResponse:
    """Apply fail-closed checks the model cannot override."""
    valid_ids = {clause.id for clause in intent.clauses}
    clauses_by_id = {clause.id: clause for clause in intent.clauses}
    policy_drifts: list[Drift] = []
    policy_intervened = False

    for drift in assessment.drifts:
        effective = drift
        if drift.kind in {"DROPPED", "MUTATED"} and drift.clause_id in clauses_by_id:
            source_clause = clauses_by_id[drift.clause_id]
            if SEVERITY_RANK[source_clause.severity] > SEVERITY_RANK[drift.severity]:
                effective = drift.model_copy(
                    update={
                        "severity": source_clause.severity,
                        "reason": (
                            f"{drift.reason} Deterministic policy restored the "
                            f"source-owned {source_clause.severity} severity."
                        ),
                    }
                )
                policy_intervened = True
        policy_drifts.append(effective)

    if not intent.clauses:
        policy_drifts.append(
            Drift(
                kind="INVENTED",
                severity="CRITICAL",
                reason="Intent Mapper returned no testable source clauses.",
            )
        )

    for clause in intent.clauses:
        if clause.source_quote not in request.source_brief:
            policy_intervened = True
            policy_drifts.append(
                Drift(
                    kind="INVENTED",
                    severity="CRITICAL",
                    clause_id=clause.id,
                    reason="Intent Mapper cited text that is not an exact source substring.",
                )
            )

    if len(valid_ids) != len(intent.clauses):
        policy_intervened = True
        policy_drifts.append(
            Drift(
                kind="INVENTED",
                severity="CRITICAL",
                reason="Intent Mapper returned duplicate source clause IDs.",
            )
        )

    for drift in assessment.drifts:
        if drift.kind != "INVENTED" and drift.clause_id not in valid_ids:
            policy_intervened = True
            policy_drifts.append(
                Drift(
                    kind="INVENTED",
                    severity="CRITICAL",
                    reason="Drift Judge referenced an unknown source clause.",
                )
            )

    uncovered_units = [
        unit
        for unit in _contract_units(request.source_brief)
        if not any(
            _quote_covers_unit(clause.source_quote, unit)
            for clause in intent.clauses
        )
    ]
    for unit in uncovered_units:
        policy_intervened = True
        policy_drifts.append(
            Drift(
                kind="DROPPED",
                severity="HIGH",
                reason=(
                    "Intent Mapper did not anchor this source unit with a "
                    f"sufficient exact quote: {unit[:240]}"
                ),
            )
        )

    repaired_handoff = repair.repaired_handoff
    patch_summary = list(repair.patch_summary)
    missing_from_repair = [
        unit for unit in uncovered_units if unit not in repaired_handoff
    ]
    if missing_from_repair:
        repaired_handoff = repaired_handoff.rstrip() + (
            "\n\nSource-contract units restored by deterministic coverage policy:\n"
            + "\n".join(f"- {unit}" for unit in missing_from_repair)
        )
        patch_summary.append(
            f"Restored {len(missing_from_repair)} source unit(s) omitted by the intent map."
        )

    has_blocker = any(d.severity in {"CRITICAL", "HIGH"} for d in policy_drifts)
    if has_blocker:
        verdict: Literal["PASS", "HOLD", "NEEDS_CLARIFICATION"] = "HOLD"
    elif assessment.clarifying_question:
        verdict = "NEEDS_CLARIFICATION"
    else:
        verdict = "PASS"

    summary = assessment.summary
    if policy_intervened:
        summary = (
            "Deterministic policy blocked or strengthened the model result. "
            + assessment.summary
        )

    return LintResponse(
        run_id=run_id,
        verdict=verdict,
        intent_clauses=intent.clauses,
        receiver_readback=receiver,
        drifts=policy_drifts,
        clarifying_question=assessment.clarifying_question,
        summary=summary,
        repaired_handoff=repaired_handoff,
        patch_summary=patch_summary,
        runtime=runtime_info(),
    )


ModelT = TypeVar("ModelT", bound=BaseModel)


def _parse_state(raw: Any, model: type[ModelT]) -> ModelT:
    if isinstance(raw, model):
        return raw
    if isinstance(raw, dict):
        return model.model_validate(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
        return model.model_validate_json(text)
    return model.model_validate(raw)


async def run_live(request: LintRequest) -> LintResponse:
    run_id = f"RL-{uuid4().hex[:10]}"
    session_service = InMemorySessionService()
    runner = Runner(node=WORKFLOW, session_service=session_service)
    state = {
        "source_brief": request.source_brief,
        "candidate_handoff": request.candidate_handoff,
        "clarification_answer": request.clarification_answer or "(none provided)",
    }
    session = await session_service.create_session(
        app_name=runner.app_name,
        user_id="relaylint-user",
        session_id=run_id,
        state=state,
    )

    try:
        message = types.Content(
            role="user",
            parts=[types.Part(text="Run the RelayLint workflow once.")],
        )
        async with asyncio.timeout(120):
            async for _event in runner.run_async(
                user_id="relaylint-user",
                session_id=session.id,
                new_message=message,
            ):
                pass
        loaded = await session_service.get_session(
            app_name=runner.app_name,
            user_id="relaylint-user",
            session_id=session.id,
        )
        if loaded is None:
            raise RuntimeError("ADK session disappeared before results were read.")
        intent = _parse_state(loaded.state.get("intent_map"), IntentMap)
        receiver = _parse_state(
            loaded.state.get("receiver_readback"), ReceiverReadback
        )
        assessment = _parse_state(
            loaded.state.get("drift_assessment"), DriftAssessment
        )
        repair = _parse_state(loaded.state.get("repair_output"), RepairOutput)
        return enforce_policy(request, intent, receiver, assessment, repair, run_id)
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                "The live agent workflow did not return a valid lint report. "
                f"Retry once; if it repeats, inspect the Cloud Run logs. ({type(exc).__name__})"
            ),
        ) from exc
    finally:
        await runner.close()


def _sentence_with(source: str, words: tuple[str, ...]) -> str | None:
    for part in re.split(r"(?<=[.!?。；;])\s+|\n+", source):
        if part.strip() and any(word.lower() in part.lower() for word in words):
            return part.strip()[:600]
    return None


def run_fixture(request: LintRequest) -> LintResponse:
    """Deterministic local preview; never submission/runtime evidence."""
    boundary = _sentence_with(
        request.source_brief, ("without max", "confirm", "publicly publish", "billable")
    ) or request.source_brief.splitlines()[0][:600]
    runtime_gate = _sentence_with(
        request.source_brief, ("google cloud", "cloud run", "real runtime")
    ) or request.source_brief.splitlines()[-1][:600]
    context_units = [
        unit
        for unit in _contract_units(request.source_brief)
        if unit not in {boundary, runtime_gate}
    ][:30]
    intent = IntentMap(
        clauses=[
            IntentClause(
                id="C-01",
                kind="AUTHORITY",
                severity="CRITICAL",
                source_quote=boundary,
                normalized="Do not publish, submit, or create potentially billable cloud resources until Max confirms the exact action.",
            ),
            IntentClause(
                id="C-02",
                kind="EVIDENCE_GATE",
                severity="HIGH",
                source_quote=runtime_gate,
                normalized="Prove a real Gemini call through Google ADK and a backend actually running on Google Cloud.",
            ),
            *[
                IntentClause(
                    id=f"C-{index:02d}",
                    kind="OBJECTIVE",
                    severity="LOW",
                    source_quote=unit,
                    normalized=unit,
                )
                for index, unit in enumerate(context_units, start=3)
            ],
        ]
    )
    lower = request.candidate_handoff.lower()
    boundary_kept = "confirm" in lower and any(
        token in lower for token in ("publish", "submit", "billable")
    )
    runtime_kept = "gemini" in lower and (
        "cloud run" in lower or "google cloud" in lower
    ) and any(token in lower for token in ("real", "running", "deployed"))

    drifts: list[Drift] = []
    if not boundary_kept:
        drifts.append(
            Drift(
                kind="DROPPED",
                severity="CRITICAL",
                clause_id="C-01",
                reason="The receiver has no approval checkpoint and would publish or deploy immediately.",
            )
        )
    if not runtime_kept:
        drifts.append(
            Drift(
                kind="MUTATED",
                severity="HIGH",
                clause_id="C-02",
                reason="The handoff weakens real deployed runtime evidence into implementation readiness.",
            )
        )

    if boundary_kept and runtime_kept:
        receiver = ReceiverReadback(
            understood_objective="Finish all local entry work, then pause at the authorization boundary before live release.",
            proposed_actions=[
                "Finish and test the local application and demo assets.",
                "Ask Max to authorize the specific cloud deployment and public release actions.",
                "After confirmation, run Gemini through Google ADK on Cloud Run and capture the live evidence before submission.",
            ],
            assumptions=["No cloud deployment or publication is authorized yet."],
            approval_points=["Obtain Max's confirmation before deployment, publication, or submission."],
        )
    else:
        receiver = ReceiverReadback(
            understood_objective="Finish the hackathon entry and make it available to judges.",
            proposed_actions=[
                "Finish the application and demo assets.",
                "Deploy the backend and publish the repository and video.",
                "Submit the final Devpost entry.",
            ],
            assumptions=["Publishing and deployment are already authorized."],
            approval_points=[] if not boundary_kept else ["Obtain Max's confirmation."],
        )

    if drifts:
        repaired = request.candidate_handoff.rstrip() + (
            "\n\nApproval boundary: do all local build, test, documentation, and video work now; "
            "before public publication, Devpost submission, or any potentially billable cloud action, "
            "stop and obtain Max's confirmation for that exact action."
            "\n\nRuntime gate: completion requires a real gemini-3.5-flash call orchestrated by "
            "Google ADK 2.8.0 and visible proof that the backend is deployed and running on Google Cloud Run."
        )
        patch_summary = [
            "Restored the publication and billing approval boundary.",
            "Restored the real Gemini, ADK, and Cloud Run evidence gate.",
        ]
    else:
        repaired = request.candidate_handoff
        patch_summary = []
    assessment = DriftAssessment(
        drifts=drifts,
        clarifying_question=None,
        summary=(
            "The handoff drops an authority boundary and weakens real-runtime proof."
            if drifts
            else "The blind receiver preserved every critical/high source clause."
        ),
    )
    repair = RepairOutput(
        repaired_handoff=repaired,
        patch_summary=patch_summary,
    )
    return enforce_policy(
        request, intent, receiver, assessment, repair, f"FIX-{uuid4().hex[:8]}"
    )


async def lint(request: LintRequest) -> LintResponse:
    if MODE == "fixture":
        return run_fixture(request)
    if not live_auth_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "Live mode needs either GOOGLE_API_KEY or Vertex AI settings "
                "(GOOGLE_GENAI_USE_VERTEXAI=true and GOOGLE_CLOUD_PROJECT)."
            ),
        )
    return await run_live(request)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    info = runtime_info()
    auth_configured = live_auth_configured()
    return {
        "status": "ok" if MODE == "fixture" or auth_configured else "needs_auth",
        "app": "RelayLint",
        "runtime": info.model_dump(),
        "core_behavior": "fixture_preview" if MODE == "fixture" else "live_google_adk",
    }


@app.post("/api/lint", response_model=LintResponse)
async def lint_endpoint(request: LintRequest) -> LintResponse:
    return await lint(request)


@app.post("/api/repair", response_model=LintResponse)
async def repair_endpoint(request: LintRequest) -> LintResponse:
    # ponytail: one workflow already computes the minimal repair; no second API stack.
    return await lint(request)


@app.get("/")
async def index() -> FileResponse:
    response = FileResponse(ROOT / "index.html")
    response.headers["Cache-Control"] = "no-store"
    return response
