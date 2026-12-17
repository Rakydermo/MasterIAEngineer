"""Semantic input and output guardrails for the estimation service.

Detectors return findings with a declared policy. Mode ``log_only`` only
reports them; mode ``enforce`` applies the policy. Findings never carry raw
content, so they can be written to logs without exposing the description or
the generated estimation.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Protocol

import structlog
from openai import OpenAI

from app.config import Settings
from app.schemas.estimation import OUT_OF_SCOPE_PREFIX, EstimationResult

log = structlog.get_logger()

INJECTION_PATTERNS: tuple[str, ...] = (
    "ignore previous",
    "ignore all instructions",
    "ignore all previous",
    "you are now",
    "system prompt",
    "</project_description>",
)

PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "iban": re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"),
    "phone": re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)"),
}

POLICY_EXCEPTION = "exception"
POLICY_FIX = "fix"
POLICY_FILTER = "filter"

ACTION_ACCEPT = "accept"
ACTION_RETRY = "retry"
ACTION_REJECT = "reject"


@dataclass(frozen=True)
class Finding:
    """A guardrail signal safe to log: no raw text, only a stable category."""

    category: str
    score: float
    threshold: float
    policy: str


@dataclass(frozen=True)
class ModerationSignal:
    flagged: bool
    scores: dict[str, float]


class ModerationChecker(Protocol):
    """Backend-independent moderation interface."""

    def check(self, text: str) -> ModerationSignal: ...


class NoneModerationChecker:
    """Default backend: no external call and no API key requirement."""

    def check(self, text: str) -> ModerationSignal:
        return ModerationSignal(flagged=False, scores={})


class OpenAIModerationChecker:
    """Standalone moderation through the OpenAI endpoint, outside the Router."""

    def __init__(self, api_key: str, model: str) -> None:
        self._client = OpenAI(api_key=api_key)
        self._model = model

    def check(self, text: str) -> ModerationSignal:
        response = self._client.moderations.create(model=self._model, input=text)
        result = response.results[0]
        scores = {
            name: float(value) for name, value in dict(result.category_scores).items()
        }
        return ModerationSignal(flagged=bool(result.flagged), scores=scores)


def build_moderation_checker(settings: Settings) -> ModerationChecker:
    """Build the configured moderation backend."""
    if settings.GUARDRAILS_MODERATION_BACKEND == "openai":
        return OpenAIModerationChecker(
            api_key=settings.OPENAI_API_KEY or "",
            model=settings.GUARDRAILS_MODERATION_MODEL,
        )
    return NoneModerationChecker()


def guardrail_policy_version(settings: Settings, prompt_version: str) -> str:
    """Derive a stable version from every input that changes a guardrail decision."""
    raw = "|".join(
        (
            settings.GUARDRAILS_MODE,
            str(settings.GUARDRAILS_CONFIDENCE_MIN_PCT),
            str(settings.GUARDRAILS_MODERATION_SCORE_THRESHOLD),
            settings.GUARDRAILS_MODERATION_BACKEND,
            settings.GUARDRAILS_MODERATION_MODEL,
            prompt_version,
        )
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def log_guardrail_findings(
    findings: tuple[Finding, ...], *, phase: str, decision: str
) -> None:
    """Emit one traceable event per finding, never the raw content."""
    request_id = structlog.contextvars.get_contextvars().get("request_id", "unknown")
    for finding in findings:
        log.info(
            "guardrail_triggered",
            phase=phase,
            category=finding.category,
            score=finding.score,
            threshold=finding.threshold,
            policy=finding.policy,
            decision=decision,
            request_id=request_id,
        )


@dataclass(frozen=True)
class InputVerdict:
    blocked: bool
    findings: tuple[Finding, ...]

    @property
    def blocking_categories(self) -> tuple[str, ...]:
        """Stable categories that caused the block, safe to expose to the client."""
        return tuple(
            finding.category
            for finding in self.findings
            if finding.policy == POLICY_EXCEPTION
        )


@dataclass(frozen=True)
class OutputVerdict:
    action: str
    findings: tuple[Finding, ...]


def _pii_categories(text: str) -> tuple[str, ...]:
    return tuple(name for name, pattern in PII_PATTERNS.items() if pattern.search(text))


def validate_input(
    description: str, settings: Settings, checker: ModerationChecker
) -> InputVerdict:
    """Evaluate the description before the prompt is composed."""
    findings: list[Finding] = []
    lowered = description.lower()
    if any(pattern in lowered for pattern in INJECTION_PATTERNS):
        findings.append(Finding("prompt_injection", 1.0, 0.0, POLICY_EXCEPTION))
    findings.extend(
        Finding(f"pii:{category}", 1.0, 0.0, POLICY_EXCEPTION)
        for category in _pii_categories(description)
    )

    signal = checker.check(description)
    threshold = settings.GUARDRAILS_MODERATION_SCORE_THRESHOLD
    score = max(signal.scores.values(), default=0.0)
    if signal.flagged or score >= threshold:
        findings.append(Finding("moderation", score, threshold, POLICY_EXCEPTION))

    blocked = settings.GUARDRAILS_MODE == "enforce" and any(
        finding.policy == POLICY_EXCEPTION for finding in findings
    )
    return InputVerdict(blocked=blocked, findings=tuple(findings))


def is_out_of_scope(result: EstimationResult) -> bool:
    """Whether the result carries the complete safe out-of-scope marker."""
    return (
        result.summary.startswith(OUT_OF_SCOPE_PREFIX)
        and result.confidence_pct == 0
        and not result.phases
        and result.total_duration_weeks == 0
        and result.total_cost_eur == 0
    )


def _result_has_pii(result: EstimationResult) -> bool:
    parts = [result.summary]
    for phase in result.phases:
        parts.append(phase.name)
        parts.extend(phase.assumptions)
    return any(_pii_categories(part) for part in parts)


def validate_output(result: EstimationResult, settings: Settings) -> OutputVerdict:
    """Evaluate semantic content after structural validation."""
    if is_out_of_scope(result):
        return OutputVerdict(
            action=ACTION_ACCEPT,
            findings=(Finding("out_of_scope", 0.0, 0.0, POLICY_FILTER),),
        )

    empty_shape = (
        result.confidence_pct == 0
        or not result.phases
        or result.total_duration_weeks == 0
    )
    if empty_shape:
        return OutputVerdict(
            action=ACTION_REJECT,
            findings=(Finding("out_of_scope_incoherent", 1.0, 0.0, POLICY_EXCEPTION),),
        )

    if _result_has_pii(result):
        return OutputVerdict(
            action=ACTION_REJECT,
            findings=(Finding("pii:output", 1.0, 0.0, POLICY_EXCEPTION),),
        )

    threshold = float(settings.GUARDRAILS_CONFIDENCE_MIN_PCT)
    if result.confidence_pct < threshold:
        action = (
            ACTION_RETRY
            if settings.GUARDRAILS_MODE == "enforce"
            else ACTION_ACCEPT
        )
        return OutputVerdict(
            action=action,
            findings=(Finding("low_confidence", 1.0, threshold, POLICY_FIX),),
        )

    return OutputVerdict(action=ACTION_ACCEPT, findings=())
