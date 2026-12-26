import tempfile

import pytest
from build import find_chrome, link_times, measure, video

HEAD = "# T\nChan | 81m05s | auto-captions en-orig | https://www.youtube.com/watch?v=-sGBeJfB8MU\n"


def test_video_reads_id_and_length():
    assert video(HEAD) == ("-sGBeJfB8MU", 4865)
    with pytest.raises(ValueError):
        video("# T\nno header\n")


def test_link_times():
    page = link_times("a[[2:05]] b[[1:00:21]]", "abcdefghijk", 4000)
    assert "v=abcdefghijk&amp;t=125s" in page and ">2:05</a>" in page
    assert "t=3621s" in page and ">1:00:21</a>" in page


@pytest.mark.parametrize(
    "source",
    [
        "[[9:99]]",
        "[[5:00]]",
        "__TITLE__",
        '<img src="https://x.test/a.png">',
        "<style>@import 'https://x.test/a.css'</style>",
    ],
)
def test_link_times_rejects(source):
    with pytest.raises(ValueError):
        link_times(source, "abcdefghijk", 200)


GOOD = "<main style='height:100vh'><p>fine</p></main>"
PAGES = {
    "tall": ("<p style='height:101vh'>x</p>", "too tall"),
    "row overlap": (
        "<div style='height:20px'><p>one<br>two<br>three</p></div><p>next row</p>",
        "overlaps",
    ),
    "over a box": (
        "<div style='height:20px'>one<br>two<br>three</div><div style='background:#333;height:90px'></div>",
        "runs into another box",
    ),
    "out of its box": (
        "<div style='background:#333;width:40px'><span style='white-space:nowrap'>a long label</span></div>",
        "out of its box",
    ),
    "over a divider": (
        "<div style='height:30px'>one<br>two<br>three</div><p style='border-top:2px solid #555;padding-top:60px'>x</p>",
        "crosses a divider line",
    ),
    "past the edge": (
        "<p style='position:absolute;left:99vw;white-space:nowrap'>label</p>",
        "past the screen edge",
    ),
    "dark on dark": ("<p style='color:#222'>hidden label</p>", "contrast"),
    "tiny": ("<p style='font-size:7px'>small</p>", "only 7.0px"),
}


@pytest.fixture(scope="module")
def check():
    chrome = find_chrome()
    if not chrome:
        pytest.skip("needs Chrome")

    def run(body):
        page = (
            "<!DOCTYPE html><meta charset='utf-8'><style>*{margin:0;box-sizing:border-box}"
            f"body{{background:#111;color:#eee;font:16px sans-serif}}</style><body>{body}"
        )
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            return measure(chrome, page, tmp, [(1280, 720)])["1280x720"]["problems"]

    return run


def test_fit_passes_a_good_page(check):
    assert check(GOOD) == []


@pytest.mark.parametrize("name", PAGES)
def test_fit_catches(check, name):
    body, expected = PAGES[name]
    assert any(expected in p for p in check(body))


def test_fit_checks_every_deck_page(check):
    deck = (
        "<main class='page'>one</main><main class='page' hidden><p style='height:120vh'>two</p></main>"
        "<script>function go(i){document.querySelectorAll('.page').forEach((p,n)=>p.hidden=n!==i)}</script>"
    )
    assert any("too tall" in p for p in check(deck))
