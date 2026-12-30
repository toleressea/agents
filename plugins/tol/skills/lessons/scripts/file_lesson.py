"""File a lesson as a public GitHub issue, after the user approved its exact text.

usage: file_lesson.py draft <file> [comment <issue>]   redact, save and print a draft
       file_lesson.py file <code>                      file an approved draft

<file> is UTF-8: the title, an empty line, the body. A comment is a body only.
"""

import glob
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from daily import CLANKERS, STATE, load_config, sh

FIELDS = ("repo", "label", "issue", "title", "body")
APPROVE = "To approve, the user types: file"

SECRET_KEY = (
    r"[\w-]*(?:(?:password|passwd|passphrase|pwd|secret|api[_-]?key)[\w-]*"
    r"|token(?!s)[\w-]*)"  # not "tokens": lessons often give token counts
)
QUOTED = r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
CONNECTION_KEY = (
    r"(?:server|data source|host|endpoint|defaultendpointsprotocol|accountname"
    r"|accountkey|sharedaccesskey(?:name)?|database|initial catalog|user id|uid"
    r"|username|password|pwd)"
)
FOLDER = r"[^\\/\s\"'`<>|:*?,;)\]]+"
# a user name may hold spaces, but only a slash after it shows where it ends
USER = rf"(?:{FOLDER}(?: {FOLDER}){{0,2}}(?=[\\/])|{FOLDER})"


def own_home(home):
    """The real home path, also in Git Bash form and as a Claude project folder name."""
    parts = Path(home).parts[1:]
    if len(parts) < 2:  # "/root" alone would match ordinary text
        return []
    names = r"[\\/-]+".join(re.sub(r"[^A-Za-z0-9]", ".", p) for p in parts)
    drive = r"(?:(?<![A-Za-z])[A-Za-z]:?|/mnt/[a-z]|/[a-z])?"
    return [("home folder", rf"(?<![\w.]){drive}[\\/-]+{names}(?![A-Za-z0-9])", "~")]


def rules(home):
    """(what, pattern, replacement) in the order they apply."""

    def gone(what, pattern):
        return what, pattern, f"[removed {what}]"

    return [
        gone(
            "private key",
            r"(?s)-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?"
            r"(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
        ),
        gone(
            "URL with a password",
            r"\b[a-z][a-z0-9+.-]{0,20}://[^\s/@:]*:[^\s@]+@[^\s\"'`<>)]*",
        ),
        gone(
            "connection string",
            rf"\b{CONNECTION_KEY}\s*=[^;\n\"'`]*;"
            r"(?:[^\S\n]*\w[\w .-]*=[^;\n\"'`]*;?)*",
        ),
        gone(
            "token",
            r"\bgh[a-z]_[\w.-]{16,}|\bgithub_pat_\w{16,}|\bsk-[\w-]{16,}"
            r"|\bxox[a-z]-[\w-]{10,}|\bxapp-[\w-]{10,}"
            r"|https://hooks\.slack\.com/[^\s\"'`<>)]+"
            r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
            r"|\bAIza[\w-]{30,}|\bya29\.[\w.-]{16,}|\bGOCSPX-[\w-]{16,}"
            r"|\beyJ[\w-]+\.[\w-]+\.[\w-]*"
            r"|\bBearer\s+[\w.~+/=-]{16,}",
        ),
        (
            "secret value",
            (
                rf"((?<![\w-])(?:--{SECRET_KEY}[^\S\n]+"
                rf"|{SECRET_KEY}[\"'`]?[^\S\n]*[:=]+>?[^\S\n]*))"
                rf"(?![\"'`]?\[removed )(?:{QUOTED}|[^\s\"'`,;]+)"
            ),
            r"\1[removed secret value]",
        ),
        gone("email address", r"(?<![\w.+-])[\w.+-]+@(?:[\w-]+\.)+[a-z]{2,}\b"),
        *own_home(home),
        (
            "home folder",
            (
                rf"(?:(?<![a-z])[a-z]:|(?<![\w.])(?:/mnt)?/[a-z]|(?<![\w.]))"
                rf"[\\/]+Users[\\/]+{USER}|(?<![\w.])/home/{USER}"
            ),
            "~",
        ),
    ]


def redact(text, home=None):
    found = Counter()
    for what, pattern, replacement in rules(home or Path.home()):
        text, n = re.subn(pattern, replacement, text, flags=re.IGNORECASE)
        found[what] += n
    return text, +found


def code_of(draft):
    text = json.dumps([draft[k] for k in FIELDS])
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def show(draft):
    target = f"Public on GitHub: {draft['repo']}, "
    if draft["issue"]:
        target += f"a comment on issue {draft['issue']}"
    else:
        target += f"a new issue labelled {draft['label']}\n\nTitle: {draft['title']}"
    print(f"{target}\n\n{draft['body']}\n\n{APPROVE} {code_of(draft)}")


