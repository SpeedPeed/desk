# desk

A token-efficient MCP server that lets Claude (or any MCP client) operate Windows desktop apps.

desk reads windows through UI Automation and returns them as short text lines, not screenshots.
After each action it returns only what changed in the UI. This keeps token use low and makes each step fast.

![Claude writes a Word page through desk in one act call](demo-word.gif)

Tested on Windows 11 with Notepad, Paint, Explorer, Calculator, Settings, Edge, Teams, Word, VS Code and Autodesk Inventor.

> German setup guide: [ANLEITUNG.md](ANLEITUNG.md)

## Why desk

| What | desk | Typical screenshot loop |
|---|---|---|
| Read a Notepad window | ~1.5 KB of text | ~40–97 KB JPEG (screen at 800–1280 px) |
| Result after 1 click that changed 1 element | 254 bytes (diff) | a new screenshot |
| Read one element by name | ~80 ms | screenshot + vision |
| Server startup | ~270 ms (no MCP SDK) | – |

Numbers come from `desk-bench.py` on one PC (see `desk-bench-last.json`). Your numbers will differ.

Other features:

- **Batched steps.** One `act` call runs a whole sequence: clicks, typing, hotkeys, `waitfor`, `settle`, and `if`/`unless` for optional dialogs.
- **Stable ids.** The same element keeps the same id across calls.
- **Your input wins.** If you move the mouse or type, desk stops the batch.
- **Blue border.** The screen edge pulses blue while Claude works.
- **Background mode** (`bg on`). Many actions run through UI Automation while you keep working.
- **Invisible second monitor** (optional). With the free Virtual Display Driver, Claude can work on a monitor you do not see (`vscreen.py`).

## Tools

| Tool | What it does |
|---|---|
| `ui` | Accessibility tree of the target app as `id role name ="value"` lines. Filter with `win` or `find`. |
| `act` | Runs input steps in order and returns the UI diff. Targets are ui ids, `x,y` or `"name"`. |
| `shot` | Scaled JPEG screenshot, for canvases and text that UI Automation cannot see. |
| `wins` | List of visible top-level windows. |

Example `act` call:

```json
{"steps": ["run notepad", "type Hello\\nWorld", "key ctrl+s", "waitfor \"Save as\"", "type note.txt\\n", "if \"Replace\": click \"Yes\"", "release"]}
```

The full step list is in the `act` tool description in `desk.py`.

## Install

Requires Windows 10/11 and Python 3.11 or newer.

1. Clone this repo.
2. Install the packages:
   ```
   python -m pip install -r requirements.txt
   ```
3. Run the self-check:
   ```
   python desk.py --test
   ```
4. Add the server to Claude Code:
   ```
   claude mcp add --scope user desk -- python "C:\path\to\desk\desk.py"
   ```
   For Claude Desktop, add this to `claude_desktop_config.json` under `"mcpServers"`:
   ```json
   "desk": {"command": "C:\\path\\to\\pythonw.exe", "args": ["C:\\path\\to\\desk\\desk.py"]}
   ```
5. Optional, Claude Code only: add a Stop hook that turns the blue border off at the end of each answer:
   ```
   python "C:\path\to\desk\desk.py" --release
   ```
6. Restart the client. Then try: *"Open Calculator and compute 7 × 6."*

## Safety

> **Warning:** desk controls your real mouse and keyboard. It can see and click everything on your screen.
> Give it only tasks that you would do yourself. Read `desk.py` before you install it.

- desk never types into the Claude window. Keystrokes go only to the window that desk operates.
- Text input uses the clipboard. desk restores text afterwards, but images or files on the clipboard are lost.

## Limits

- Apps that run as administrator cannot be controlled (Windows blocks this).
- CAD canvases, the text area in Word and VS Code, and terminal output are visible only through `shot`.
- Inventor is slow to read (1–19 s per query).

## License

MIT, see [LICENSE](LICENSE).
