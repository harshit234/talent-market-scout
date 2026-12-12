"""JSON contracts for the two human decisions. These functions never call a provider."""

from .state import PlanReview, Question, ReplySet


def parse_answers(questions: list[Question], payload: object) -> ReplySet:
    allowed = {q.field for q in questions}
    if not isinstance(payload, dict) or not payload or set(payload) - allowed:
        raise ValueError("Answer only the requested fields: " + ", ".join(sorted(allowed)))
    if not all(isinstance(value, str) and value.strip() for value in payload.values()):
        raise ValueError("Each supplied answer must be non-empty text.")
    return ReplySet(asked=tuple(questions), **payload)


def parse_review(payload: object) -> PlanReview:
    review = PlanReview.model_validate(payload)
    if not review.valid():
        raise ValueError(
            "Approve or cancel without changes. To edit, supply a positive target "
            "or a lookback of 1–60 days."
        )
    return review
