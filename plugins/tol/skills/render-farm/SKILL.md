---
name: render-farm
description: Share image and video model jobs (ComfyUI) between several PCs on a home network. Sets up helper PCs over SSH, measures them, and runs one job list where each PC takes the next free job. Use when asked to use other PCs' GPUs, add a render helper, or when another skill needs generated frames.
argument-hint: "[dry-run] [key=value ...] <add a PC | measure | run | stop>"
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *)
---

# /tol:render-farm

Arguments: $ARGUMENTS

## Config

!`python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" tol render-farm "${CLAUDE_SKILL_DIR}" "${CLAUDE_PROJECT_DIR}"`

If the block above is missing (another agent, or the command did not run), read
`config.toml` next to this file and `~/.agents/config/tol/render-farm.toml`, and merge them as the convention says.
`farm.py` itself reads only the user file, so save every PC there.

## Rules

- Log in only to PCs the operator named. For someone else's PC, get a clear OK first, use one folder, ask about
  hours before long runs, and offer to delete the folder at the end.
- ComfyUI has no login. It listens only on its own PC (127.0.0.1), and the main PC reaches it through SSH.
- Before a run, check with `status` that nobody else uses the GPU: other sessions, games, a video stream. When somebody
  does, leave that PC alone. On a PC whose graphics memory was already full, one step took 5 minutes instead of seconds.
- Stop only processes that run from the farm's own folder.

## Tool

`W="python ${CLAUDE_SKILL_DIR}/scripts/worker.py"`. Python 3.11 or newer and SSH, no packages. Helpers run Windows.

| Command | What it does |
|---|---|
| `$W probe <user@pc> [--key FILE]` | reads GPU, RAM, disks. Changes nothing |
| `$W add <name> <user@pc> <folder> [--key FILE] [--encode]` | writes the config entry, installs, tests and measures |
| `$W setup <name>` | continues an installation that stopped. Finished steps are skipped |
| `$W measure <name>` | seconds per step for 17, 37 and 81 frames. Saves `speed` and `max_frames` |
| `$W status`, `test`, `stop <name>` | load and memory, checks the card, stops our programs |
| `$W remove <name> --yes` | deletes the folder. Ask the owner first |

**Use only this tool on a helper, never free SSH commands**, not even harmless ones. The login often has full
administrator rights on somebody's own PC. The tool works in one folder and stops only programs that run from it. For
anything else, ask the owner, and name the PC and the exact action. When your permission check refuses `start`, do not
look for a way around it: give the operator the exact command to run.

## Add a PC

1. Make a key once, in Git Bash: `ssh-keygen -t ed25519 -N '' -f ~/.ssh/render_farm`. PowerShell can save a wrong passphrase.
2. `python ${CLAUDE_SKILL_DIR}/scripts/ssh_block.py ~/.ssh/render_farm.pub <main PC's address>` prints a block. The
   operator pastes it into PowerShell, opened as administrator, on the helper. Tell them that the key gives
   administrator access. The block turns password login off and lets only the main PC in.
3. The block prints the host key. Compare it with `ssh-keyscan` before you add it to `known_hosts`.
4. `probe`. Choose a new folder on a fast disk with 35 GB free, or 45 GB with `--encode`, and tell the operator.
5. `add`. It needs about 14 GB of downloads, or 21 GB with `--encode`. If it stops, run `setup`, then `measure`.
   `references/install.md` says what it does and what to do with a card it does not know.
6. Show the operator the measured numbers, and what the PC is good for.

One PC needs `--encode`: it turns text and film frames into model input. It needs the most RAM.

## Run

A skill gives `farm.py` a list of jobs, each with an encode, a sample and a decode step (see `Job` in fan-edit's
`generate.py`). The PC with `encode = true` prepares everything. Then every PC takes the next free job, and a failed
job goes to another PC. A PC whose network drops gets half an hour to come back. Keep one shot on one PC, because different GPUs give slightly different pictures.

Watch the first step's time. If it is several times slower than measured, video memory has spilled into RAM. Look at
dedicated and shared GPU memory per process, and close programs that hold it.

The server on a helper stops itself when the PC has less than 2.5 GB of free memory. `status` shows when that happened.

**Before a night run:**

- Finish one short job on every PC first. A PC that is many times slower than the others only helps with short jobs.
- The PC that encodes text should not render video too: its text model waits behind the clip, and every other PC
  waits for it. Set `sample = false` there. This also keeps the operator's own PC free.
- One process per PC uses the GPU. A tracker or a text model next to the sampler made both about ten times slower.
- Collect and encode every new text before the PC that encodes goes away. In one run, a render with a new text waited
  without an error.
- Set an end time, and stop giving out jobs that cannot finish and be checked before it.
- An agent's background commands have a time limit (2 hours in Claude Code, 30 minutes when none is given). Start
  `gen` again after it: finished jobs are skipped. Do not write a detached script that keeps servers alive.
- Build a first version of the result early, so that a late problem does not leave the operator with nothing.
- Read a result only when its job is done. A step that read a folder too early crashed.

## Stop

A run stops the servers it started. After a run that was cut off, use `stop` and then `status` on each helper: closing
SSH alone leaves the server running.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons render-farm <what happened>`. No lesson: end the reply with the line `Lessons: none`.
