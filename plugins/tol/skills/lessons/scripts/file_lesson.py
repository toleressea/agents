"""File a lesson as a public GitHub issue. With confirm = "ask" the user approves its exact text first.

usage: file_lesson.py draft <file> [comment <issue>]   redact, save and print a draft
       file_lesson.py file <code>                      file a draft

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

# atomic groups (?>) keep long input fast
SECRET_KEY = (
    r"(?>[\w-]*(?:password|passwd|passphrase|pwd|secret|(?:api|access|private)[_-]?key)"
    r"[\w-]*)"
)
QUOTED = r'\\+"[^"\n]*"|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
VALUE = rf"(?:{QUOTED}|(?:[^\s\"'`,;]|,(?=\S))+)"
# "token" is also a word for a count or a parser, so its value must look random
TOKEN_KEY = r"(?>[\w-]*token[\w-]*)"
RANDOM = r"(?=[a-z0-9]{12}|(?=\S{8})(?=\S{0,80}\d)\S{0,80}[a-z])"
TOKEN_VALUE = rf"(?:{QUOTED}|{RANDOM}{VALUE})"
OPEN = r"(?:\\*[\"'`])?"  # a quote, also escaped inside a JSON string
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
    start = r"(?:(?<![A-Za-z])[A-Za-z]:?|(?<![\w.])(?:/mnt)?/[a-z]|(?<![\w.\\/-]))"
    pattern = rf"{start}[\\/-]+{names}(?![A-Za-z0-9])"
    return [("home folder", pattern, "~")]


def rules(home):
    """(what, pattern, replacement) in the order they apply."""

    def gone(what, pattern):
        return what, pattern, f"[removed {what}]"

    def secret(before, value):
        pattern = rf"({before})(?![\\\"'`]*\[removed ){value}"
        return "secret value", pattern, r"\1[removed secret value]"

    def setting(key, value):
        equals = rf"{OPEN}[^\S\n]*[:=]+>?[^\S\n]*"
        return secret(rf"(?<![\w-])(?:--{key}[^\S\n]+|{key}{equals})", value)

    return [
        gone(
            "private key",
            r"(?s)-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?"
            r"(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
        ),
        gone(
            "URL with a password",
            r"\b[a-z][a-z0-9+.-]{0,20}://[^\s/@:]*:(?!\d+/)[^\s@]+@[^\s\"'`<>)]*",
        ),
        secret(
            rf"\bauthorization{OPEN}[^\S\n]*[:=][^\S\n]*{OPEN}basic[^\S\n]+",
            r"[\w+/=-]+",
        ),
        secret(rf"\bcookie{OPEN}[^\S\n]*:[^\S\n]*{OPEN}(?=[\w.-]+=)", r"[^\n\"'`\\]+"),
        secret(
            r"\bcurl\b(?:\\\n|[^\n]){0,300}?\s-(?:-user[\s=]|[a-z]{0,8}u)[\s=]*",
            r"(?:\"[^\":\n]*:[^\"\n]*\"|'[^':\n]*:[^'\n]*'|[^\s:\"']+:[^\s\"']+)",
        ),
        gone(
            "connection string",
            rf"\b{CONNECTION_KEY}\s*=[^;\n\"'`]*;(?=[^\n\"'`]*\b{CONNECTION_KEY}\s*=)"
            r"(?:[^\S\n]*\w[\w .-]*=[^;\n\"'`]*;?)*",
        ),
        gone(
            "token",
            r"\bgh[a-z]_[\w.-]{16,}|\bgithub_pat_\w{16,}|\bsk-[\w-]{16,}"
            r"|\b[sr]k_(?:live|test)_\w{10,}|\bglpat-[\w.-]{10,}"
            r"|\b(?:npm|hf)_[A-Za-z0-9]{20,}"
            r"|\bxox[a-z]-[\w-]{10,}|\bxapp-[\w-]{10,}"
            r"|https://hooks\.slack\.com/[^\s\"'`<>)]+"
            r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
            r"|\bAIza[\w-]{30,}|\bya29\.[\w.-]{16,}|\bGOCSPX-[\w-]{16,}"
            r"|\beyJ[\w-]+\.[\w-]+\.[\w-]*"
            r"|\bBearer\s+[\w.~+/=-]{16,}",
        ),
        setting(SECRET_KEY, VALUE),
        setting(TOKEN_KEY, TOKEN_VALUE),
        gone("email address", r"(?<![\w.+-])[\w.+-]+@(?:[\w-]+\.)+[a-z]{2,}\b"),
        *own_home(home),
        (
            "home folder",
            (
                rf"(?:(?<![a-z])[a-z]:|(?<![\w.])(?:/mnt)?/[a-z])"
                rf"[\\/]+Users[\\/]+{USER}|(?<![\w.\\/])[\\/]+(?-i:Users)[\\/]+{USER}"
                rf"|(?<![\w.])/home/{USER}"
            ),
            "~",
        ),
    ]


def redact(text, home=None, names=()):
    found = Counter()
    private = [
        ("private name", re.escape(n.strip()), "[private name]")
        for n in sorted(names, key=len, reverse=True)
        if n.strip()  # an empty pattern would match everywhere
    ]
    for what, pattern, replacement in rules(home or Path.home()) + private:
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
    ask = load_config()["confirm"] != "off"
    end = APPROVE if ask else "No approval needed (confirm = off). Next: file"
    print(f"{target}\n\n{draft['body']}\n\n{end} {code_of(draft)}")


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
    names = config.get("private_names", [])
    title, in_title = redact(title.strip(), names=names)
    body, in_body = redact(body, names=names)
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
        f"Replaced: {replaced or 'nothing'}. "
        "Names that are not in private_names are not found."
    )
    show(draft)


def user_text(entry):
    """The text of a message the user typed. Empty for everything else in a transcript."""
    if entry["type"] == "user":
        message, content = entry, entry["message"]["content"]
    elif (
        entry["type"] == "attachment"  # typed while the agent was at work
        and entry["attachment"]["type"] == "queued_command"
        and entry["attachment"]["commandMode"] == "prompt"
    ):
        message, content = entry["attachment"], entry["attachment"]["prompt"]
    else:
        return ""
    if (
        message.get("isMeta")
        or entry.get("isSidechain")
        or entry.get("isCompactSummary")  # written by the model, with no other mark
        or "toolUseResult" in entry
        or (message.get("origin") or {}).get("kind", "human") != "human"
    ):
        return ""
    if isinstance(content, list):
        if any(block["type"] == "tool_result" for block in content):
            return ""
        texts = [block["text"] for block in content if block["type"] == "text"]
        # an editor puts its open file or selection in a block of its own
        content = "\n".join(t for t in texts if not t.startswith("<ide_"))
    return "" if content.lstrip().startswith(("<", "[")) else content


def approved(lines, code):
    """True when the user's last message with this code has a line that is only the command."""
    command = re.compile(
        rf"[\s`]*(?:(?:yes|ok|okay|please|sure)[\s`,.!]+)*file[\s`]+{code}[\s`,.!]*",
        re.IGNORECASE,
    )
    answer = False
    for line in lines:
        if code not in line.lower():
            continue
        try:
            text = user_text(json.loads(line))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # an unknown shape is not an approval
        if code in text.lower():
            answer = any(command.fullmatch(part) for part in text.splitlines())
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
    return (
        f"the user's last message with this code has no line that is only: file {code}"
    )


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
