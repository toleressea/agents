"""PreToolUse hook that blocks `git stash` and direct reads of .env files.

Off unless ~/.agents/config/tol/command-guard.toml has `enabled = true`. A repo cannot set it.
It stops mistakes, not an attacker: scripts, aliases and variables get past it. Exit 2 blocks
the call. A bad payload or any error here exits 0, so a broken guard never stops all work.
"""

# only `os`, which python has loaded already: this runs before every command, also when off
import os

STASH = (
    "command-guard blocked `git stash`: every worktree of a clone shares the stash, so one "
    "agent can apply another's work. Commit on a temporary branch instead "
    "(git switch -c wip/<name>, then git commit), or use a worktree (git worktree add <path>)."
)
ENV = (
    "command-guard blocked a direct read of a .env file, because its secrets would enter the "
    "conversation. Pass the file to the program that needs it (--env-file .env, or source .env), "
    "or read a template such as .env.example."
)
TEMPLATES = {"example", "sample", "template", "dist", "defaults"}
READERS = set(
    "cat head tail less more bat nl tac grep egrep fgrep rg sed awk cut sort uniq diff strings "  # noqa: SIM905
    "od xxd base64 jq get-content gc type select-string sls findstr import-csv".split()
)
# the first plain argument of these is a pattern or a script, not a file
PATTERN_FIRST = set("grep egrep fgrep rg sed awk jq select-string sls findstr".split())  # noqa: SIM905
# options whose value is not a file that gets read
NOT_A_FILE = {"--exclude", "--exclude-dir", "--include", "--glob", "--iglob", "-g"}
# words that can stand before the command itself
PREFIXES = set(
    "sudo env command exec time nohup timeout nice xargs then do else elif if while !".split()  # noqa: SIM905
)
GIT_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
SHELLS = {"bash", "sh", "zsh", "pwsh", "powershell"}


def commands(text, ps):
    """The words of each simple command in a shell line, quoted text kept as one word."""
    found = []
    scan(text, 0, ps, "", found)
    return found


def scan(s, i, ps, close, found):
    """Read commands from s[i:] up to `close`, and return the position after it."""
    escape = "`" if ps else "\\"
    words, word, redirect, heredocs = [], None, False, []

    def end_word():
        nonlocal word, redirect
        if word is not None:
            if not redirect:
                words.append(word)
            word, redirect = None, False

    def end_command():
        nonlocal words
        end_word()
        if words:
            found.append(words)
        words = []

    while i < len(s):
        c = s[i]
        if c == close:
            end_command()
            return i + 1
        if ps and s[i : i + 2] in ("@'", '@"'):  # here-string
            stop = s.find("\n" + s[i + 1] + "@", i + 2)
            stop = len(s) if stop < 0 else stop
            word = (word or "") + s[i + 2 : stop]
            i = stop + 3
        elif c == "'":
            stop = s.find("'", i + 1)
            stop = len(s) if stop < 0 else stop
            word = (word or "") + s[i + 1 : stop]
            i = stop + 1
        elif c == '"':
            word = word or ""
            i += 1
            while i < len(s) and s[i] != '"':
                if s[i] == escape and (ps or s[i + 1 : i + 2] in ('"', "\\", "$", "`")):
                    word += s[i + 1 : i + 2]
                    i += 2
                elif s.startswith("$(", i):
                    i = scan(s, i + 2, ps, ")", found)
                elif s[i] == "`":
                    i = scan(s, i + 1, ps, "`", found)
                else:
                    word += s[i]
                    i += 1
            i += 1
        elif c == escape:
            if s[i + 1 : i + 2] not in ("\n", "\r"):
                word = (word or "") + s[i + 1 : i + 2]
            i += 3 if s[i + 1 : i + 3] == "\r\n" else 2
        elif s.startswith("$(", i):
            i = scan(s, i + 2, ps, ")", found)
            word = (word or "") + "$()"
        elif c == "`":
            i = scan(s, i + 1, ps, "`", found)
            word = word or ""
        elif c == "#" and word is None:
            stop = s.find("\n", i)
            i = len(s) if stop < 0 else stop
        elif s.startswith("<<", i) and not s.startswith("<<<", i) and not ps:
            end_word()
            i += 3 if s.startswith("<<-", i) else 2
            while s[i : i + 1] in (" ", "\t"):
                i += 1
            start = i
            while i < len(s) and s[i] not in " \t\r\n;&|<>()":
                i += 1
            heredocs.append(
                s[start:i].replace("'", "").replace('"', "").replace("\\", "")
            )
        elif c == ">" or s.startswith("&>", i):
            if word and word.isdigit():
                word = None
            end_word()
            while s[i : i + 1] in (">", "&", "|"):
                i += 1
            redirect = True  # the target is written, not read
        elif c == "\n":
            end_command()
            i += 1
            # ponytail: a $( ) in an unquoted heredoc body runs, but is not looked at
            for delimiter in heredocs:
                while i < len(s):
                    stop = s.find("\n", i)
                    stop = len(s) if stop < 0 else stop
                    line, i = s[i:stop].strip(), stop + 1
                    if line == delimiter:
                        break
            heredocs = []
        elif c in ";&|":
            end_command()
            i += 1
        elif c == "(":
            end_command()
            i = scan(s, i + 1, ps, ")", found)
        elif (c == "{" and word is None) or (c == "}" and "{" not in (word or "")):
            end_command()
            i += 1
        elif c in " \t\r<":
            end_word()
            i += 1
        else:
            word = (word or "") + c
            i += 1
    end_command()
    return i


