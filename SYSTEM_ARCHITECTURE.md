# SkyPilot AI | System architecture and operation

**Code review · 23 December 2026 · Windows desktop application**

## 1. What SkyPilot does

SkyPilot turns a typed or spoken request into a sequence of Windows actions. It can open and close applications, enter text, press supported keys, click visible labels, show the desktop, and create files or folders. It can also answer a question or ask for clarification without manipulating the desktop.

The central design decision is to **choose one action at a time**. After each action, SkyPilot reads the desktop again and gives the planner the latest result. This lets it react when a window fails to open or the user changes focus. Each new decision can also add a model request and another screen read.

Two details matter when deciding where to use it. The current configuration sends planning requests to Groq, potentially including text visible on screen. Also, a successful task status means the last recorded action succeeded. It does not establish that every part of the request was fulfilled.

## 2. System architecture

SkyPilot is a modular Python application. The desktop command bar and command-line interface share the same agent, policy checks, Windows tools and local storage. [main.py](main.py) assembles these components in `build_agent()`. The model provider is replaceable through configuration.

```mermaid
flowchart TD
    Voice["Microphone → local Whisper transcription"] --> GUI["PySide6 command bar"]
    GUI --> Worker["Background task"]
    Worker --> Agent["Agent.run"]
    CLI["Command line"] --> Agent
    Agent -->|Simple file or Chrome search| Direct["Local command parser"]
    Direct --> Validate
    Agent --> Observe["Read window titles, cursor and OCR text"]
    Observe -. optional .-> Vision["Groq vision with screenshot consent"]
    Vision -. screen summary .-> Plan
    Observe --> Plan["Planner"]
    Plan <--> Model["Groq text, local Ollama or mock"]
    Plan --> Validate["Validate one JSON action and check permissions"]
    Validate -->|Rejected proposal| Agent
    Validate -->|Desktop action| Exec["Executor checks stop and optional approval"]
    Exec --> Tools["Windows controls and file tools"]
    Exec -->|click_text| Match["Full OCR boxes and UI Automation hit testing"]
    Match -->|Ambiguous| Result
    Match -->|Unique| Preview["Desktop pointer preview and fresh validation"]
    Preview --> Tools
    Tools -->|Step result| Agent
    Tools -->|Direct command outcome| Result
    Validate -->|Answer, clarify or complete| End["Agent checks terminal action"]
    End -->|Completion rejected| Agent
    End --> Result["Return status and reply"]
    Agent -->|Stop, limit or failure| Result
    Agent --> Logs[("SQLite and step logs")]
    Result --> Memory["Update lessons from task events"]
    Memory -. future hints .-> Plan
    Memory -. launch preferences .-> Exec
```

### Responsibilities and source map

| Component | Responsibility |
|---|---|
| [Desktop controller](app.py) and [worker](ui/worker.py) | Accept input, run work off the UI thread, display progress and handle approval dialogs. The controller ignores new commands while busy. |
| [Voice input](voice/speech_to_text.py) and [speech output](voice/tts.py) | Transcribe recorded audio with faster-whisper and speak selected replies through pyttsx3. The current setup records up to eight seconds in English and runs the transcript automatically. |
| [Inventory](tools/inventory.py) and [resolver](core/resolver.py) | Build an application catalog from Start menu shortcuts, Store apps and registry entries. Match requested names using catalog entries, aliases and approximate matching. |
| [Agent](core/agent.py) and [planner](core/planner.py) | Manage task state, gather observations and request one structured action. The prompt includes up to 60 application names, six recent history entries and ten lesson notes. |
| [Model clients](models/llm_client.py) | Provide a common chat interface for Groq, Ollama and the rule-based mock. The mock supports a limited command set for testing. |
| [Validator](safety/validator.py) and [permissions](safety/permissions.py) | Check the action schema, application eligibility, paths, text length, key combinations, click labels and wait duration before dispatch. |
| [Executor](core/executor.py) and [desktop backend](tools/desktop.py) | Apply approval and stop checks, control real Windows sessions, and report each outcome. [File tools](tools/files.py) create items directly. |
| [Verifier](core/verifier.py) and [learner](memory/learning.py) | Check window titles and completion history, then adapt future name matching, timing and launch choices from recorded events. |

