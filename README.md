# SkyPilot AI

A Windows desktop assistant. You type a command; it finds the app you named, opens or closes it,
checks the result, and learns from each task.

## Setup (Windows 10/11, PowerShell)

    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    python main.py --scan          # list installed apps and save them

## Desktop app (command bar)

    python app.py

A small command bar appears at the top middle of the screen.

- Type a command and press **Enter**. The answer appears under the bar, and the task runs.
- Tap the **mic**, speak, and tap again to stop (or wait for the time limit). The words appear in the bar,
  the command runs, and the answer is spoken aloud.
- **■** (or **Esc** while a task runs) stops the current task.
- **×** stops work and exits SkyPilot, returning control to the terminal. If a worker
  stays blocked for two seconds, SkyPilot exits immediately and its last log entry may be incomplete.
  To keep working in the background, use **Hide SkyPilot** in the tray menu.
- **Esc** otherwise clears the answer or the text. Drag the bar by its edge to move it.
- Voice uses faster-whisper, which downloads its model once (about 150 MB for `base`). Set `voice.language: si`
  for Sinhala, or `""` to detect the language.
- Speech output uses the Windows voices through pyttsx3. Set `ui.speak_typed_answers: true` to hear typed answers too.

## Commands

| Command | What it does |
|---|---|
| `python main.py` | Interactive mode: type commands such as `open notpad and type "hello"` |
| `python main.py --task "close notepad"` | Run one command and exit |
| `python main.py --find word` | Search the installed-app list |
| `python main.py --teach "ldplayer=LDPlayer 9"` | Teach a name the agent should understand |
| `python main.py --lessons` | Show what SkyPilot has learned |
| `python main.py --analyse` | Analyse the current screen once (Groq, needs consent) |
| `python main.py --watch` | Live screen analysis; prints a line when the screen changes (Ctrl+C to stop) |

## Desktop files and Chrome searches

- `create a file in desktop` creates one empty `New File.txt` without opening Explorer.
  Repeating the command leaves the existing file unchanged. To choose a different
  name, try `create a file named "Daily notes.txt" on my desktop`.
- `open Google Chrome and search for dollar to LKR` sends the query directly to
  Google in a Chrome tab. It works with Chrome open or closed and leaves the current
  page's keyboard controls alone. SkyPilot checks the results title for up to ten
  seconds and reports uncertainty without resubmitting if it cannot confirm the tab.

These simple commands use local parsing and the usual permission and approval
checks. They skip OCR and model planning. Chrome searches require Google Chrome
in the app catalog and send the query to Google.

## Clicking a visible control

Run `pip install -r requirements.txt` to include the Windows UI Automation bridge.
Try these commands in the desktop bar. Mock mode accepts quoted click labels.

    click "Save"
    click "Edit" near Saturn
    click "Edit" in the row with Saturn
    click "Open" leftmost

The turquoise pointer previews the selected location without taking input. The CLI
uses the same resolver and activation path without drawing an overlay. SkyPilot scans
all displays locally, compares full labels, and checks Windows control names and
bounds. If several candidates remain, repeat the command with a direction or nearby
label. If a label is obscured, move or hide the bar and try again.

With `desktop.mouse_commands: true` in config.yaml, both the command bar and CLI
move the real pointer for screen clicks, app launches, switching and closing,
Chrome searches and Show desktop. Keep the taskbar visible. Grouped icons,
hidden buttons or missing labels can interrupt a command. Text, key commands
and confirming a name or search still use field or keyboard input.

With mouse commands disabled, general clicks use Windows accessibility actions.
Some games, canvas UIs and custom controls expose no usable action. In that case
SkyPilot asks you to click manually. Setting `desktop.physical_fallback: true`
explicitly permits moving the real mouse for a verified target without a supported
action. Ambiguous targets and failed invocations still stop. Keyboard input, Start
search and window focus share your Windows session in both modes.

## Stopping a task

Click the red **Stop** button during a task, or press Escape while the command
bar has focus. The bar stays open and accepts another command once Ready appears.
The ? button quits SkyPilot. In the interactive terminal, Ctrl+C cancels a
running command and returns to the prompt. Use `quit` to exit.

A request already sent to a provider may finish after cancellation. SkyPilot
discards its response. Actions already completed are left in place.

## Reviewing a command

Open `logs/command_log.txt` and find the command's `review` entry. The path
is relative to `logs`. Open `logs/commands/<timestamp>_<id>/index.html` in a
browser to see the command, time, active window, action results and screenshots.
Click any screenshot for its full resolution. Each run has a separate folder.

Local capture is enabled in config.yaml under `screen_log`. SkyPilot saves
JPEG images of all monitors at start, before and after each tool action, and
at the end. During work it also samples every `interval_seconds` (default 1)
and skips unchanged images. Stop ends capture. Set `enabled: false` in that
section and restart to disable it. These files stay on disk until you remove
them. They can contain private information from any open window. Keep the
logs folder private and exclude it from shared archives.

## Live screen feedback

During a task, SkyPilot checks the active window and visible controls. After
model-directed input it samples the foreground image locally for up to 1.25
seconds, then reads the screen again before deciding what to do next. It does
not continuously record your desktop. Screenshot uploads are separately opt-in.
Groq can receive OCR text and window titles for multi-step tasks.

