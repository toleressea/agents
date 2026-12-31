---
name: fan-edit
description: Make a fan edit of a film the operator owns. Finds shots, changes the picture (blur, black out, silent-film text cards, replace clothes, objects and characters with a local video model, or remove whole scenes), and splices the result back without encoding the other frames, the sound tracks or the subtitles again. Each step and method can be rebound per user, per film, or per run. Use when asked to edit, censor, recostume or remake scenes in a movie file.
argument-hint: "[dry-run] [key=value ...] <film or project folder> [what to change]"
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *)
---

# /tol:fan-edit

Arguments: $ARGUMENTS

## Config

!`python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" tol fan-edit "${CLAUDE_SKILL_DIR}" "${CLAUDE_PROJECT_DIR}"`

If the block above is missing (another agent, or the command did not run), read
`config.toml` next to this file, then `~/.agents/config/tol/fan-edit.toml` and
`.agents/config/tol/fan-edit.toml` in the project, and merge them as the convention says.

## Rules

- Never change the original film. Write a new file.
- The film, its frames, masks and samples stay in the project folder. Never put them in a Git repo.
- For real people: no sexual content, and no new face or voice taken from a real person without their consent.
- Indexing, encoding and rendering load the PC. Ask before a long run when the operator is using it. Run one at a time.
- Never kill ffmpeg. Let it finish, or close its input.
- Look at every sheet and preview yourself before you show it or call it good.

## Tool

`T="uv run ${CLAUDE_SKILL_DIR}/scripts/fanedit.py -p <project>"`. Needs `uv` and `ffmpeg`. Finished work is
kept, and only changed parts are encoded again.

| Command | What it does |
|---|---|
| `$T init <film>` | makes the project folder with `edit.toml` |
| `$T index` | finds frames, shots, black bars and splice points. Reads the whole file once |
| `$T sheet [--shots 0 60] [--frames 1000 1050]` | contact sheets with shot numbers and times |
| `$T frame 1234` | one frame with a coordinate grid, for boxes and points |
| `$T plan` | lists the edits and shows the frames around each edge, edited ones with a red border |
| `$T preview <edit> [--set op=fill] [--tag b]` | clip with sound, original above and edited below. `--set` tries a variant |
| `$T review <edit>` | every frame, film above and result below, plus large pairs of the first, middle, last and fastest frame |
| `uv run ${CLAUDE_SKILL_DIR}/scripts/track.py -p <project> mask <name>` | follows a person or object, writes a mask and a sheet |
| `$T gen [edit ...] [--looks a b]` | draws replacement content. `--looks` compares designs on one frame per scene |
| `$T render`, `$T assemble <out.mkv>`, `$T verify <out.mkv>` | encodes the changed parts, joins them, compares the file with the edits. `verify` cannot see an agreed shot that has no edit |

Read `references/edit-toml.md` (all settings) and `references/lessons.md` (what went wrong before) before the first edit.

## Steps

1. **Project.** `init`, set `range` if only part of the film matters, then `index`. An unsupported film stops here with
   the reason (HDR, interlaced, another codec).
2. **Find.** Follow the `find` slot. Show the operator the shots and ranges, then follow `approve_shots`. Ask for every
   scene whether it is needed at all. Removing it (`op = "remove"`) takes minutes, and replacing it can take a night.
   Save the agreed list in the project folder: each shot with its frame range and the decision, also `keep the original`.
3. **Method.** Pick one entry of `methods` per edit. When the operator is not sure, preview several methods on the same
   shot and let them compare.
4. **Sample.** Write the `[[edit]]` entries, run `plan`, then `preview` each kind of edit. For `replace`, get the design
   approved on stills from several scenes, then as moving tests: a close-up, a wide shot, and the hardest type. Do not
   start a batch before the operator approved those tests. Follow `approve_samples`.
5. **Make.** Follow `compute` for replaced shots. Before `render`, compare every shot on the agreed list with the output
   of `plan`: it has the agreed edit over its whole range, lies inside a removed scene, or is marked `keep the original`.
   Otherwise stop and name the shot. Then `render` and `assemble`. Before you start, give a time estimate
   based on one measured part. As a guide: 5,122 edited 4K frames took 49 minutes, joining a 53 GB film 17, `verify` 49.
6. **Check.** Run every entry in `checks`. Fix a failure at its cause and check again. Then follow `feedback`. The
   operator's grade counts, also when it differs from a check.
7. **Report.** The file, what changed and where, what the checks showed, and what nobody has checked. When a card
   hides a failed version, say so first and show that version too. Follow
   `approve_final` before you delete working files.

## Limits

- SDR films in H.264 or HEVC only. HDR, Dolby Vision and interlaced video are refused.
- It can remove scenes, but not reorder them. Sound is cut hard at the join, without a fade, and is not changed anywhere
  else. One scene was removed from a real film, with a wipe.
- Splicing, scene removal and `verify` made one complete 4K HEVC film of 2:12 hours with 38 sound and subtitle tracks,
  and all checks passed. Its replaced costumes came from separate scripts. `gen` itself ran with the real model only on
  two short clips of a made-up film. Expect to grade and redo shots.
- `assemble` writes a temporary video next to the finished film, so that disk needs about twice the size of the film.
- **Do not update this skill between `render` and the last `assemble`.** A changed `ops.py` makes `render` encode every
  part again.
- `track.py` was tested on a made-up moving figure: 99% of the coat was covered and the head stayed free, but it found
  only about 75% of a thin bar in front (`front`). Check thin chains and braids on the mask sheet.
- The model draws at most about 1280x720 pixels. New content in a 4K film is therefore softer than the picture around it.
  Pixels outside the mask stay as they are. Offer the operator a short test on the TV before the full encode.
- Use it only on films you own. Sharing an edited film may break copyright law. Check each model's licence.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons fan-edit <what happened>`. No lesson: end the reply with the line `Lessons: none`.
