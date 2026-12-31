---
name: unity-cli
description: Drive a running Unity Editor or development player from the terminal through the Unity CLI and com.unity.pipeline. Compile, run tests, run C#, enter Play mode, take screenshots, read the console, build, handle dialogs and timeouts, and use the project's own commands. Use whenever you need live Editor state or Editor actions on a Unity project rather than inferring from source alone. Adds field-tested rules and the project's own rules to Unity's unity-pipeline skill. Requires the Unity Editor open with the project.
---

# Unity CLI

Three layers, each read before you run a command:

1. **Unity's `unity-pipeline` skill** is the command reference: command shape, the edit loop, `script eval` / `script run`, Play mode, capture, exit codes. Unity maintains it for the installed CLI, so this skill does not repeat it. Missing: ask the operator to run `unity skill install claude-code --skill unity-pipeline`. After a CLI update, refresh it with the same command and `--yes`. No `unity` on PATH: `winget install --id Unity.CLI -e` on Windows.
2. **This skill**: rules that hold in any project and are easy to get wrong.
3. **The project's extension**: check the repo root (`git rev-parse --show-toplevel`) for `.agents/tol/unity-cli/README.md`. When it exists, read it. It names the project's own commands, test gate, builds and helper scripts. Where it differs from layers 1 and 2, it wins.

A command name that fails as unknown was probably renamed: `unity command --query <term>` finds the current one.

## Before anything

- **The Editor is open on this project.** `unity status --until-ready` waits for it, through a domain reload too, but it reports `ready` while a compile still runs: after a recompile, poll `script recompile_status`. Both `completed` and `up_to_date` end the wait. Compare the status value, because a search for `failed` also matches `"failed": false`.
- With two Editors open (main checkout and a worktree), pass `--project-path <checkout>` on every call.
- **Always pass `--result-only` to `unity command`** (`unity status` and calls with `--detach` reject it). The default envelope can read as success for a call that failed, for example a test run whose filter matched nothing.
- `unity command editor set_auto_tick --enabled true` keeps the Editor compiling and ticking while it is not the focused window.

## Project commands and running players

- A project can add its own commands as `[CliCommand]` statics. `unity command --tag <tag>` lists the ones with that tag. They exist in the Editor and in development builds only.
- Put a project command's own flags after `--`, because a name such as `--port` clashes with the CLI's global flag: `unity command <project command> -- --port 7777`. Do not use `--` with built-in commands: a `test run` with it started nothing.
- A development build runs its own server: `unity command --runtime-path <build folder> <command>`. Players have a smaller built-in set than the Editor: no `job wait`, no `capture`, and `script eval` sees game types only through reflection. Poll a project command for state, and give the project its own screenshot command if it needs one.

## Tests

- Run `unity command editor save_all --result-only` before `test run`. An unsaved scene opens a modal dialog that blocks every CLI call. Skip the save when the open scene is untitled, because saving that one opens a dialog too. The save lowers the risk but does not remove it: when `test run` hangs, suspect this dialog first. After a run, check `scene list_open`, because the run can leave an untitled scene open.
- `test run` takes `--mode editor`, `playmode` or `all`. `--filter-type` takes `testName`, `assembly` or `category`.
- `--filter` is one case-insensitive partial name, not a regex or a list: `"A|B"` matches nothing. For several classes, use a shared part of their names, one run per class, or `--filter-type category`.
- With `--result-only`, a failing run can return only test names. To get the message, run the one failing test again without the flag.
- PowerShell can truncate long inline output. Read the failures from the saved tool output.

## Dialogs and timeouts

- A modal dialog blocks the Editor's main thread, and every call that needs it ends in `EDITOR_TIMEOUT` (exit 14). `console status` still answers.
- On an `EDITOR_TIMEOUT`, find out why before you retry: a dialog, a compile or test run in progress, or a queue blocked by another session. Use the project's helper script when the extension names one. On a dialog, tell the operator.
- A timeout does not stop a `script eval`: the code keeps running in the Editor, and a retry runs it twice. For work that takes more than a few seconds (opening scenes, importing assets), submit with `--detach` and read the result with `unity job wait`.

## Builds

`build run` from a build profile: `--profile-name "<profile>" --options '["Development"]' --confirm true`, then poll `build status`. On 6000.3 a build without the `Development` option has no Pipeline server, and the player never answers.

## Windows and PowerShell

- Inner double quotes get mangled between PowerShell, the CLI and the server, so `script eval` code with string literals arrives broken. Write a `.cs` file **outside `Assets/`** (inside, Unity compiles it as project source) and run `script eval --file <path>`.
- `capture game_view --output-path`: pass an absolute path outside the repo.
- Asset refresh after writing asset files: `unity command editor invoke_menu --path "Assets/Refresh"`.

## Guardrails

- Never leave the Editor in Play mode. Finish with `unity command editor.playmode stop`.
- A new script's type does not exist until `script recompile` completes (poll `script recompile_status`).
- `up_to_date` after a real script change can mean the Editor still runs the old code. Compare the write time of the assembly in `Library/ScriptAssemblies` with the source file. When the assembly is older, run `AssetDatabase.ImportAsset(<path>, ImportAssetOptions.ForceUpdate)` for each changed file, then `CompilationPipeline.RequestScriptCompilation()` if it is still older.
- Destructive commands refuse without `--confirm true`. Prefer `--dry-run true` first where a command has it.

## Extend it for your project

Copy `${CLAUDE_SKILL_DIR}/examples/project-extension.md` to `.agents/tol/unity-cli/README.md` in your repo and replace its content. Put in only what is true for your project and not for every Unity project.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons unity-cli <what happened>`. No lesson: end the reply with the line `Lessons: none`. A lesson that is true only for this project goes in its extension file instead.
