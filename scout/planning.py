"""Deterministic scope parsing and reviewable title alternatives."""

from .state import HiringRequest, JobsQuery, ReplySet

# Explicit alternatives keep the proposed plan small and reviewable.
ALTERNATIVES = {
    "data analyst": "analytics specialist",
    "software engineer": "software developer",
    "software developer": "software engineer",
    "machine learning engineer": "ML engineer",
    "ml engineer": "machine learning engineer",
    "ai engineer": "artificial intelligence engineer",
    "backend developer": "backend engineer",
    "frontend developer": "frontend engineer",
    "registered nurse": "RN",
}


def proposed_queries(request: HiringRequest, days: int) -> tuple[JobsQuery, ...]:
    if not request.role or not request.location:
        raise ValueError("A search requires both role and location.")
    role = request.role
    alternative = ALTERNATIVES.get(role.casefold())
    queries = [JobsQuery(title=role, location=request.location, days=days)]
    if alternative:
        queries.append(JobsQuery(title=alternative, location=request.location, days=days))
    if days < 60:
        queries.append(JobsQuery(title=role, location=request.location, days=60))
    # Apply explicit title terms on every round, including alternatives.
    if request.seniority or request.work_mode:
        scoped = []
        for query in queries:
            words = query.title.casefold().split()
            terms = [
                t
                for t in (request.seniority, request.work_mode)
                if t and t.casefold() not in words
            ]
            scoped.append(query.model_copy(update={"title": " ".join([query.title, *terms])}))
        return tuple(scoped)
    return tuple(queries)


def interpret(raw: str, answers: tuple[ReplySet, ...]) -> HiringRequest:
    # Small rule-based parser for "role, location" and the demo ambiguity cases.
    role, _, location = raw.partition(",")
    for answer in answers:
        role = answer.role or role
        location = answer.location or location
    role, location = role.strip(), location.strip()
    vague = {
        "",
        "?",
        "any",
        "anything",
        "anywhere",
        "unsure",
        "not sure",
        "unknown",
        "i don't know",
        "idk",
        "no idea",
        "whatever",
    }
    return HiringRequest(
        role=None if role.casefold() in vague | {"engineer"} else role,
        location=None if location.casefold() in vague | {"texas"} else location,
    )
