# Windows Automation: Phase 1 design (Windows Automation Specialist)

> Point-in-time specialist report written on 2026-12-14 during Phase 0/1. Where it disagrees with `docs/ARCHITECTURE.md` (section "Reconciled decisions"), the architecture doc wins.

Scope: Phase 1 only (handoff §11). That means screenshot, active/list windows, focus, mouse and keyboard, and opening allowlisted apps. Everything sits behind a `DesktopAdapter` Protocol and has a fake implementation so the Linux CI box can test it. No network code is in scope here.

## 1. Package versions (checked on PyPI JSON, 2026-12-14)

| Package | Latest | Python 3.13 | Phase 1 use |
|---|---|---|---|
| mss | 10.2.0 (2026-04) | Classifier lists 3.13/3.14. Pure-py wheel | **Use** for screenshots |
| pillow | 13.0.0 (2026-10) | cp313 wheels. requires >=3.11 | **Use** for PNG/JPEG encode and resize |
| pywin32 | 312 (2026-06) | cp313 wheels | Optional. Not needed if we use ctypes |
| comtypes | 1.5.0 (2026-11) | No version classifiers. Pure py3 wheel. **3.13 unverified** | Phase 2 (UIA) |
| pywinauto | 0.6.9 (2025-01) | Classifiers stop at 3.7. **3.13 unverified**. Depends on pywin32 and comtypes | Phase 2 (UIA), not Phase 1 |
| pyautogui | 0.9.54 (2023-05) | Classifiers stop at 3.11. sdist only. Stale | **Do not use** |
| pynput | 1.8.2 (2026-05) | No classifiers. **3.13 unverified** | Not needed |

Pin `mss==10.2.0` and `pillow==13.0.0`. Put both in the `windows` extra, because mss also runs on Linux and the fake does not need them.

## 2. Screenshots
- **mss rather than `ImageGrab`.** mss is faster (BitBlt), handles every monitor (`sct.monitors[0]` is the virtual screen and `[1..n]` are the physical monitors), and has no dependencies. `ImageGrab.grab(all_screens=True)` also works, but it is slower and its per-monitor handling is less explicit. Pillow is used only to encode, and to downscale for the model later.
- **DPI awareness must come first.** Call `SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4)` once, at the very start of `main()` and before any window or screen call. Fall back to `SetProcessDpiAwareness(2)` (shcore). Log the result. Without this, Windows virtualises coordinates at 125/150% scaling, so screenshots and click points disagree.
- **Coordinates.** Once the process is PMv2-aware, mss pixels, `GetWindowRect`, `GetCursorPos` and `SetCursorPos` all use the same physical virtual-desktop pixel space. That space can contain negative origins (for example a monitor to the left of the primary).
- **Click validation.** Read `SM_XVIRTUALSCREEN`, `SM_YVIRTUALSCREEN`, `SM_CXVIRTUALSCREEN` and `SM_CYVIRTUALSCREEN` through `GetSystemMetrics`. Reject any point outside that rectangle. Also reject points that fall in a gap between monitors, using `MonitorFromPoint(..., MONITOR_DEFAULTTONULL)`.
- Return `Screenshot(png: bytes, width, height, origin_x, origin_y, monitor_index, scale=1.0)`. If we downscale for transport, keep `scale` so model coordinates can be mapped back.

## 3. Windows: active, list, focus
**Phase 1: raw ctypes Win32.** It has no dependencies, it is predictable, and it is easy to fake.
- Active window: `GetForegroundWindow`, then `GetWindowTextW` (with `GetWindowTextLengthW`), `GetClassNameW`, `GetWindowRect` and `GetWindowThreadProcessId` to get the pid.
- Process name: `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` followed by `QueryFullProcessImageNameW`. Then take the basename and lowercase it.
- List windows: `EnumWindows` with a `WINFUNCTYPE` callback. Keep a window only if it passes `IsWindowVisible`, has a non-empty title, is not tool-window/cloaked (`DwmGetWindowAttribute DWMWA_CLOAKED=14`) and has no owner. This filters out UWP ghost windows.
- **Focus restrictions.** `SetForegroundWindow` is only honoured if our process is in the foreground, or received the last input, or the foreground lock timeout has expired. Otherwise the taskbar button just flashes. Use these workarounds, in order:
  1. `ShowWindow(SW_RESTORE)` if the window is iconic.
  2. Try `SetForegroundWindow`.
  3. If that fails, send a synthetic ALT down/up via `SendInput`, which counts as "last input", and retry. This is the trick pywinauto and AutoHotkey use.
  4. If it still fails, `AttachThreadInput(our_tid, fg_tid, True)` → `SetForegroundWindow` → detach.

  After each attempt, check whether `GetForegroundWindow() == hwnd` and return `ok/False`. Never loop indefinitely. `AllowSetForegroundWindow(pid)` only lets *another* process take focus, so it does not help us.
