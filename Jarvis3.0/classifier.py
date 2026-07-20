from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from normalizer import CommandProfile


class Route(str, Enum):
    SESSION_CONTEXT = "session_context"
    INSTANT = "instant"
    CHAT_SMALL = "chat_small"
    PLANNER_SMALL = "planner_small"
    REASONING_LARGE = "reasoning_large"
    CLARIFY = "clarify"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    reason: str
    model_role: str | None = None


def classify_command(profile: CommandProfile) -> RouteDecision:
    if profile.intent == "empty":
        return RouteDecision(
            Route.CLARIFY,
            "No command text was provided.",
        )

    if profile.intent == "blocked_unsafe":
        return RouteDecision(
            Route.BLOCKED,
            "The request targets protected system data or permanent deletion.",
        )

    if profile.intent == "save_location_missing":
        return RouteDecision(
            Route.CLARIFY,
            "A save filename was provided without a destination folder.",
        )

    if profile.intent == "file_move_ambiguous":
        return RouteDecision(
            Route.CLARIFY,
            "The source filename was provided without its folder.",
        )

    if profile.needs_context or profile.intent == "context_reference":
        return RouteDecision(
            Route.SESSION_CONTEXT,
            "The request refers to session memory.",
        )

    if profile.deterministic and not profile.ambiguous:
        return RouteDecision(
            Route.INSTANT,
            "All requested actions have deterministic handlers.",
        )

    if profile.intent in {"greeting", "general_question"}:
        return RouteDecision(
            Route.CHAT_SMALL,
            "The request needs a brief conversational answer, not desktop planning.",
            model_role="chat",
        )

    if profile.complexity_hint == "heavy" or profile.intent == "heavy_reasoning":
        return RouteDecision(
            Route.REASONING_LARGE,
            "The request involves coding, document analysis, comparison, or bulk organization.",
            model_role="reasoning",
        )

    if profile.ambiguous and profile.intent == "unknown":
        return RouteDecision(
            Route.CLARIFY,
            "The request is too short or ambiguous to route safely.",
        )

    return RouteDecision(
        Route.PLANNER_SMALL,
        "The request needs interpreted desktop planning but not heavy reasoning.",
        model_role="planner",
    )


def format_routing_report(
    profile: CommandProfile,
    decision: RouteDecision,
) -> str:
    actions = ", ".join(profile.actions) if profile.actions else "none"
    constraints = (
        ", ".join(profile.constraints)
        if profile.constraints
        else "none"
    )
    entities = (
        ", ".join(f"{key}={value!r}" for key, value in profile.entities.items())
        if profile.entities
        else "none"
    )

    return "\n".join(
        (
            "[Command Distiller]",
            f"  Normalized : {profile.normalized_text}",
            f"  Summary    : {profile.summary}",
            f"  Intent     : {profile.intent}",
            f"  Actions    : {actions}",
            f"  Entities   : {entities}",
            f"  Constraints: {constraints}",
            f"  Context    : {'required' if profile.needs_context else 'not required'}",
            f"  Risk       : {profile.risk_level}",
            f"  Complexity : {profile.complexity_hint}",
            f"  Route      : {decision.route.value}",
            f"  Reason     : {decision.reason}",
        )
    )