Recognized file, folder and Chrome commands use local controls directly.
For example, `open chrome and search dolor to lkr` checks for Chrome's internal
profile picker, uses the only profile or a unique Windows account name match,
then waits for the address bar. If several profiles remain ambiguous it asks.
An existing blank tab is reused. A page already in use gets a separate tab.
The defaults are Windows 11, Desktop, New Folder and New File.txt.

## Visible creation in File Explorer

Try `create a folder in download named Projects` or `create a file in Downloads`.
With `desktop.explorer_creation: true` in config.yaml, SkyPilot moves the real
mouse to File Explorer on the taskbar, clicks the sidebar location, then clicks
New and Folder or Text Document. It sets the name and checks the result.
Keep Explorer pinned to the taskbar and the destination visible in the sidebar.
This workflow expects English Windows 11 controls. If interrupted after clicking
the menu item, check for a default-named item before trying again.

Explorer follows Windows' configured Downloads, Desktop and Documents locations,
including redirected OneDrive folders. Try `create a file in document folder`.
Nested destinations use the address bar. After navigation, files with content
or other supported extensions use an exclusive file write to avoid overwrites.
To use direct creation for everything, set
`desktop.explorer_creation` to false.

## Using a model

Launch `python app.py` or run `python main.py` in an interactive terminal.
Enter missing keys once at the masked startup prompts. SkyPilot saves them in
plaintext in the ignored `.env` beside `config.yaml` and reads it on startup.
You can also copy `.env.example` to `.env` and fill it in yourself. Existing
environment variables take precedence. Keep `.env` private and exclude it
from archives. Never paste keys into the command bar, which records task history.

1. `GROQ_PLANNER_KEY_1` divides the original command into ordered objectives.
   It receives the command and planning instructions only.
2. `GROQ_PLANNER_KEY_2` chooses one action at a time using the plan, current
   OCR, window titles and action results. It also handles optional screenshot
   analysis and retries planning if the first key fails.

Use distinct keys. Restart after editing. If both planning attempts fail,
SkyPilot stops before executing any actions. Local providers skip cloud planning.

- **Local (no internet):** install Ollama, run `ollama pull qwen2.5:3b`, set `llm.provider: ollama`.
- **Groq (cloud):** add both Groq keys to `.env` and set `llm.provider: groq` or `cloud.enabled: true`.
  Groq's model names change over time. If a model is retired, update `cloud.text_model` or
  `cloud.vision_model` from console.groq.com/docs/models.
- **Mock:** a rule-based stand-in for testing the pipeline with no AI at all.
  This project's YAML currently selects Groq.

## Screen analysis and privacy

- Screenshot uploads are off unless `cloud.enabled: true`. The first time it runs, SkyPilot asks for
  your permission and records the answer in `logs/consent.json`. Delete that file to withdraw it.
- Cloud analysis uses a resized in-memory image. Local review screenshots are controlled separately by `screen_log.enabled`.
- With cloud analysis enabled, a screenshot is sent only when the picture has changed, which keeps API use low.
- Screenshots can show private content. Don't use cloud analysis while sensitive windows are open.
  The agent cannot yet blur or redact them automatically.
- Groq text planning can receive window titles and recognized text from any monitor
  even with screenshots disabled. Use mock or localhost Ollama for local planning.

## What SkyPilot learns

After each task it updates `logs/lessons.json` and writes a readable summary to
`logs/what_i_learned.md`. It learns:

- **Names:** after a successful task, the typos you used are saved as aliases (for example "notpad" means Notepad).
- **Launch route:** if Start-menu search misses an app twice and the shortcut works, it opens that app from the shortcut.
- **Timing:** it waits longer when searches or focus changes are slow, within fixed limits (search 0.6–3 s, focus 4–15 s).
- **Close problems:** apps that don't close on the first try are noted, so you can check for save prompts.

Learning can only change these preferences. It cannot add apps, unblock apps, or change the safety rules.
Lessons are shown to the model as hints, never as instructions.

## Safety

- The model only proposes JSON actions. Code checks every action against the installed-app list,
  the blocked list and the key/text rules. Model output is never run as code.
- Actions run without a yes/no prompt (`require_approval: false`). Set it to `true` to be asked before each action.
- Folders can be created only in Desktop, Documents or Downloads. Nothing is ever deleted or overwritten.
- Input is sent only when the target window is in focus, checked immediately before each action.
- Stop with Ctrl+C, by creating a file named `STOP` from any process, or by moving the mouse to a screen corner.
- Blocked by default: Command Prompt, PowerShell, Registry Editor, Task Manager, Settings, terminals.

## Tests

    python -m pytest -q

The automated suite uses fake actions. For a separate live Windows check, run
`python tests/windows_smoke.py` on a quiet desktop and leave the mouse still.
It runs local OCR and the mock planner, and only permits activation in its test window.

## Known limits

- Windows Search launches its selected result with Enter. Use direct launch for catalog entries with shortcuts.
- The agent checks window focus and action success. It doesn't yet read document text to confirm content.
- OCR can miss, merge or split labels. The resolver avoids guessing a word's position inside a longer line.
