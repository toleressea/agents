# <Your game> extension for unity-cli

The `tol:unity-cli` skill reads this file before it drives the Editor in this repo. This example is cut down from the one I use for my own game. Replace every line with your project's facts. All paths are relative to the repo root.

## Our commands

- `unity command --tag mygame` lists the game's own `mg_*` commands. They are `[CliCommand]` statics in `Assets/Scripts/Automation/`. The rules for writing one are in that folder's `AGENTS.md`.
- In a running player, poll `mg_state` until it reports the state you need. Take screenshots with `mg_screenshot`, because players have no `capture`.

## Test gate

Run it before a push, not before each commit:

`unity command editor save_all --result-only`, then `unity command test run --mode editor --result-only --timeout 1500`.

PlayMode tests are not part of the gate.

## Builds

- Development build: `--profile-name "Local Dev"`.
- Android: build only with `scripts/build_android.py`, which uses a copy of the project. Never switch an open Editor to the Android target. It imports every asset again and blocks everyone who uses that Editor.

## When a call times out

Run `pwsh scripts/why_stuck.ps1` before you retry. It names an open dialog, or says that a compile or test run is in progress.
