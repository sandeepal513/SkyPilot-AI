"""SkyPilot AI - command-line entry point."""
import argparse
import json
import time

from core.agent import Agent, RunResult
from core.config import load_config
from core.executor import Executor
from core.planner import Planner
from core.reply import format_result
from core.resolver import resolve_app
from memory.database import TaskStore
from memory.command_log import CommandLog
from memory.step_log import StepLog
from memory.learning import Learner
from models.llm_client import build_client
from safety.consent import has_consent, record_consent
from safety.emergency_stop import EmergencyStop
from safety.permissions import Permissions
from tools.inventory import load_catalog, save_catalog, scan_all

CONSENT_KEY = "screenshots_to_groq"


def ask_approval(action) -> bool:
    print(f"\n  Proposed: {action.tool} {action.args}")
    print(f"  Expected: {action.expected_result or '-'}")
    return input("  Approve? [y/N] ").strip().lower() == "y"


def build_screen_analyst(config):
    """Returns a ScreenAnalyst if cloud analysis is enabled and allowed, else None."""
    from core.screen_analyst import ScreenAnalyst
    from models.groq_client import GroqClient, api_key_from_env

    if not config.cloud_enabled:
        return None
    if not has_consent(config.consent_file, CONSENT_KEY):
        print("Screenshots will be sent to Groq (a cloud service) to be analysed.")
        if input("Allow this? [y/N] ").strip().lower() != "y":
            print("Screen analysis is off.")
            return None
        record_consent(config.consent_file, CONSENT_KEY, True)
    client = GroqClient(api_key_from_env(), config.cloud_text_model,
                        config.cloud_vision_model, config.timeout_seconds)
    return ScreenAnalyst(client, config.screenshot_max_width)


def make_observer(backend, analyst):
    def observe():
        obs = backend.observe()
        if analyst is not None and not backend.stopped():
            try:
                obs["screen"] = analyst.analyse()
            except Exception as exc:   # network or API problems must not crash the task
                obs["screen_error"] = str(exc)[:200]
        return obs
    return observe


def build_agent(config, catalog, analyst, approver=ask_approval):
    from tools.desktop import DesktopBackend  # imported here so scan and tests work anywhere

    learner = Learner(config.lessons_file, config.notes_file)
    perms = Permissions(config, catalog, learner)
    stop = EmergencyStop(config.emergency_stop_file)
    backend = DesktopBackend(physical_fallback=config.physical_fallback)
    backend.mouse_commands = config.mouse_commands
    backend.stopped = stop.is_set
    executor = Executor(config, perms, backend, stop, approver, learner)
    names = [e["name"] for e in catalog if e["name"].lower() not in config.blocked_apps]
    divider = None
    client = build_client(config)
    client.stop = stop
    if analyst is not None:
        analyst.client.stop = stop
    if config.provider == "groq":
        from models.groq_planner import build_divider
        divider = build_divider(config, client, stop.is_set)
        divider.primary.stop = stop
    planner = Planner(client, sorted(names, key=str.lower), learner.prompt_notes)
    agent = Agent(config, planner, executor, perms, TaskStore(),
                  make_observer(backend, analyst), learner, divider=divider)
    if divider:
        divider.report = lambda message: agent.report(message)
    agent.step_log = StepLog(config.command_log_file.parent / "steps.txt")
    return agent, stop


def run_once(agent: Agent, stop: EmergencyStop, goal: str, log: CommandLog = None) -> None:
    stop.reset()
    try:
        result: RunResult = agent.run(goal)
    except KeyboardInterrupt:
        stop.trigger()
        print("\nstopped by user")
        return
    except Exception as exc:                 # e.g. Groq unreachable or rate limited
        result = RunResult("failed", str(exc))
    suffix = f" - {result.detail}" if result.detail else ""
    print(f"result: {result.status}{suffix}")
    if result.review:
        print(f"Review: {agent.config.command_log_file.parent / result.review}")
    if log is not None:
        message = format_result(result)
        error = result.detail if result.status == "failed" else ""
        log.record("typed", goal, result.status, message, error, result.review)


def watch(analyst, interval: float) -> None:
    print("Watching the screen. Press Ctrl+C to stop. Only changes are sent to the cloud.")
    try:
        while True:
            r = analyst.analyse()
            if r["changed"]:
                line = f"[{time.strftime('%H:%M:%S')}] {r['summary']}"
                if r["dialog_open"]:
                    line += f"  | DIALOG: {r['dialog_text']}"
                print(line)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nstopped watching")


