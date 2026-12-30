---
description: Remove every temporary debug log added by /tol:temp-log-add
argument-hint: "[marker, default TEMPLOG]"
---

Remove every temporary debug log tagged with the marker.

1. Marker: `$ARGUMENTS` if given, else `TEMPLOG` (or the project's own temp-log convention, if `/tol:temp-log-add` used one).
2. Search source files only, including untracked ones: `git grep -n --untracked '<marker>' -- . ':!*.md' ':!docs'`. Docs and notes may name the marker, and they stay.
3. In each file, remove the tagged log calls and any throttle fields or helpers added for them. Remove an import or `using` only if nothing else uses it now.
   Keep the project's own definition of the marker, for example a permanent `Temp` log category.
4. Run the search again. No tagged log call, throttle field or helper may be left.
5. Report the files changed and the number of lines removed.

When this run shows that this command is wrong, incomplete or wasteful, record it with the `tol:lessons` skill: `lessons temp-log-remove <what happened>`. No lesson: end the reply with the line `Lessons: none`.
