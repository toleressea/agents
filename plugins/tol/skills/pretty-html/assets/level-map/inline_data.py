# usage: inline_data.py <level-map.html> <data.json> <out.html> [hook.js ...]
# puts the data at /*DATA*/null and the hook scripts (sample drawings, a self-test) at /*HOOKS*/
import sys
from pathlib import Path

page, data, out, *hooks = sys.argv[1:]
html = (
    Path(page)
    .read_text(encoding="utf-8")
    .replace("/*DATA*/null", Path(data).read_text(encoding="utf-8"))
)
html = html.replace(
    "/*HOOKS*/", "\n".join(Path(h).read_text(encoding="utf-8") for h in hooks)
)
Path(out).write_text(html, encoding="utf-8")
