# agents

Skills for [Claude Code](https://code.claude.com/docs) with a fixed process and swappable steps.
The skill owns the order of work and the checks. Your team decides how each step is done, in a
short config file, without copying the skill.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/steps-dark.svg">
  <img src="docs/assets/steps-light.svg" width="640" alt="Five steps in a fixed order: requirements, design, implement, review, test. Each step holds a block that can be replaced. In the test step, the default block tol:test is taken out and a team's own browser test is in its place.">
</picture>

Here a team keeps the five steps and replaces only the default test step, `tol:test`, with its own
browser test. The other blocks are the defaults. See [how the config works](docs/config.md).

**Jump to:** [Build and check code](#build-and-check-code), [Manage your agents](#manage-your-agents),
[Make reports and summaries](#make-reports-and-summaries),
[Work with video and audio](#work-with-video-and-audio), [Install](#install)

## Find a skill

Type `/tol:` and the name, for example `/tol:review`. [Arguments and requirements](docs/usage.md)
lists what each one takes and needs. Those marked *configurable* read your config files.

### Build and check code

| Name | What it does |
|:---|:---|
| [orchestrate](plugins/tol/skills/orchestrate/SKILL.md) | Takes an idea to reviewed, tested commits. You settle the scope once, and approve items that are hard to undo twice more. *Configurable.* [Guide](docs/orchestrate.md) |
| [review](plugins/tol/skills/review/SKILL.md) | Reviews a change through several lenses, such as security and tests, and verifies each finding. *Configurable.* |
| [test](plugins/tol/skills/test/SKILL.md) | Tests a change in stages: static, unit, integration, smoke, e2e (end to end). *Configurable.* |
| [explore](plugins/tol/skills/explore/SKILL.md) | Looks for bugs that nobody asked about, in a product that runs on your machine. A second agent reproduces each one. *Configurable.* |
| [commit](plugins/tol/skills/commit/SKILL.md) | Makes one commit per discrete change. |
| [temp-log-add](plugins/tol/commands/temp-log-add.md) | Adds temporary debug logs, all tagged with one marker. |
| [temp-log-remove](plugins/tol/commands/temp-log-remove.md) | Removes every log with that marker. |
| [unity-cli](plugins/tol/skills/unity-cli/SKILL.md) | Drives a running Unity Editor from the terminal, with tested rules and your project's own. |

### Manage your agents

| Name | What it does |
|:---|:---|
| [usage-loop](plugins/tol/skills/usage-loop/SKILL.md) | Runs a long job inside a usage budget you set. Pauses at a cap, so the work can resume. |
| [watch-session](plugins/tol/skills/watch-session/SKILL.md) | Follows another Claude Code session live and checks its claims. |
| [model-routing](plugins/tol/skills/model-routing/SKILL.md) | Refreshes each week, from evidence, which model and effort to use for which work. |
| [lessons](plugins/tol/skills/lessons/SKILL.md) | Records what a skill got wrong. A daily review turns the records into fixes. *Configurable.* [Guide](docs/lessons.md) |

### Make reports and summaries

| Name | What it does |
|:---|:---|
| [pretty-html](plugins/tol/skills/pretty-html/SKILL.md) | Makes a self-contained HTML report. Can add notes, a sandbox for tuning games, and a balance matrix. |
| [yt-summary](plugins/tol/skills/yt-summary/SKILL.md) | Turns a YouTube video into a one-page HTML summary with timestamp links. |
| [yt-transcript](plugins/tol/skills/yt-transcript/SKILL.md) | Pulls a YouTube transcript and answers questions about it. |
| [claude-artifacts](plugins/tol/skills/claude-artifacts/SKILL.md) | Works with Claude Docs artifacts from Zed or another ACP (Agent Client Protocol) host. |

### Work with video and audio

| Name | What it does |
|:---|:---|
| [fan-edit](plugins/tol/skills/fan-edit/SKILL.md) | Edits scenes in films you own. *Configurable.* Read [its limits](plugins/tol/skills/fan-edit/SKILL.md#limits) first. |
| [render-farm](plugins/tol/skills/render-farm/SKILL.md) | Shares ComfyUI image and video jobs between the GPUs of several PCs. *Configurable.* |
| [normalize-audio](plugins/tol/commands/normalize-audio.md) | Sets audio files to the same peak level with ffmpeg. |

## Install

Run these in Claude Code. The plugin is named `tol`.

```
/plugin marketplace add toleressea/agents
/plugin install tol@toleressea
```

Update with `/plugin marketplace update toleressea`.

Before the first run, check [what the skills need](docs/usage.md#before-you-start). The plugin also
starts [a daily review of lessons](docs/lessons.md#the-daily-review), which does nothing unless you
can push to the lessons repo.

## Read more

- [How the config works](docs/config.md): why the steps are swappable, and how to change one.
- [Orchestrate](docs/orchestrate.md): the phases, when it stops, and what it records.
- [Optional phases and lenses](docs/orchestrate.md#optional-phases-pr-and-checks-after-release):
  examples for a PR, checks after a release, an owner lens and more plan questions.
- [Block the stash and .env reads](docs/config.md#block-the-stash-and-env-reads): an optional hook,
  off until your own config turns it on.
- [Lessons](docs/lessons.md): how the skills improve from use, and how to turn the daily review off.
- [Arguments and requirements](docs/usage.md): for every skill and command.
- [Global instructions](docs/global-instructions.md): my own agent file, shared between devices.
- [Develop](docs/develop.md): load a working copy without installing it, and run the checks.
- [License](LICENSE): MIT.

🤖 Generated with stochastic optimism by clankers 🤖
