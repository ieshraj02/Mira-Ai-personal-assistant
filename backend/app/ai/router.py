"""Model router: decides which provider (and model) handles a request.

Decision inputs, per the spec: request category and complexity, need for live web data,
the user's routing mode, which providers the user has keys for, recent measured reliability
(error rate) and user feedback per provider and category. Rules are defaults, not absolutes:
measured performance can override them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CATEGORIES = (
    "chat",
    "factual",
    "translation",
    "summarization",
    "current_info",
    "coding",
    "math",
    "planning",
    "analysis",
    "research",
)

# Categories Claude is preferred for, and Gemini for. "research" = gather (Gemini) + analyse (Claude).
CLAUDE_FIRST = {"coding", "math", "planning", "analysis"}
GEMINI_FIRST = {"chat", "factual", "translation", "summarization", "current_info"}

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "research",
        re.compile(
            r"\b(research|market (analysis|research)|report on|compare .+ (and|vs\.?|versus)|"
            r"in-depth|deep dive|literature review)\b",
            re.I,
        ),
    ),
    (
        "coding",
        re.compile(
            r"```|\b(code|function|bug|debug|stack ?trace|compile|refactor|python|javascript|"
            r"typescript|rust|java|sql|api|regex|exception|traceback|unit test)\b",
            re.I,
        ),
    ),
    (
        "math",
        re.compile(
            r"\b(prove|proof|integral|derivative|equation|theorem|probability|matrix|solve for)\b|"
            r"\d+\s*[\^*/]\s*\d+",
            re.I,
        ),
    ),
    (
        "planning",
        re.compile(
            r"\b(plan|roadmap|strategy|step[- ]by[- ]step|break (it|this) down|architecture|"
            r"design a|project plan|milestones?)\b",
            re.I,
        ),
    ),
    (
        "translation",
        re.compile(
            r"\b(translate|translation|in (french|spanish|german|hindi|japanese|chinese|arabic|italian|portuguese))\b",
            re.I,
        ),
    ),
    ("summarization", re.compile(r"\b(summari[sz]e|summary|tl;?dr|key points)\b", re.I)),
    (
        "current_info",
        re.compile(
            r"\b(today|latest|current|news|right now|this (week|month|year)|price of|weather|"
            r"score|stock|who won|recent(ly)?|202[4-9])\b",
            re.I,
        ),
    ),
    (
        "analysis",
        re.compile(
            r"\b(analy[sz]e|evaluate|critique|trade-?offs?|pros and cons|explain why)\b", re.I
        ),
    ),
    ("factual", re.compile(r"^(what|who|when|where|which|how (many|much|tall|old|far))\b", re.I)),
]


@dataclass
class Classification:
    category: str
    complexity: float  # 0..1
    needs_web: bool


def classify(text: str) -> Classification:
    t = text.strip()
    category = "chat"
    for name, pat in _PATTERNS:
        if pat.search(t):
            category = name
            break
    words = len(t.split())
    complexity = min(1.0, words / 250)
    if category in CLAUDE_FIRST or category == "research":
        complexity = max(complexity, 0.6)
    if t.count("\n") > 10 or "```" in t:
        complexity = max(complexity, 0.7)
    needs_web = category in ("current_info", "research") or bool(
        re.search(r"\b(search|look up|google|on the web|online|sources?)\b", t, re.I)
    )
    return Classification(category, round(complexity, 2), needs_web)


@dataclass
class ProviderStats:
    """Measured over the user's recent requests (see services.usage.provider_stats)."""

    calls: int = 0
    failures: int = 0
    up: int = 0
    down: int = 0

    @property
    def error_rate(self) -> float:
        return self.failures / self.calls if self.calls else 0.0

    @property
    def satisfaction(self) -> float | None:
        n = self.up + self.down
        return self.up / n if n >= 3 else None


@dataclass
class RouteDecision:
    mode: str
    category: str
    complexity: float
    providers: list[str]  # in order of preference; later entries are fallbacks
    web_search: bool
    collaborate: bool  # Gemini gathers with search, Claude synthesises
    reasons: list[str] = field(default_factory=list)
    limited: str | None = None  # set when a better-suited provider isn't configured


def decide(
    text: str,
    mode: str,
    available: set[str],
    stats: dict[str, ProviderStats] | None = None,
) -> RouteDecision:
    stats = stats or {}
    c = classify(text)
    reasons = [f"category={c.category}", f"complexity={c.complexity}"]

    if mode in ("claude", "gemini"):
        provider = "anthropic" if mode == "claude" else "gemini"
        reasons.append(f"manual mode: {mode} only")
        return RouteDecision(
            mode,
            c.category,
            c.complexity,
            [provider] if provider in available else [],
            web_search=c.needs_web and provider == "gemini",
            collaborate=False,
            reasons=reasons,
        )

    # Automatic mode.
    if c.category in CLAUDE_FIRST or (c.category == "research") or c.complexity >= 0.7:
        preferred = ["anthropic", "gemini"]
    else:
        preferred = ["gemini", "anthropic"]

    # Measured performance can override the default ordering.
    a, b = preferred
    sa, sb = stats.get(a), stats.get(b)
    if sa and sa.calls >= 5 and sa.error_rate >= 0.5 and (not sb or sb.error_rate < 0.5):
        preferred = [b, a]
        reasons.append(f"{a} failing recently ({sa.error_rate:.0%} errors): preferring {b}")
    elif sa and sb and sa.satisfaction is not None and sb.satisfaction is not None:
        if sb.satisfaction - sa.satisfaction >= 0.3:
            preferred = [b, a]
            reasons.append(f"user feedback favours {b} for {c.category}")

    ordered = [p for p in preferred if p in available]
    limited = None
    if preferred[0] not in available and ordered:
        limited = (
            f"{'Claude' if preferred[0] == 'anthropic' else 'Gemini'} would suit this "
            f"{c.category} request best, but no key is configured; using "
            f"{'Gemini' if ordered[0] == 'gemini' else 'Claude'}."
        )
        reasons.append("preferred provider not configured")

    collaborate = c.category == "research" and c.needs_web and {"gemini", "anthropic"} <= available
    if collaborate:
        reasons.append("research: Gemini gathers with Google Search, Claude synthesises")
    web = c.needs_web and bool(ordered) and (collaborate or ordered[0] == "gemini")
    if c.needs_web and ordered and ordered[0] == "anthropic" and not collaborate:
        # Live data needs Gemini's grounding; Claude alone has no web access in MIRA.
        if "gemini" in available:
            ordered = ["gemini", "anthropic"]
            web = True
            reasons.append("needs live web data: Gemini with Search grounding")
    return RouteDecision(
        "auto", c.category, c.complexity, ordered, web, collaborate, reasons, limited
    )