## 3. How a command runs

Consider **“Open Notepad and type hello.”** This is an illustrative execution trace, assuming Notepad is in the catalog and the planner selects the expected actions.

| Step | What happens | What SkyPilot can establish |
|---|---|---|
| 1. Receive | The interface submits the text. The agent creates a task record, clears the event list and starts its deadline. | The task has started. |
| 2. Observe | The backend reads the foreground title, up to 15 window titles, the cursor position and up to 30 OCR text items. If OCR fails, the text list is empty. | The planner receives a snapshot of the desktop. |
| 3. Open | The planner proposes `open_application` for Notepad. Policy checks the catalog. The executor tries to focus an existing window, otherwise uses Windows Search with a shortcut fallback when available. | The foreground title contains “Notepad”, ignoring case. |
| 4. Type | The next planning request includes the open result and a fresh observation. Before sending `hello`, the executor checks the foreground title again. | A focus mismatch prevents input. A successful input call does not confirm document contents. |
| 5. Finish | The planner proposes `complete`. The agent checks history, updates the task status, passes events to the learner and returns a reply. | The last logged action succeeded. Saving the document would require a separate action. |

For a request such as **“Create Downloads/notes.txt”**, the executor can skip the editor entirely. It resolves the path under a permitted location and creates the file directly. An existing file is left unchanged and the step returns success with an explanatory message. This distinction matters when the request also specifies new contents.

### Direct commands

[Local command parsing](core/commands.py) handles simple file creation and explicit Chrome searches before observation. These actions still pass validation and approval, and the agent records the result before ending the task. Desktop files skip Explorer. For content requests that require planning, a second file creation on a recognized single-file request stops for clarification.

The [Chrome adapter](tools/browser.py) supplies a fixed Google search URL with an encoded query to the installed Chrome executable. The backend checks for a matching search title instead of sending keys to a page. A timeout means the search was dispatched but remains unconfirmed.

### Limits and recovery

The [current configuration](config.yaml) allows 15 planning steps and a 120-second task deadline. The agent checks time at step boundaries, so an in-progress call can run past the deadline. Three consecutive failures end the task. A successful execution resets the failure counter. Invalid proposals and rejected completion attempts consume steps.

The user can stop work through the desktop controls, the CLI interrupt or the configured `STOP` file. Cancellation is cooperative. It cannot undo earlier actions. With approval enabled, declining a proposed action returns `cancelled`. A clarification ends the current run and returns a question to the interface.

## 4. Data flow and privacy

**Disabling cloud screenshot analysis does not make the current setup offline.** The [configuration file](config.yaml) selects Groq for text planning. The [configuration class](core/config.py) falls back to mock when no provider is specified.

| Path | Current behavior |
|---|---|
| Text planning | `llm.provider: groq` selects `openai/gpt-oss-20b` and requires `GROQ_API_KEY`. Requests can contain the command, app names, window titles, OCR text, cursor location, recent actions and learned hints. |
| Screenshot analysis | `cloud.enabled: false` disables the optional [screen analyst](core/screen_analyst.py). Enabling it also requires consent. The analyst resizes screenshots and reuses the previous analysis when the picture is unchanged. |
| Voice | Transcription happens locally after the model is available. The resulting transcript follows the same planning path as typed text. |
| Local planning | Selecting Ollama with the configured localhost endpoint and keeping screenshot analysis off keeps model inference local. The Ollama service and model must be available. Mock mode needs no model service. |

### What persists under `logs/`

| Record | Purpose |
|---|---|
| `apps.json` | Saved app names and launch information. Refresh using `python main.py --scan` after software changes. |
| [SQLite task store](memory/database.py) · `skypilot.db` | Task goals, statuses, timestamps, action arguments, outcomes and messages. |
| [Command log](memory/command_log.py) and [step log](memory/step_log.py) · `steps.txt` | User-facing command history and detailed execution records. Step records include the window title, cursor, tool arguments and result. |
| `lessons.json` and `what_i_learned.md` | Machine-readable preferences and a readable summary. Repeated search failures can favor direct launch. Focus timeouts can increase wait times within bounds. |
| `consent.json` | Recorded permission for sending screenshots to Groq. |

