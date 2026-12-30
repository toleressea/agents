# /// script
# requires-python = ">=3.11"
# dependencies = ["av>=14", "numpy>=2", "opencv-python-headless>=4.10", "pillow>=11", "torch", "torchvision", "transformers>=5"]
# ///
"""Follows a person or object through a shot with SAM 2.1.

  uv run track.py -p <project> mask <name>                  tracks [mask.<name>] from edit.toml
  uv run track.py -p <project> cutout <picture> <out.png> --box x0 y0 x1 y1 [--point x y 0|1 ...]
                                                            cuts a costume or object out onto white, as a reference
"""
import argparse
import sys

import cv2
import numpy as np

from film import PROXY_W, EditError, Film, check_keys

MODEL = "facebook/sam2.1-hiera-small"


def segment(images, prompt_frame, box, points):
    """Masks for all images, from a box and points on one of them. Point label 0 means: not this object."""
    import torch
    from transformers import Sam2VideoModel, Sam2VideoProcessor

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    m, pr = Sam2VideoModel.from_pretrained(MODEL).eval().to(dev), Sam2VideoProcessor.from_pretrained(MODEL)
    h, w = images[0].size[::-1]
    out = np.zeros((len(images), h, w), np.uint8)
    s = pr.init_video_session(video=images, inference_device=dev, dtype=torch.float32)
    extra = dict(input_points=[[[p[:2] for p in points]]], input_labels=[[[int(p[2]) for p in points]]]) if points else {}
    pr.add_inputs_to_inference_session(inference_session=s, frame_idx=prompt_frame, obj_ids=1, input_boxes=[[box]], **extra)

    def keep(r):
        out[r.frame_idx] = pr.post_process_masks([r.pred_masks], original_sizes=[[h, w]], binarize=True)[0][0, 0].cpu().numpy()

    with torch.inference_mode():
        keep(m(inference_session=s, frame_idx=prompt_frame))
        for back in (False, True):
            if len(images) > 1 and (prompt_frame or not back):
                for r in m.propagate_in_video_iterator(s, start_frame_idx=prompt_frame, reverse=back):
                    keep(r)
    return out


def ellipse(n):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(1, int(n)),) * 2)


def fill_holes(m):
    c, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = np.zeros_like(m)
    cv2.drawContours(out, c, -1, 1, -1)
    return out


def solid(m, smallest=250):
    """Closes small gaps and drops stray specks of a protected part."""
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, ellipse(9))
    n, l, t, _ = cv2.connectedComponentsWithStats(m)
    return np.isin(l, [i for i in range(1, n) if t[i, 4] > smallest]).astype(np.uint8)


def finish(thing, keep, grow, close, fill, below):
    """Closes gaps and widens the area, then takes the protected parts out again."""
    m = cv2.morphologyEx(thing, cv2.MORPH_CLOSE, ellipse(close))
    parts = [solid(k) for k in keep]
    safe = np.maximum.reduce(parts) if parts else np.zeros_like(m)
    m = cv2.dilate(m & (1 - safe), ellipse(grow))
    m = fill_holes(m) if fill else m
    low = np.flatnonzero(parts[0].any(1)) if below and parts else []
    if len(low):
        m[: max(0, low[-1] - 22)] = 0
    return m & (1 - cv2.dilate(safe, ellipse(3)))


