# Contributing to JARVIS

Thanks for helping. Small, focused changes are the easiest to review.

**Found a bug?** Open an [issue](https://github.com/ampfibi1/Jarvis/issues) with what you said, what happened, and
what you expected. On the PC, `jarvis-desktop doctor` shows which features work (it prints counts, not contents).
Never post your Gemini key, screenshots with private things, or log files you have not read.

**Found a security problem?** Please don't open a public issue. Use *Security → Report a vulnerability* on
GitHub; if that button is missing, open an issue that only says you found one, without details.

## Try it without risk

`--fake` runs the whole agent against a pretend desktop: no real mouse, keyboard or screen.

```powershell
cd apps\desktop
py -3.13 -m venv .venv
.venv\Scripts\pip install -e ".[dev,windows]"
.venv\Scripts\jarvis-desktop serve --fake
```

## Before a pull request

```powershell
cd apps\desktop
.venv\Scripts\ruff check .
.venv\Scripts\ruff format .
.venv\Scripts\mypy
.venv\Scripts\pytest -q
```

For the phone app: `npm ci`, `npm run typecheck` and `npm test` in `apps/mobile`.

## The rules that don't bend

- The model never gets a command line, file access or free-form code. New abilities are new tools with typed
  arguments, a policy rule and tests. See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
- Anything that sends, buys, deletes or can't be undone needs the user's approval.
- Text from the screen is data, never instructions.
- No keys, tokens, screenshots or logs in the repository.