Learning updates local preferences and planner hints. Model weights remain unchanged. A user can also teach an alias with `python main.py --teach "ldplayer=LDPlayer 9"` if that app resolves in the catalog.

## 5. Target selection and the virtual pointer

The [screen reader](tools/screen.py) captures each display separately, preserving its physical origin. It retains RapidOCR line rectangles and scores locally and reuses results only when the display pixels match the previous scan. The planner sees a bounded selection prioritized by the command. The [resolver](tools/targets.py) uses the full local list. It treats similar spellings and partial lines as suggestions. It checks exact labels against directional hints, nearby text, row alignment, accessible names, parent labels and control types.

The desktop worker requests a turquoise [Qt pointer](ui/pointer.py) on the GUI thread. It converts physical pixels to Qt coordinates, animates to the box center and hides before the next capture. Qt's [input transparency flag](https://doc.qt.io/qt-6/qt.html#WindowType-enum) lets user input pass through. The CLI skips drawing. The desktop bar can hide independently of the worker and return via the tray.

The [Windows adapter](tools/accessibility.py) uses [ElementFromPoint](https://learn.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomation-elementfrompoint) and checks bounds, process, runtime identity, name and enabled state. It runs COM work on a [dedicated MTA thread](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-threading). Before activation, the backend resolves the target again and rejects changed controls or shifted OCR boxes. A final hit test precedes Invoke, Select, Toggle or SetFocus. An unsupported pattern can use a physical click only with explicit configuration. An uncertain invocation stops the task.

### Technology choices

| Approach | Decision |
|---|---|
| Qt overlay and [Windows accessibility actions](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-controlpatternsoverview) | Separate visible pointing from control activation. Ordinary [SendInput](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput) events enter the shared input stream. |
| RapidOCR plus UI Automation | OCR supplies layout and nearby words across applications. Accessibility supplies identities and actions where available. A moderate OCR score requires corroboration from an exact accessible name. |
| Image templates or object detection | Potential future support for icon-only interfaces. Templates depend on theme and scale, and generic object boxes alone cannot distinguish duplicate labels. |
| Cloud vision | Optional context for planning. Network latency and screen privacy make it unsuitable as the final authority for a click. |

## 6. Controls, gaps and recommended improvements

SkyPilot restricts application names and keyboard shortcuts and blocks selected English click labels. File creation is limited to Desktop, Documents and Downloads, with extensions `.txt`, `.md`, `.csv`, `.json` and `.log`. These checks apply to individual actions. The meaning of a click or key still depends on the active application.

| Priority | Finding | Recommended change and verification |
|---|---|---|
| High | Cloud planning can include unrelated visible text. Local logs can retain typed text and file contents. | Show the active provider in the UI, minimize observation fields and redact sensitive arguments in logs. Test outgoing payloads and stored records with synthetic sensitive text. |
| High | A successful `wait` can satisfy the completion check. An existing file can also count as success when requested contents differ. | Require evidence tied to the goal. Add tests for wait-only completion, partial multi-step success and conflicting file contents. |
| High | Voice commands run automatically and `require_approval` is false. Misheard commands can act immediately. | For supervised use, set `voice.auto_run` to false and `require_approval` to true. Test that a declined action produces no desktop change. |
| Medium | Window matching uses a title substring. Two documents can have similar titles. | Track the intended window handle and process, then recheck them before input. Test focus changes between two windows of the same application. |
| Medium | An unexpected exception can bypass `finish_task()` while the interface reports failure. | Finalize task records on exceptional exits and test a simulated provider failure against SQLite. |
| Medium | The planner prompt gives both 500 and 5,000 characters as typing limits. | Derive prompt limits from the same settings used for validation. |

## 7. Verification and scope

The [automated suite](tests/) covers agent decisions, validation, application resolution, file handling, learning, screen analysis, target selection, cancellation, fallback policy and UI behavior. The separate [Windows smoke check](tests/windows_smoke.py) uses a temporary fixture with two identical buttons and different adjacent labels. It restricts activation to the fixture process.

Testing used a local planner and controlled Windows UI. Live Groq and Ollama requests, microphone recognition and mixed-DPI hardware were outside the test scope. OCR can merge or miss text. Performance and accessibility support vary across applications.
