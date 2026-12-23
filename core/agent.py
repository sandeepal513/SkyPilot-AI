"""Bounded observe -> plan -> validate -> act -> verify loop."""
import time
from dataclasses import dataclass

from core.config import Config
from core.commands import direct_action, single_file_request
from core.executor import Executor
from core.planner import Planner
from core.verifier import completion_is_verified
from memory.database import TaskStore
from safety.permissions import PermissionDenied, Permissions
from safety.validator import validate

MAX_CONSECUTIVE_FAILURES = 3
DENIED = "denied by user"


@dataclass
class RunResult:
    status: str     # answered | completed | needs_clarification | stopped | timeout | step_limit | failed | cancelled
    detail: str = ""


def _describe(action) -> str:
    target = action.args.get("name") or action.args.get("path") or action.args.get("key") or action.args.get("text") or action.args.get("query") or ""
    return f"{action.tool.replace('_', ' ').capitalize()} {target}".strip() + "..."


class Agent:
    def __init__(self, config: Config, planner: Planner, executor: Executor,
                 perms: Permissions, store: TaskStore, observe, learner=None):
        self.config = config
        self.planner = planner
        self.executor = executor
        self.perms = perms
        self.store = store
        self.observe = observe          # callable() -> dict of observations
        self.learner = learner          # optional; learns from each finished task
        self.report = lambda message: None   # progress callback for the UI
        self.step_log = None                 # optional StepLog for the step-by-step record

    def _log_step(self, goal, step, observation, action, ok, message) -> None:
        if self.step_log is not None:
            try:
                self.step_log.record(goal, step, observation, action.tool, action.args, ok, message)
            except OSError:
                pass

    def run(self, goal: str) -> RunResult:
        task_id = self.store.start_task(goal)
        self.executor.events = []
        if self.executor.backend is not None:
            self.executor.backend.goal = goal
        history: list = []
        failures = 0
        last_error = ""
        deadline = time.monotonic() + self.config.deadline_seconds
        result = RunResult("step_limit")
        direct = direct_action(goal)
        single_file = single_file_request(goal)

        def record(step: int, entry: dict) -> None:
            history.append(entry)
            self.store.log_action(task_id, step, entry)

        for step in range(1, self.config.max_steps + 1):
            if self.executor.stop.is_set():
                result = RunResult("stopped")
                break
            if time.monotonic() > deadline:
                result = RunResult("timeout")
                break

            self.report("Thinking...")
            observation = {} if direct else self.observe()
            try:
                raw = direct or self.planner.propose(goal, observation, history)
                action = validate(raw, self.perms)
                if action.tool == "search_chrome" and not direct:
                    raise PermissionDenied("Chrome searches require an explicit search command.")
            except (ValueError, PermissionDenied, OSError) as exc:  # OSError: model server unreachable
                last_error = str(exc)
                record(step, {"tool": "invalid", "args": {}, "ok": False, "message": last_error})
                if direct:
                    result = RunResult("failed", last_error)
                    break
                failures += 1
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    result = RunResult("failed", f"too many invalid proposals (last: {last_error[:200]})")
                    break
                continue

            if action.tool == "answer":
                result = RunResult("answered", action.args["text"])
                break

            if action.tool == "clarify":
                result = RunResult("needs_clarification", action.args["question"])
                break

            if action.tool == "complete":
                if completion_is_verified(history):
                    result = RunResult("completed", str(action.args.get("text", ""))[:1000])
                    break
                record(step, {"tool": "complete", "args": {}, "ok": False,
                              "message": "rejected: no verified successful action yet"})
                failures += 1
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    result = RunResult("failed", "could not verify completion")
                    break
                continue

            if action.tool == "create_file" and single_file:
                previous = next((h for h in history if h["tool"] == "create_file" and h["ok"]), None)
                if previous:
                    result = RunResult("needs_clarification", previous["message"] +
                                       ". I stopped before creating another file.")
                    break
            self.report(_describe(action))
            outcome = self.executor.execute(action)
            record(step, {"tool": action.tool, "args": action.args,
                          "ok": outcome.ok, "message": outcome.message})
            self.report(outcome.message)
            self._log_step(goal, step, observation, action, outcome.ok, outcome.message)
            if outcome.clarify:
                result = RunResult("stopped" if self.executor.stop.is_set() else "needs_clarification",
                                   outcome.message)
                break
            if outcome.message == DENIED:
                result = RunResult("cancelled")
                break
            if direct:
                status = "completed" if outcome.ok else "failed"
                result = RunResult("stopped" if self.executor.stop.is_set() else status, outcome.message)
                break
            failures = 0 if outcome.ok else failures + 1
            if failures >= MAX_CONSECUTIVE_FAILURES:
                result = RunResult("failed", outcome.message)
                break

        self.store.finish_task(task_id, result.status)
        if self.learner is not None:
            self.learner.learn(goal, self.executor.events, result.status)
        return result