- **Focus target is a process name, not a title.** Example: `focus_app("notepad")` → allowlist entry → `exe = "notepad.exe"` → pick the first top-level window whose pid's image basename matches. Titles are attacker-controllable and change with locale.
- **pywinauto (UIA)** is meant for `get_accessibility_tree` and semantic clicks in Phase 2. Its last release was in 2025, it has no 3.13 classifier and COM/threading adds weight, so it stays out of Phase 1. Spike it first. The alternative is comtypes plus `UIAutomationCore` directly.

## 4. Mouse and keyboard
**Use `SendInput` via ctypes.** Define the `INPUT`/`MOUSEINPUT`/`KEYBDINPUT` structs with the correct union size, so that `sizeof(INPUT)==40` on x64.
- Mouse: `SetCursorPos(x, y)` (physical, PMv2) followed by `SendInput` LEFTDOWN/UP. Scrolling uses `MOUSEEVENTF_WHEEL` with ±120 per notch, clamped to N≤20. Double-click sends two clicks inside `GetDoubleClickTime`.
- **Unicode typing, including Bangla:** `KEYEVENTF_UNICODE` with `wVk=0, wScan=ord(ch)`, sending a down and an up for each UTF-16 code unit. Characters outside the BMP need surrogate pairs. Iterate over `text.encode('utf-16-le')`. Bangla conjuncts are ordinary code-point sequences, and the target app's shaping engine renders them. This works without a Bangla keyboard layout installed. Cap length (≤2000 chars) and pace in chunks of about 5 ms. Translate `\n` to VK_RETURN.
- Hotkeys use a VK allowlist (`ctrl, alt, shift, win, enter, tab, esc, a–z, 0–9, F1–F12, arrows`). Block `win+r`, `ctrl+alt+del` (it cannot be sent anyway) and `win+l` in policy. Modifiers are always released in a `finally`.
- **UIPI.** A medium-integrity process cannot inject input into an elevated (admin) window. `SendInput` silently drops the events, but it still returns the count. Detect this up front: `OpenProcessToken` + `GetTokenInformation(TokenElevation)` on the target pid. If access is denied or the target is elevated, return a `TargetElevated` error. **Never run the agent elevated** to work around this. The same rule covers UAC/secure desktop, which can never be driven.
- **Failsafes in our own adapter.**
  - A global kill switch that is always checked before each input event. It is a `threading.Event` set by the stop API, by Ctrl+C, and optionally by a pyautogui-style "cursor in top-left corner" check.
  - Per-action rate limit.
  - A "foreground must still be the expected hwnd" check before typing.
- Why not pyautogui: stale, no Unicode typing (`write` is VK-based), and it ships its own DPI and failsafe assumptions. Why not pynput: built for listeners and unnecessary here.

## 5. Opening allowlisted apps
- **No `shell=True`, no `os.startfile`.** `os.startfile` is a ShellExecute that resolves file associations and URLs, and it returns no pid. Use `subprocess.Popen([abs_exe, *fixed_args], shell=False, close_fds=True, creationflags=CREATE_NEW_PROCESS_GROUP)`. Accept no user-supplied args in Phase 1.
- The allowlist lives in config and maps an id to a list of candidate absolute paths plus the expected process name. Expand only `%SystemRoot%`, `%ProgramFiles%`, `%ProgramFiles(x86)%` and `%LOCALAPPDATA%`. Never search `PATH`.
  - `notepad`: `%SystemRoot%\System32\notepad.exe`. On Win11 it is a stub that launches the Store Notepad, so the **pid differs**. Match it by process name `notepad.exe` with a wait and poll.
  - `calc`: `System32\calc.exe` launches `CalculatorApp.exe`, which is a UWP app hosted under `ApplicationFrameHost.exe`. Focus by window class `ApplicationFrameWindow` plus the title. Recommend **dropping calc from the Phase 1 test path**.
  - `chrome`: `%ProgramFiles%\Google\Chrome\Application\chrome.exe`, then `%LOCALAPPDATA%\...`.
  - `edge`: `%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe`.
  - `explorer`: `%SystemRoot%\explorer.exe`, with no args.