def base(word):
    return word.replace("\\", "/").rsplit("/", 1)[-1].lower()


def is_env(path):
    name = base(path)
    if not name.startswith(".env") or name[4:5] not in ("", ".", "*", "?", "[", "{"):
        return False
    return name.rsplit(".", 1)[-1] not in TEMPLATES


def check_words(words, ps):
    while words and (
        words[0].lower() in PREFIXES
        or words[0][:1].isdigit()  # the duration after `timeout`
        or "=" in words[0].split("/")[0]
    ):
        words = words[1:]
    if len(words) > 2 and words[0].startswith("$") and words[1] == "=":
        words = words[2:]
    if not words:
        return None
    name, args = base(words[0]).removesuffix(".exe"), words[1:]
    if name == "git":
        rest = iter(args)
        for arg in rest:
            if arg in GIT_VALUE:
                next(rest, None)
            elif not arg.startswith("-"):
                return STASH if arg.lower() == "stash" else None
    elif name == "eval":
        return check_command(" ".join(args), ps)
    elif name in SHELLS:
        for i, flag in enumerate(args[:-1]):
            if flag.lower() in ("-c", "-lc", "-command"):
                return check_command(args[i + 1], name in ("pwsh", "powershell"))
    elif name in READERS:
        return check_reader(name, args)
    return None


def check_reader(name, args):
    lower = [a.lower() for a in args]
    pattern_given = any(
        a in ("-e", "-f", "-pattern", "--regexp", "--file") for a in lower
    )
    skip_pattern = name in PATTERN_FIRST and not pattern_given
    skip = False
    for arg, low in zip(args, lower):
        if skip:
            skip = False
        elif low in NOT_A_FILE or low in ("-e", "-pattern", "--regexp"):
            skip = True
        elif arg.startswith("-"):
            # PowerShell binds a value with a colon: -Path:.env
            if low.startswith(("-path:", "-literalpath:")) and is_env(
                arg.split(":", 1)[1]
            ):
                return ENV
        elif name == "findstr" and arg.startswith("/"):
            continue
        elif skip_pattern:
            skip_pattern = False
        elif is_env(arg):
            return ENV
    return None


def check_command(text, ps):
    return next(filter(None, (check_words(w, ps) for w in commands(text, ps))), None)


def reason(tool, tool_input):
    """Why this tool call is blocked, or None."""
    if tool in ("Bash", "PowerShell"):
        return check_command(tool_input["command"], tool == "PowerShell")
    if tool == "Read":
        return ENV if is_env(tool_input["file_path"]) else None
    if tool == "Grep":
        glob = tool_input.get("glob") or ""
        named = is_env(tool_input.get("path") or "")
        return ENV if named or (not glob.startswith("!") and is_env(glob)) else None
    return None


def enabled():
    path = os.path.join(
        os.path.expanduser("~"), ".agents", "config", "tol", "command-guard.toml"
    )
    if not os.path.isfile(path):
        return False
    import tomllib

    with open(path, "rb") as f:
        return tomllib.load(f).get("enabled") is True


def main():
    try:
        if not enabled():
            return 0
        import json
        import sys

        payload = json.loads(sys.stdin.buffer.read())
        why = reason(payload["tool_name"], payload["tool_input"])
        if why:
            print(why, file=sys.stderr)
            return 2
    except Exception:  # noqa: BLE001, S110  # a broken guard must not stop all work
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
