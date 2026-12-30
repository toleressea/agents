[Back to the README](../README.md)

# Develop

Load the working copy without installing:

```
claude --plugin-dir plugins/tol
```

Skills are in [plugins/tol/skills](../plugins/tol/skills) and commands are in
[plugins/tol/commands](../plugins/tol/commands). Each test file sits next to the script it tests
and is named `test_*.py`.
[scenarios](../scenarios/README.md) holds fixed runs that show how the skills behave.

Run every check the same way [CI](../.github/workflows/check.yml) does:

```
python3 scripts/check.py
```

It needs [uv](https://docs.astral.sh/uv/) and, for the plugin check, `claude`. A test file is
either for pytest, or a script that prints a line starting with `ok`. A file where no test ran
fails. `--all` adds the fan-edit film test, which needs ffmpeg and is slow.

🤖 Generated with stochastic optimism by clankers 🤖
