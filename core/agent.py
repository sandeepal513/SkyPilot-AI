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
    review: str = ""


def _describe(action) -> str:
    target = action.args.get("name") or action.args.get("path") or action.args.get("key") or action.args.get("text") or action.args.get("query") or ""
    return f"{action.tool.replace('_', ' ').capitalize()} {target}".strip() + "..."


class Agent:
    def __init__(self, config: Config, planner: Planner, executor: Executor,
                 perms: Permissions, store: TaskStore, observe, learner=None, divider=None):
        self.config = config
        self.planner = planner
        self.divider = divider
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
        review = None
        if self.config.log_screens and not self.executor.stop.is_set():
            from memory.screen_log import ScreenLog
            try:
                review = ScreenLog(self.config.command_log_file.parent, goal,
                                   self.executor.stop.is_set, self.config.screen_interval)
            except (OSError, RuntimeError) as exc:
                self.report(f"Screen logging unavailable ({type(exc).__name__})")
        try:
            result = self._run(goal, review)
        except KeyboardInterrupt:
            self.executor.stop.trigger()
            result = RunResult("stopped")
        except Exception as exc:
            if not review:
                raise
            result = RunResult("failed", str(exc))
        if review:
            if self.executor.stop.is_set():
                result = RunResult("stopped")
            review.frame("End", result.status)
            review.finish(result.status, result.detail)
            result.review = review.relative
        return result

    def _run(self, goal, review):
        task_id = self.store.start_task(goal)
        self.executor.events = []
        self.executor.created_file = None
        self.executor.editing_file = None
        if self.executor.backend is not None:
            self.executor.backend.goal = goal
        history: list = []
        failures = 0
        last_error = ""
        deadline = time.monotonic() + self.config.deadline_seconds
        result = RunResult("step_limit")
        direct = direct_action(goal)
        single_file = single_file_request(goal)
        objectives = []
        index = start = 0
        prior_screen = None
        rechecked = False
        # Exact commands have a validated local tool. Its own screen probes drive
        # navigation; a language model must not rewrite the user's query or path.
        if self.divider and not direct and not self.executor.stop.is_set():
            self.report("Planning the command...")
            try:
                objectives = self.divider.divide(goal)
            except RuntimeError as exc:
                status = "stopped" if self.executor.stop.is_set() else "failed"
                self.store.finish_task(task_id, status)
                return RunResult(status, str(exc))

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

            self.report(f"Step {index+1}/{len(objectives)}: {objectives[index]}" if objectives else "Thinking...")
            observation = {} if direct else dict(self.observe())
            if not direct:
                snapshot = (observation.get("active_window"), observation.get("visible_text"),
                            observation.get("open_windows"))
                if prior_screen is not None:
                    observation["screen_changed"] = snapshot != prior_screen
                prior_screen = snapshot
                if rechecked:
                    observation["rechecked"] = True
                if self.executor.stop.is_set() or time.monotonic() > deadline:
                    result = RunResult("stopped" if self.executor.stop.is_set() else "timeout")
                    break
            try:
                if objectives:
                    plan = {"steps": objectives, "current": objectives[index], "number": index + 1,
                             "current_history": history[start:][-6:]}
                    raw = self.planner.propose(goal, observation, history, plan=plan)
                else:
                    raw = direct or self.planner.propose(goal, observation, history)
                action = validate(raw, self.perms)
                if action.tool in ("search_chrome", "type_chrome", "search_edge", "take_photo", "create_project") and not direct:
                    raise PermissionDenied("This action requires an explicit user command.")
            except RuntimeError as exc:
                result = RunResult("stopped") if self.executor.stop.is_set() else RunResult("failed", str(exc))
                break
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

            if self.executor.stop.is_set() or time.monotonic() > deadline:
                result = RunResult("stopped" if self.executor.stop.is_set() else "timeout")
                break

            if action.tool == "answer":
                if index + 1 < len(objectives):
                    result = RunResult("needs_clarification", "The executor answered before finishing the plan.")
                    break
                result = RunResult("answered", action.args["text"])
                break

            if action.tool == "clarify":
                if (not direct and not rechecked and step < self.config.max_steps
                        and not (observation.get("screen") or {}).get("dialog_open")):
                    self.report("Checking the screen again...")
                    rechecked = True
                    time.sleep(.35)
                    continue
                result = RunResult("needs_clarification", action.args["question"])
                break

            if action.tool == "complete":
                if completion_is_verified(history[start:]) and (not objectives or any(
                        h["ok"] and h["tool"] != "wait" for h in history[start:])):
                    if index + 1 < len(objectives):
                        rechecked = False
                        index += 1
                        start = len(history)
                        failures = 0
                        continue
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
            rechecked = False
            self.report(_describe(action))
            if review:
                review.frame(f"Step {step} / Before / {action.tool}", _describe(action)[:250])
            outcome = self.executor.execute(action)
            if review:
                state = "OK" if outcome.ok else "Failed"
                review.frame(f"Step {step} / After / {action.tool} / {state}", outcome.message)
            record(step, {"tool": action.tool, "args": action.args,
                          "ok": outcome.ok, "message": outcome.message})
            self.report(outcome.message)
            self._log_step(goal, step, observation, action, outcome.ok, outcome.message)
            if self.executor.stop.is_set():
                result = RunResult("stopped")
                break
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
            if outcome.ok and action.tool != "wait" and step < self.config.max_steps:
                settle = getattr(self.executor.backend, "wait_for_screen", None)
                if settle and not self.executor.stop.is_set():
                    self.report("Checking the updated screen...")
                    settle()
            failures = 0 if outcome.ok else failures + 1
            if failures >= MAX_CONSECUTIVE_FAILURES:
                result = RunResult("failed", outcome.message)
                break

        self.store.finish_task(task_id, result.status)
        if self.learner is not None:
            self.learner.learn(goal, self.executor.events, result.status)
        return result
