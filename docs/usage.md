[Back to the README](../README.md)

# Arguments and requirements

## Before you start

- The composite skills (marked *configurable* in the README) need Python 3.11 or newer as `python3`.
- A skill that calls another `tol` skill needs the allow rule `Skill(tol:*)` outside auto mode.

In the tables, `<this>` is required and `[this]` is optional. Every composite skill also takes
`dry-run` and `key=value` settings, described in [how the config works](config.md).

## Build and check code

| After `/tol:` | Also needs |
|:---|:---|
| `orchestrate <what you want>` | Outside auto mode, [two allow rules](orchestrate.md#permissions) |
| `review [free text]` | Nothing |
| `test [what to test]` | `git`, to prove that a bug's test fails without the fix |
| `explore [area] [verdicts]` | A product that runs on this machine, with data separate from yours |
| `commit [all]` | Nothing |
| `temp-log-add [marker]` | Nothing |
| `temp-log-remove [marker]` | Nothing |
| `unity-cli` | The Unity CLI, Unity's own `unity-pipeline` skill, and the Editor open with your project |

`explore` keeps its findings in `~/.agents/explore/`. After a round, `/tol:explore E1 by design`
saves that verdict without a new round, and the report does not come back. The folder is outside
your repo, so outside auto mode allow
`Read(~/.agents/explore/**)` and `Edit(~/.agents/explore/**)`.

`commit` takes the changes of this session. `commit all` takes every uncommitted change.

The marker for temporary logs is `TEMPLOG` unless you name another one.

`unity-cli` adds its rules to Unity's skill. It reads your project's rules from
`.agents/tol/unity-cli/README.md` in your repo. Start from
[the example](../plugins/tol/skills/unity-cli/examples/project-extension.md).

## Manage your agents

| After `/tol:` | Also needs |
|:---|:---|
| `usage-loop [caps] -- <skill or prompt>` | `cswap`, and Python 3.11 or newer |
| `watch-session <session id> [what to watch for]` | Python |
| `model-routing [force]` | Nothing |
| `lessons <skill> <what happened>` | `git` and `gh`, see [Lessons](lessons.md) |

`usage-loop` works across your own accounts with `cswap`. Its
[flags](../plugins/tol/skills/usage-loop/SKILL.md#arguments) set the caps. At a cap it writes a handoff file, and the next run
resumes from it.

`model-routing` skips the work when the last refresh is less than 7 days old. `force` runs it anyway.

## Make reports and summaries

| After `/tol:` | Also needs |
|:---|:---|
| `pretty-html <topic> [annotate] [file\|lan] [no-open]` | Chrome |
| `yt-summary <url> [instructions]` | Chrome, the needs of `yt-transcript`, and the `frontend-design` plugin skill |
| `yt-transcript [url] [prompt]` | `yt-dlp[default,curl-cffi]` and Node.js |
| `claude-artifacts` | The Claude Docs connector |

`yt-summary` uses `yt-transcript` and `pretty-html` from this plugin.

## Work with video and audio

| After `/tol:` | Also needs |
|:---|:---|
| `fan-edit <film> [what to change]` | `uv` and `ffmpeg` |
| `render-farm <add a PC, measure, run or stop>` | SSH, and helper PCs that run Windows |
| `normalize-audio <in> <out> [dB]` | `ffmpeg` |

`fan-edit` can blur, black out, add text cards, replace clothes or objects, and remove scenes. It
copies everything else without encoding it again. It has [limits](../plugins/tol/skills/fan-edit/SKILL.md#limits) on film formats and on what
was tested.

`render-farm` reaches the other PCs over SSH. It sets up a new helper PC with one command, tests
its graphics card and measures its speed. The helper first needs
[SSH access](../plugins/tol/skills/render-farm/SKILL.md#add-a-pc).

`normalize-audio` sets the peak to -1 dB unless you give another value. It moves each finished
source file to a `completed` folder inside the input folder.

🤖 Generated with stochastic optimism by clankers 🤖