def main() -> None:
    parser = argparse.ArgumentParser(description="SkyPilot AI")
    parser.add_argument("--scan", action="store_true", help="list installed software and save it")
    parser.add_argument("--find", metavar="TEXT", help="search the saved app list")
    parser.add_argument("--watch", action="store_true", help="live screen analysis (Groq)")
    parser.add_argument("--analyse", action="store_true", help="analyse the screen once (Groq)")
    parser.add_argument("--lessons", action="store_true", help="show what SkyPilot has learned")
    parser.add_argument("--teach", metavar="ALIAS=APP", help='teach a name, e.g. --teach "ldplayer=LDPlayer 9"')
    parser.add_argument("--task", help="run one command and exit")
    parser.add_argument("--history", action="store_true", help="show the command log")
    parser.add_argument("--where", action="store_true", help="show the cursor position and the text on screen")
    args = parser.parse_args()

    config = load_config()

    if args.where:
        import pyautogui
        from tools.desktop import DesktopBackend

        backend = DesktopBackend()
        obs = backend.observe()
        print(f"screen size: {pyautogui.size()}   cursor: {obs.get('cursor')}")
        print(f"active window: {obs.get('active_window')!r}")
        print("text on screen (x, y, text):")
        for item in obs.get("visible_text", [])[:25]:
            print(f"  ({item['x']}, {item['y']})  {item['text']}")
        return

    if args.scan:
        entries = scan_all()
        save_catalog(entries, config.catalog_file)
        print(f"Found {len(entries)} apps. Saved to {config.catalog_file}")
        for e in entries[:25]:
            print(f"  - {e['name']}  [{e['source']}]")
        if len(entries) > 25:
            print(f"  ... and {len(entries) - 25} more (use --find to search)")
        return

    if args.history:
        print(CommandLog(config.command_log_file).tail())
        return

    if args.lessons:
        print(Learner(config.lessons_file, config.notes_file).markdown())
        return

    if args.watch or args.analyse:
        try:
            analyst = build_screen_analyst(config)
        except RuntimeError as exc:
            print(exc)
            return
        if analyst is None:
            print("Screen analysis needs cloud.enabled: true in config.yaml and your consent.")
            return
        if args.analyse:
            print(json.dumps(analyst.analyse(), indent=2, ensure_ascii=False))
        else:
            watch(analyst, config.watch_interval_seconds)
        return

    catalog = load_catalog(config.catalog_file)
    if args.find:
        matches = [e for e in catalog if args.find.lower() in e["name"].lower()]
        for e in matches:
            print(f"  - {e['name']}  [{e['source']}]")
        print(f"{len(matches)} match(es).")
        return
    if not catalog:
        print("No app list found. Run this first:  python main.py --scan")
        return

    if args.teach:
        alias, _, app = args.teach.partition("=")
        res = resolve_app(app, catalog, set(config.blocked_apps))
        if res.entry is None or not alias.strip():
            print(f"Could not teach that: '{app}' is not an installed app.")
            return
        Learner(config.lessons_file, config.notes_file).teach_alias(alias.strip(), res.entry["name"])
        print(f"Learned: '{alias.strip()}' means {res.entry['name']}.")
        return

    try:
        import sys
        if sys.stdin.isatty():
            from getpass import getpass
            from models.session_keys import request_missing
            request_missing(config, lambda label: getpass(label + ": "))
        analyst = build_screen_analyst(config)
        agent, stop = build_agent(config, catalog, analyst)
    except RuntimeError as exc:
        print(exc)
        return
    log = CommandLog(config.command_log_file)
    if args.task:
        run_once(agent, stop, args.task, log)
        return

    print(f"SkyPilot AI: {len(catalog)} installed apps known. Type a command, or 'quit'.")
    print("Stop a running task with Ctrl+C, or create the STOP file from another window.")
    while True:
        try:
            line = input("\nyou> ").strip()
        except KeyboardInterrupt:
            print()
            continue
        except EOFError:
            print()
            break
        if not line:
            continue
        if line.lower() in {"quit", "exit"}:
            break
        run_once(agent, stop, line, log)


if __name__ == "__main__":
    main()
