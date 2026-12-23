"""Turns a run result into the sentence the user sees and hears."""


def format_result(result) -> str:
    status, detail = result.status, (result.detail or "").strip()
    if status in ("answered", "completed"):
        return detail or "Done."
    if status == "needs_clarification":
        return detail or "Could you say that again more clearly?"
    if status == "cancelled":
        return "You declined that step, so I stopped."
    if status == "stopped":
        return "Stopped."
    if status == "timeout":
        return "I ran out of time."
    if status == "step_limit":
        return "I could not finish within the step limit."
    if status == "failed":
        return f"I could not do that. {detail}".strip()
    return detail or status