def make_draft(path, issue=None):
    config = load_config()
    text = Path(path).read_text(encoding="utf-8-sig").strip()
    title = ""
    if issue is None:
        title, _, text = text.partition("\n")
        if not title.strip() or not text.startswith("\n") or not text.strip():
            raise ValueError("the file needs a title, an empty line and a body")
    elif not re.fullmatch(r"[0-9]+", issue):
        raise ValueError(f"not an issue number: {issue}")
    body = text.strip().removesuffix(CLANKERS).strip()
    if not body:
        raise ValueError("the text is empty")
    title, in_title = redact(title.strip())
    body, in_body = redact(body)
    draft = {
        "repo": config["repo"],
        "label": config["label"],
        "issue": issue,
        "title": title,
        "body": f"{body}\n\n{CLANKERS}",
    }
    drafts = STATE / "drafts"
    drafts.mkdir(parents=True, exist_ok=True)
    saved = drafts / f"{code_of(draft)}.json"
    saved.write_text(json.dumps(draft), encoding="utf-8")
    replaced = ", ".join(f"{n} x {what}" for what, n in (in_title + in_body).items())
    print(
        f"Replaced: {replaced or 'nothing'}. Names of people and projects are not found."
    )
    show(draft)


def user_text(entry):
    """The text of a message the user sent. Empty for everything else in a transcript."""
    if (
        entry.get("type") != "user"
        or entry.get("isMeta")
        or entry.get("isSidechain")
        or entry.get("isCompactSummary")  # written by the model, with no other mark
        or "toolUseResult" in entry
        or (entry.get("origin") or {}).get("kind", "human") != "human"
    ):
        return ""
    content = entry["message"]["content"]
    if isinstance(content, list):
        if any(block["type"] == "tool_result" for block in content):
            return ""
        content = "\n".join(b["text"] for b in content if b["type"] == "text")
    return "" if content.lstrip().startswith(("<", "[")) else content


def approved(lines, code):
    """True when the user's last message about this code approves it."""
    quoted = re.compile(
        r"[\s>*`]+".join(APPROVE.split()) + rf"[\s>*`]+{code}\b", re.IGNORECASE
    )
    mention = re.compile(
        rf"(\b(?:not|never|don['’]?t)\s+)?\bfile[\s`'\"*]+{code}\b", re.IGNORECASE
    )
    answer = False
    for line in lines:
        if code not in line.lower():
            continue
        try:
            text = user_text(json.loads(line))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # an unknown shape is not an approval
        for match in mention.finditer(quoted.sub("", text)):
            answer = not match[1]
    return answer


def refusal(code):
    """Why this draft may not be filed. Empty when it may."""
    if load_config()["confirm"] == "off":
        return ""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        return "no session to look for the approval in"
    base = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    found = list(Path(base).glob(f"projects/*/{glob.escape(session)}.jsonl"))
    if len(found) != 1:
        return f"found {len(found)} transcripts of this session, not 1"
    with found[0].open(encoding="utf-8", errors="replace") as lines:
        if approved(lines, code):
            return ""
    return "the user has not approved this text in a message of this session"


def file_draft(code):
    """The URL of the new issue or comment."""
    code = code.lower()
    path = STATE / "drafts" / f"{code}.json"
    if not re.fullmatch(r"[0-9a-f]{8}", code) or not path.is_file():
        raise ValueError(f"no draft {code}")
    draft = json.loads(path.read_text(encoding="utf-8"))
    try:
        if code_of(draft) != code:
            raise RuntimeError("the draft changed after it was printed")
        if reason := refusal(code):
            raise RuntimeError(reason)
        if draft["issue"]:
            cmd = ["comment", draft["issue"]]
        else:
            cmd = ["create", "--label", draft["label"], "--title", draft["title"]]
        url = sh("gh", "issue", *cmd, "--repo", draft["repo"], "--body-file", "-",
                 input=draft["body"])  # fmt: skip
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        if isinstance(e, subprocess.TimeoutExpired):
            e = "gh did not answer. Look for the issue on GitHub before a second try"
        print(f"Not filed: {e}\n")
        show(draft)
        sys.exit(1)
    path.unlink()
    print(url)


def main(args):
    match args:
        case ["draft", path]:
            make_draft(path)
        case ["draft", path, "comment", issue]:
            make_draft(path, issue)
        case ["file", code]:
            file_draft(code)
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    # the printed text is the text that goes public, so no character may be lost
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        main(sys.argv[1:])
    except (ValueError, RuntimeError, OSError) as e:
        sys.exit(f"Error: {e}")
