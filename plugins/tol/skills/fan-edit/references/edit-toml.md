# edit.toml

Frame numbers count from 0 in display order, and the end is not included. Boxes, points and `keep_text` use the
coordinates printed by `frame`, where the whole picture is 960 wide.

```toml
[film]
path = 'D:\films\film.mkv'
range = ["0:08:00", "0:36:00"]     # optional: only index this part
# active = [0, 276, 3840, 1884]    # optional: picture area x0, y0, x1, y1 in film pixels, if the black bars were found wrong
# hwaccel = "d3d11va"              # optional: decode on the GPU. Off by default

[encode]                           # optional
crf = 18
preset = "medium"

[[edit]]
name = "throne"                    # letters, digits, - and _
shots = [217, 218]                 # or frames = [25663, 25767], or [[a, b], [c, d]], or time = ["0:18:20", "0:18:24"]
op = "blur"                        # blur, fill, card, replace, remove
strength = 0.06                    # blur size as a part of the picture height
mask = "leia"                      # optional: only inside this tracked mask
# join = 1                         # the mask also covers this many frames before and after. 0 for fast movement
# edge = 2.5                       # softness of the mask's edge, in pixels of a 1920-wide picture. More for blurred movement
# box = [100, 60, 400, 300]        # or only inside this box
keep_text = [150, 360, 810, 430]   # optional: keeps burned-in white subtitles inside this box
# text_min = 0.0027                # lower it when a very short subtitle is lost

[[edit]]
name = "arrival"
frames = [25979, 26257]
op = "card"
fade = 5                           # frames. The visible neighbours fade, hidden frames never show
cards = [{ frames = [25979, 26100], text = "Leia looks up." }, { frames = [26110, 26257], text = "Luke arrives." }]
# text = "One sentence."           # or one text for the whole range

[[edit]]
name = "dance"
frames = [17000, 19040]            # these frames go, with their sound, subtitles and chapters
op = "remove"
transition = "wipe-up"             # cut (default), dissolve, wipe-up, wipe-down, wipe-left, wipe-right
transition_frames = 24             # uses this many frames before the scene and after it, so the film gets that much shorter too

[mask.leia]
frames = [25663, 25767]
prompt_frame = 25700               # a frame where the subject is easy to see
box = [100, 124, 475, 470]
points = [[325, 409, 1], [400, 219, 0]]    # 1: part of it, 0: not part of it
# parts that stay as they are in the film: head, neck, hair, each arm, each hand, jewelry
keep = [{ box = [340, 124, 495, 314], points = [[430, 234, 1]] }, { box = [100, 250, 220, 470] }]
# parts in front of the new content, such as a chain, a braid or a hand on a waist. The new content is drawn behind them
# too, and the film's own pixels go on top with a tight edge
front = [{ box = [300, 200, 340, 460], points = [[320, 330, 1]] }]
grow = 15                          # how far the area is widened, in pixels of a 1920-wide picture
# below_keep = true                # nothing above the lower edge of the first protected part

[generate]
style = "Cinematic 1983 fantasy film still, 35mm film grain."
# steps, seed, negative, max_frames and the model file names: see DEFAULTS in scripts/generate.py

[look.robe]
prompt = "wearing the exact costume from the reference image: a muted dark sand robe with a high draped collar"
# negative = "..."                 # no effect with the fast mode that this tool uses. Say in prompt what should be there
ref = "refs/robe.png"
# fabric = "#2c201e"               # optional: start from plain cloth in this color, to hold the outline. It can make the cloth flat
# start = 0.88                     # with fabric: how much the model may change that cloth. Below 0.8 it stays flat or gets blurry
# light = 0.4                      # with fabric: how strongly the film's light and shadow show on the starting cloth

[[edit]]
name = "throne-robe"
frames = [25663, 25744]            # at most 81 frames
op = "replace"
mask = "leia"
look = "robe"
scene = "Dim warm candlelight. A woman with dark braided hair sits leaning on one arm,"
# size = [960, 400]                # another shape of the model's picture, for a mask that does not fit. Multiples of 16
# ref = "refs/robe-top.png"        # another reference for this shot, such as the upper half for a close-up
# fabric, start, light, seed       # for this shot only. Another light outdoors needs another fabric color
# version = "3f2a9c01b7de"         # stay at this render. Older ones are kept in gen/<edit>/old/

[[edit]]
name = "without-guard"
frames = [30100, 30180]
op = "replace"
mask = "guard"
picture = 30400                    # one still picture behind everything that stays: a film frame without the guard,
                                   # or the name of a replace edit of one frame that shows the clean background
```

Edits on the same frames are applied in the order of the file. An unknown setting is an error.
Frame numbers always mean the original film, also after a removed scene. Edits inside a removed scene are skipped.

When several agents work on one project, only one of them writes `edit.toml`. The others return their settings as text.

🤖 Generated with stochastic optimism by clankers 🤖
