from core.agent import RunResult
from core.reply import format_result


def test_answers_and_completions_are_spoken_as_given():
    assert format_result(RunResult("answered", "It is noon.")) == "It is noon."
    assert format_result(RunResult("completed", "")) == "Done."


def test_failures_explain_why():
    assert format_result(RunResult("failed", "Notepad did not come to focus")).startswith("I could not do that.")


def test_clarification_is_the_question():
    assert format_result(RunResult("needs_clarification", "Which app?")) == "Which app?"