- The first existing candidate wins. Resolve it with `Path.resolve()`, then confirm it is still under an allowed root, which blocks junction tricks. After launch, poll (≤10 s) for a window owned by the expected process name, then focus it.

## 6. Adapter interface (`jarvis_desktop/tools/desktop.py`)
```python
@dataclass(frozen=True)
class Rect: left:int; top:int; right:int; bottom:int
@dataclass(frozen=True)
class WindowInfo: hwnd:int; title:str; class_name:str; pid:int; process_name:str; rect:Rect; is_elevated:bool|None
@dataclass(frozen=True)
class Screenshot: png:bytes; width:int; height:int; origin_x:int; origin_y:int; monitor:int

class DesktopAdapter(Protocol):
    def virtual_screen(self) -> Rect: ...
    def monitors(self) -> list[Rect]: ...
    def capture(self, monitor: int = 0) -> Screenshot: ...        # 0 = all
    def active_window(self) -> WindowInfo | None: ...
    def list_windows(self) -> list[WindowInfo]: ...
    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> bool: ...
    def launch(self, exe: Path, args: Sequence[str] = ()) -> int: ...  # pid
    def mouse_move(self, x: int, y: int) -> None: ...
    def mouse_click(self, x: int, y: int, button: Literal["left","right","middle"]="left", count: int = 1) -> None: ...
    def mouse_scroll(self, x: int, y: int, notches: int) -> None: ...
    def type_text(self, text: str) -> None: ...
    def press_keys(self, keys: Sequence[str]) -> None: ...          # hotkey chord
```
- `Win32DesktopAdapter` (ctypes + mss) is imported only when `sys.platform == "win32"`.
- `FakeDesktopAdapter` records calls in a list, has a configurable virtual screen with negative origins and two monitors, scripted windows, and returns a tiny PNG. It is used by every unit test.
- Validation lives **above** the adapter in `security/` (Pydantic args, bounds check against `virtual_screen()`, allowlist, kill switch, elevation check), so it can be fully tested on Linux.

## 7. Manual acceptance on a real Windows 11 machine
1. At 100%, 125% and 150% scaling, with two monitors one of which is left of the primary: the `capture(0)` size equals the virtual screen, and a click on a known pixel (the Notepad title bar) lands precisely.
2. A click outside the virtual screen, or in a monitor gap, is rejected and logged.
3. `open_application notepad` → Notepad window found by process name, then focused (Win11 Store Notepad pid mismatch handled).
4. Focus Notepad while another app (a browser) has focus and the agent console is in the background. Confirm that the ALT fallback works and that failure is reported, not hung.
5. Type `Hello আমি বাংলা লিখছি 😀` into Notepad and verify it is exact (BMP, Bangla conjuncts and a surrogate pair).
6. Run an elevated Notepad and confirm that typing returns `TargetElevated` with no input delivered.
7. A hotkey allowlist test: `ctrl+a` works, `win+r` is rejected.
8. The kill switch during a 2000-char type stops within ≤100 ms and modifiers are not stuck.
9. Chrome and Edge are found via their absolute paths, and a non-allowlisted id is rejected.
10. Lock the screen or trigger a UAC prompt: actions fail cleanly.
11. `pip install` of the pinned set on CPython 3.13 x64 succeeds, and a pywinauto/comtypes import smoke test runs (Phase 2 readiness).

## Risks and open questions
- pywinauto's support for 3.13 is unverified, and the project looks slow-moving. Before Phase 2, decide between pywinauto and direct comtypes UIA.
- Windows Defender or other AV may flag `SendInput`-based agents once packaged with PyInstaller. Unverified.
- Struct layouts and the focus workaround have only been exercised against fakes here. Everything in §7 is unverified until it runs on hardware.
