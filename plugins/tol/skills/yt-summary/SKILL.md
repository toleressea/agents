---
name: yt-summary
description: Turn a YouTube video into a one-page, no-scrollbar, dark-mode HTML summary with a design made for that video, timestamp links back to the video, and a checked layout, then open it in Chrome. Use when the operator runs /yt-summary, or gives a YouTube link and asks for a summary page, a one-pager or a visual summary. For a plain text answer about a video, use yt-transcript instead.
argument-hint: "<youtube url> [more urls] [instructions that override the defaults]"
---

# /yt-summary

Arguments: `$ARGUMENTS`

Every YouTube URL or video ID in the arguments gets its own page. All other text is instructions, and **instructions win over every default below**: more pages, another theme, a focus on one topic, another language, no opening, a scrolling page. Change only what they name and keep the other defaults. No URL: use the latest YouTube link in this conversation. None there: ask for one.

Later links in the same conversation ("next one <url>") get the same treatment.

## Defaults

- One screen, no scrollbar, dark mode, one self-contained HTML file.
- A design that belongs to this video and does not look like the last few pages.
- Saved to `~/.agents/reports/<slug>.html` and opened in Chrome.

## Steps

1. **Load the skills** `yt-transcript`, `pretty-html` and `frontend-design` (they may carry a plugin prefix, such as `frontend-design:frontend-design`). `frontend-design` missing: go on without it and say so. This skill replaces the `pretty-html` base template and its screenshot step.
2. **Fetch and read the whole transcript**, following `yt-transcript`. Several videos: fetch them one after another, because YouTube blocks bursts.
3. **Look at what recent pages did.** List the five newest files in `~/.agents/reports` that contain `youtube.com/watch?v=`, and read their `:root` colors, fonts and hero comment. Choose something else.
4. **Choose the content**, then the design (next two sections).
5. **Write the source** in the scratchpad from `${CLAUDE_SKILL_DIR}/assets/onepage.html`. Write every timestamp as `[[m:ss]]` or `[[h:mm:ss]]`. The build turns each one into a link.
6. **Check the writing.** Search the source for every word and character the operator's rules ban.
7. **Build:** `python -I ${CLAUDE_SKILL_DIR}/scripts/build.py <source.html> <transcript.txt> <slug>` (`python3` on macOS and Linux). It writes the page, measures it at eight screen sizes in one Chrome run, and saves two screenshots (two per page for a deck). Fix every `FAIL` and build again.
8. **Look at every screenshot.** The script measures boxes. It cannot see a weak design, a wrong chart or an unclear label.
9. **Open** it as `pretty-html` describes, only after the build passes.
10. **Reply** with the video title, channel and length, the page's `file:///` URL, the main points in a few bullets, and the caveats: names you corrected, claims you did not check, and anything large you left out.

## Content

- The title is the video's main claim or answer in plain words, not the video's own title. The video title, channel and length go in the source line.
- Pick what the viewer would want to keep: the argument, the numbers, the steps, the advice. Cut sponsor reads, jokes and repetition. One screen holds about 250 to 400 words, so choose.
- Every claim comes from the transcript and has a timestamp near it. Say whose opinion it is when there are several speakers. Captions carry no speaker labels, so say so when you worked out who spoke.
- Text in quotation marks is word for word. Otherwise paraphrase without the marks.
- Fix names that captions got wrong, using the description. When unsure, keep the caption's form and mark it.
- Keep guesses as guesses ("he guesses", "about"). Say in the footer that claims are the speaker's and not checked.
- Your own remarks (a contradiction, a missing source, something the speaker sells) are useful. Label them as yours.
- Follow the operator's writing rules in every line.

## Design

- One hero that shows the video's main idea as a picture made from its content: a calendar for release dates, a level track for a levelling guide, a staircase for reps and weight. Draw it in HTML, CSS or SVG. The rest stays calm: two or three columns under it, and at most one strip below.
- Colors and fonts come from the subject. Use fonts already on the machine, and give a fallback, because nothing is downloaded.
- Do not copy a game's or brand's logo or artwork.
- A chart shows numbers from the video, drawn to scale, or it says that it is a sketch. Put a label outside a bar that is too short for it.
- Scale type with height and width together, as the skeleton does. Tune the two factors in the `body` font until the page is full but passes.

## Reading the build output

- `FAIL` lines name the screen size, the text and the problem: past the screen, outside its box, over another box, line or text, too small, or too little contrast.
- `empty band` is the tallest strip without text. Above about 15% of the height on most sizes, raise the font factors or give the hero more height. A picture in that strip is fine.
- An overlap you intend, such as a label on a chart, takes `data-fit-skip` on that element. Look at it in the screenshot first.
- Sizes narrower than 1050px or lower than 600px may scroll down. That is the fallback for phones.

## More than one page

When the operator asks for more pages, or a video has far more than one screen can hold and the instructions allow it, make a deck in one file: `<main class="page">` per screen, a global `go(i)` that shows page `i` (from 0), arrow keys, clickable dots, and a hash per page (`#p1`) that also works on load. Every page keeps the no-scrollbar rule. The build checks each one through `go(i)`.

A video that is too long for one screen still gets one page by default. Choose harder, and offer the deck in the reply.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons yt-summary <what happened>`. No lesson: end the reply with the line `Lessons: none`.

🤖 Generated with stochastic optimism by clankers 🤖