def cmd_mask(args):
    from PIL import Image

    film = Film(args.project)
    if not film.ready:
        raise EditError("run index first")
    c = film.cfg.get("mask", {}).get(args.name)
    if not c:
        raise EditError(f"no [mask.{args.name}] in edit.toml")
    check_keys(c, ("frames", "prompt_frame", "box", "points", "keep", "front", "grow", "close", "fill", "below_keep"), f"[mask.{args.name}]")
    a, b = c["frames"]
    f0 = c.get("prompt_frame", a)
    if not a <= f0 < b:
        raise EditError("prompt_frame is outside the mask's frames")
    w = min(film.W, 1920)
    h, s = round(film.H * w / film.W), w / PROXY_W
    mat = ":in_color_matrix=bt709" if film.meta["color"].get("color_space") in ("bt709", None) else ""
    im = [Image.frombytes("RGB", (w, h), r) for r in film.frames(a, b, f"scale={w}:{h}:flags=area{mat}", "rgb24", w * h * 3)]
    pts = lambda P: [[p[0] * s, p[1] * s, p[2]] for p in P]
    box = lambda B: [v * s for v in B]
    thing = segment(im, f0 - a, box(c["box"]), pts(c.get("points", [])))
    keep = [segment(im, f0 - a, box(k["box"]), pts(k.get("points", []))) for k in c.get("keep", [])]
    empty = int((thing.sum((1, 2)) == 0).sum())
    M = np.stack([finish(thing[i], [k[i] for k in keep], c.get("grow", 15), c.get("close", 21), c.get("fill", True), c.get("below_keep", False)) for i in range(b - a)])
    pack, front, layers = lambda A: np.stack([np.packbits(m) for m in A]), None, {}
    if c.get("front"):
        front = np.maximum.reduce([segment(im, f0 - a, box(k["box"]), pts(k.get("points", []))) for k in c["front"]])
        # new content is also drawn behind these parts. Far from the mask they only cross the background, so they stay out
        M = np.stack([m | (p & cv2.dilate(m, ellipse(31))) for m, p in zip(M, front)])
        layers["front"] = pack(front)
    (film.dir / "masks").mkdir(exist_ok=True)
    np.savez_compressed(film.dir / "masks" / f"{args.name}.npz", a=a, shape=[h, w], bits=pack(M), **layers)
    cells = []
    for i in np.unique(np.linspace(0, b - a - 1, 12).astype(int)):
        v = np.asarray(im[i])[..., ::-1].astype(float)
        v[M[i] > 0] = v[M[i] > 0] * 0.5 + np.array([0, 0, 255]) * 0.5
        for k in keep:
            v[k[i] > 0] = v[k[i] > 0] * 0.6 + np.array([0, 255, 0]) * 0.4
        if front is not None:
            v[front[i] > 0] = v[front[i] > 0] * 0.4 + np.array([0, 255, 255]) * 0.6
        v = cv2.resize(v.astype(np.uint8), (640, round(640 * h / w)), interpolation=cv2.INTER_AREA)
        cv2.putText(v, str(a + i), (5, 20), 0, 0.6, (0, 255, 255), 1, cv2.LINE_AA)
        cells.append(v)
    cells += [cells[0] * 0] * (-len(cells) % 3)
    p = film.dir / "masks" / f"{args.name}.jpg"
    cv2.imwrite(str(p), np.vstack([np.hstack(cells[i : i + 3]) for i in range(0, len(cells), 3)]))
    print(f"{b - a} frames, {empty} without a match\n{p}")


def cmd_cutout(args):
    from PIL import Image

    im = Image.open(args.picture).convert("RGB")
    P = [list(map(float, args.point[i : i + 3])) for i in range(0, len(args.point or []), 3)]
    m = fill_holes(cv2.morphologyEx(segment([im], 0, args.box, P)[0], cv2.MORPH_CLOSE, ellipse(15)))
    y, x = np.nonzero(m)
    if not len(x):
        raise EditError("nothing found in that box")
    a = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1)[..., None]
    out = np.asarray(im)[..., ::-1] * a + 255 * (1 - a)
    cv2.imwrite(args.out, out[y.min() : y.max() + 1, x.min() : x.max() + 1].astype(np.uint8))
    print(args.out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-p", "--project", default=".")
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("mask")
    c.add_argument("name")
    c = s.add_parser("cutout")
    c.add_argument("picture")
    c.add_argument("out")
    c.add_argument("--box", type=float, nargs=4, required=True)
    c.add_argument("--point", nargs="*")
    a = p.parse_args()
    try:
        {"mask": cmd_mask, "cutout": cmd_cutout}[a.cmd](a)
    except EditError as e:
        sys.exit(f"error: {e}")
