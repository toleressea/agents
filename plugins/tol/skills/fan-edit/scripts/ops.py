"""The edits. Each one works on 10-bit planar 4:2:0 frames and leaves everything outside its area untouched."""
import json
from functools import lru_cache

import cv2
import numpy as np

from film import EDIT_KEYS, PROXY_W, EditError, check_keys, gen_folder
from remove import cuts

OPS = ("blur", "fill", "card", "replace")
BLACK, MID = 64, 512


def planes(f, W, H):
    """Luma and the two chroma planes, as views into the frame buffer."""
    c = f[W * H :].reshape(2, H // 2, W // 2)
    return [f[: W * H].reshape(H, W), c[0], c[1]]


def half(a):
    return cv2.resize(a, (a.shape[1] // 2, a.shape[0] // 2), interpolation=cv2.INTER_AREA)


def wide_blur(p, sigma, weight=None):
    """Large gaussian through a small copy. With a weight, only weighted pixels feed the result."""
    k = max(1, int(sigma / 7))
    small = lambda x: cv2.resize(x, (max(1, x.shape[1] // k), max(1, x.shape[0] // k)), interpolation=cv2.INTER_AREA)
    g = lambda x: cv2.GaussianBlur(x, (0, 0), sigma / k, borderType=cv2.BORDER_REPLICATE)
    p = p.astype(np.float32)
    if weight is None:
        q = g(small(p))
    else:
        q = g(small(p * weight)) / np.maximum(g(small(weight)), 0.004)
    return cv2.resize(q, (p.shape[1], p.shape[0]), interpolation=cv2.INTER_CUBIC)


def bgr_to_yuv(im, space):
    """8-bit BGR to 10-bit limited range luma and half-size chroma."""
    kr, kb = (0.2126, 0.0722) if space == "bt709" else (0.299, 0.114)
    b, g, r = [im[..., i].astype(np.float32) / 255 for i in range(3)]
    y = kr * r + (1 - kr - kb) * g + kb * b
    return [64 + 876 * y, half(512 + 896 * (b - y) / (2 - 2 * kb)), half(512 + 896 * (r - y) / (2 - 2 * kr))]


@lru_cache(1)
def dither(H, W):
    """Fixed noise that hides banding in smooth areas."""
    return np.random.default_rng(0).uniform(-0.5, 0.5, (H, W)).astype(np.float32)


class Edit:
    """One edit over frames a..b-1. `touched` also covers visible frames that fade next to a card."""

    def __init__(self, film, e, hidden):
        self.film, self.e, self.name, self.a, self.b = film, e, e["name"], e["a"], e["b"]
        self.op = e.get("op")
        if self.op not in OPS:
            raise EditError(f"{self.name}: op must be one of {', '.join(OPS)}, remove")
        self.hidden, self.fade = hidden, int(e.get("fade", 5 if self.op == "card" else 0))
        self.touched = range(max(film.first, self.a - self.fade), min(film.last, self.b + self.fade))
        W, H = film.W, film.H
        self.s = W / PROXY_W
        self.noise = dither(H, W)
        self.mask = self._load_mask() if e.get("mask") else None
        self.caps = self._captions(e["keep_text"]) if e.get("keep_text") else {}
        self.texts = self._texts() if self.op == "card" else []
        if self.op == "replace":
            self._load_generated()

    # --- where ---------------------------------------------------------------
    def _load_mask(self):
        p = self.film.dir / "masks" / f"{self.e['mask']}.npz"
        if not p.exists():
            raise EditError(f"{self.name}: mask not found, run: track {self.e['mask']}")
        z = np.load(p)
        if z["a"] > self.a or z["a"] + len(z["bits"]) < self.b:
            raise EditError(f"{self.name}: mask {self.e['mask']} covers frames {z['a']}-{z['a'] + len(z['bits'])}, the edit needs {self.a}-{self.b}")
        return dict(a=int(z["a"]), bits=z["bits"], front=z["front"] if "front" in z.files else None, shape=tuple(z["shape"]))

    def raw_mask(self, i, layer="bits"):
        m, k = self.mask, i - self.mask["a"]
        h, w = m["shape"]
        return np.unpackbits(m[layer][k], count=h * w).reshape(h, w)

    def alpha(self, i):
        """Soft area of the edit at film size, or None for the whole picture."""
        W, H = self.film.W, self.film.H
        if self.mask:
            # neighbouring frames are joined, so one weak frame does not uncover anything
            j = int(self.e.get("join", 1))
            lo, hi = max(self.a, i - j), min(self.b, i + j + 1)
            m = np.maximum.reduce([self.raw_mask(j) for j in range(lo, hi)]).astype(np.float32)
            m = cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR)
            m = np.clip(cv2.GaussianBlur(m, (0, 0), max(self.e.get("edge", 2.5), 0.3) * W / 1920) * 1.6, 0, 1)
            if self.mask["front"] is not None:
                # a tight edge from this frame only: a soft or joined one leaves a rim of the old picture around a chain
                t = cv2.resize(self.raw_mask(i, "front").astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
                m *= 1 - cv2.GaussianBlur(t, (0, 0), 0.7 * W / 1920)
            return m
        if self.e.get("box"):
            x0, y0, x1, y1 = [round(v * self.s) for v in self.e["box"]]
            a = np.zeros((H, W), np.float32)
            a[y0:y1, x0:x1] = 1
            return a
        return None

    # --- burned-in subtitles -------------------------------------------------
    def _captions(self, box):
        """Finds still, white burned-in text inside the box and returns its shape per frame."""
        f, s = self.film, self.film.W / 3840
        x0, y0, x1, y1 = [round(v * self.s) // 2 * 2 for v in box]
        w, h = x1 - x0, y1 - y0
        v = np.stack([np.frombuffer(r, np.uint16)[: w * h].reshape(h, w)
            for r in f.frames(self.a, self.b, f"crop={w}:{h}:{x0}:{y0}", size=w * h * 3)])
        odd = lambda n: max(1, round(n * s)) | 1
        on = (v > 800).sum((1, 2)) > self.e.get("text_min", 0.0027) * f.W * f.W
        edge, out = np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0])), {}
        for p, q in zip(edge[::2], edge[1::2]):
            m = v[p:q].min(0).astype(np.float32)
            al = np.clip((m - 480) / 380, 0, 1)
            al = al * al * (3 - 2 * al)
            # soft edges only next to solid text white, so bright cloth cannot leak in
            core = cv2.morphologyEx((m > 780).astype(np.uint8), cv2.MORPH_OPEN, np.ones((odd(5), odd(5))))
            al *= cv2.dilate(core, np.ones((odd(9), odd(9))))
            hole = cv2.dilate((al > 0.02).astype(np.uint8), np.ones((odd(25), odd(25)))).astype(np.float32)
            full = []
            for z in (al, hole):
                t = np.zeros((f.H, f.W), np.float32)
                t[y0:y1, x0:x1] = z
                full.append(t)
            out.update({self.a + i: full for i in range(p, q)})
        return out

    # --- cards ---------------------------------------------------------------
    def _texts(self):
        from PIL import Image, ImageDraw, ImageFont

        e, f, out = self.e, self.film, []
        items = e.get("cards") or ([{"text": e["text"]}] if e.get("text") else [])
        size = round(e.get("text_size", 0.04) * f.H)
        for name in filter(None, (e.get("font"), "segoeui.ttf", "DejaVuSans.ttf", "Helvetica.ttc")):
            try:
                font = ImageFont.truetype(name, size)
                break
            except OSError:
                pass
        else:
            font = ImageFont.load_default(size)
        for t in items:
            a, b = t.get("frames", [self.a, self.b])
            im = Image.new("L", (f.W, f.H))
            ImageDraw.Draw(im).multiline_text((f.W // 2, round(f.H * e.get("text_y", 0.46))), t["text"], font=font, fill=255, anchor="mm", align="center")
            if im.getbbox() and (im.getbbox()[0] < f.W * 0.05 or im.getbbox()[2] > f.W * 0.95):
                raise EditError(f"{self.name}: text is too wide, add a line break: {t['text']!r}")
            out.append((a, b, np.asarray(im, np.float32) / 255))
        return out

    # --- generated picture ---------------------------------------------------
    def _load_generated(self):
        self.shift = None
        if "picture" in self.e:
            return self._load_picture(self.e["picture"])
        g = gen_folder(self.film, self.e)
        if not (g / "meta.json").exists() or not self.mask:
            raise EditError(f"{self.name}: replace needs a mask and generated frames, run: gen {self.name}")
        self.gen = json.loads((g / "meta.json").read_text())
        if self.e.get("version", self.gen["key"]) != self.gen["key"]:
            raise EditError(f"{self.name}: no version {self.e['version']}. The newest is {self.gen['key']}, older ones are in {g / 'old'}")
        out = g / "out"
        have = len(list(out.glob("*.png")))
        if self.gen["a"] != self.a or self.gen["b"] != self.b or have < self.b - self.a:
            raise EditError(f"{self.name}: generated frames do not match this edit ({have} of {self.b - self.a}), run gen again")
        self.new_picture = lambda i: cv2.imread(str(out / f"{i - self.a:05d}.png"))

    def _load_picture(self, which):
        """One still picture behind everything that stays: a film frame, or the first frame of another replace edit."""
        f = self.film
        if not self.mask:
            raise EditError(f"{self.name}: replace needs a mask")
        if isinstance(which, int):
            crop = [0, 0, f.W, f.H]
            (im,) = [r[..., ::-1].copy() for r in f.crop_frames(which, which + 1, crop, f.W, f.H)]
        else:
            g = f.dir / "gen" / which
            if not (g / "meta.json").exists():
                raise EditError(f"{self.name}: picture must be a frame number or a generated replace edit, run: gen {which}")
            crop, im = json.loads((g / "meta.json").read_text())["crop"], cv2.imread(str(g / "out" / "00000.png"))
        y, x = np.nonzero(np.maximum.reduce([self.raw_mask(i) for i in range(self.a, self.b)]))
        s, pad = f.W / self.mask["shape"][1], f.W / 100
        if len(x) and (x.min() * s < crop[0] - pad or y.min() * s < crop[1] - pad or x.max() * s > crop[0] + crop[2] + pad or y.max() * s > crop[1] + crop[3] + pad):
            raise EditError(f"{self.name}: the mask is larger than the picture of {which}")
        self.gen, self.new_picture = dict(crop=crop), lambda i: im

    def _brightness(self):
        """Brightness difference between film and generated picture next to the mask, per frame, smoothed over time against flicker."""
        f, (x, y, w, h), s, d = self.film, self.gen["crop"], self.mask["shape"][1] / self.film.W, []
        gh, gw = self.new_picture(self.a).shape[:2]
        k = lambda n: np.ones((round(n * f.W / 1920 * gw / w) | 1,) * 2, np.uint8)
        luma = lambda im: bgr_to_yuv(im, f.meta["color"]["color_space"] or "bt709")[0]
        for i, old in enumerate(f.crop_frames(self.a, self.b, self.gen["crop"], gw, gh)):
            m = self.raw_mask(self.a + i)[round(y * s) : round((y + h) * s), round(x * s) : round((x + w) * s)]
            m = cv2.resize(m, (gw, gh), interpolation=cv2.INTER_NEAREST)
            r = (cv2.dilate(m, k(61)) & (1 - cv2.dilate(m, k(9)))) > 0
            new = self.new_picture(self.a + i)
            d.append(np.median(luma(old[..., ::-1])[r] - luma(new)[r]) if r.sum() > 100 else np.nan)
        d = np.array(d)
        near = lambda v: np.convolve(v, np.exp(-np.arange(-12, 13) ** 2 / 50), "full")[12:-12]
        return near(np.nan_to_num(d)) / np.maximum(near(np.isfinite(d).astype(float)), 1e-6)

    def _generated(self, Y, i, alpha):
        """Fits the generated crop to the film: size, brightness next to the mask, and grain."""
        f, (x, y, w, h) = self.film, self.gen["crop"]
        if self.shift is None:
            self.shift = self._brightness()
        im = self.new_picture(i)
        new = bgr_to_yuv(cv2.resize(im, (w, h), interpolation=cv2.INTER_LANCZOS4), f.meta["color"]["color_space"] or "bt709")
        inside = np.zeros((f.H, f.W), np.uint8)
        inside[y : y + h, x : x + w] = 1
        k = lambda n: np.ones((round(n * f.W / 1920) | 1,) * 2, np.uint8)
        m = (alpha > 0.02).astype(np.uint8)
        ring = (cv2.dilate(m, k(61)) & (1 - cv2.dilate(m, k(9))) & inside) > 0
        out = []
        for c, (old, n) in enumerate(zip(Y, new)):
            d = 2 if c else 1
            p = old.astype(np.float32).copy()
            area = p[y // d : (y + h) // d, x // d : (x + w) // d]
            r = ring[::d, ::d][y // d : (y + h) // d, x // d : (x + w) // d]
            # brightness only: a color shift measured on skin next to the mask would tint the cloth
            if c == 0:
                n = n + self.shift[i - self.a]
            if c == 0 and r.sum() > 200:
                hp = lambda z: z - cv2.GaussianBlur(z, (0, 0), 1.5 * f.W / 1920)
                ho = hp(area)
                calm = r & (cv2.GaussianBlur(np.abs(ho), (0, 0), 6) < np.median(np.abs(ho)[r]) * 1.5)
                if calm.sum() > 200:
                    miss = max(ho[calm].var() - hp(n)[calm].var(), 0) ** 0.5
                    z = cv2.GaussianBlur(np.random.default_rng(i).standard_normal(n.shape).astype(np.float32), (0, 0), 0.7 * f.W / 1920)
                    n = n + z * miss / max(hp(z).std(), 1e-6)
            area[:] = n
            out.append(p)
        return out

    # --- apply ---------------------------------------------------------------
    def apply(self, src, i):
        """Returns the edited copy of one frame buffer."""
        f = self.film
        out = src.copy()
        P, O = planes(src, f.W, f.H), planes(out, f.W, f.H)
        if not self.a <= i < self.b:
            if not self.hidden[i]:  # fade the visible neighbours, never a hidden frame
                k = ((self.a - i) if i < self.a else (i - self.b + 1)) / (self.fade + 1)
                for p, o, z in zip(P, O, (BLACK, MID, MID)):
                    o[:] = np.rint((p.astype(np.float32) - z) * k + z)
            return out
        alpha = self.alpha(i)
        text, hole = self.caps.get(i, (None, None))
        x0, y0, x1, y1 = f.active
        full = np.zeros((f.H, f.W), np.float32)
        full[y0:y1, x0:x1] = 1
        area = full if alpha is None else alpha * full
        if self.op == "replace":
            new = self._generated(P, i, area)
        for c, (p, o) in enumerate(zip(P, O)):
            d = 2 if c else 1
            sc = half if c else (lambda z: z)
            if self.op == "blur":
                sigma = self.e.get("strength", 0.06) * f.H / d
                box = np.s_[y0 // d : y1 // d, x0 // d : x1 // d]
                w = None
                if alpha is not None or hole is not None:
                    w = np.ones(p.shape, np.float32)
                    if self.mask:  # blur the surroundings in, or a body stays visible as a skin-colored shape
                        w *= 1 - sc(cv2.dilate((area > 0.02).astype(np.float32), np.ones((9, 9))))
                    if hole is not None:
                        w *= 1 - sc(hole)
                    w = w[box]
                n = p.astype(np.float32).copy()
                n[box] = wide_blur(p[box], sigma, w)
                n += self.noise[: p.shape[0], : p.shape[1]]
            elif self.op == "replace":
                n = new[c]
            else:
                y, u, v = self.e.get("color", [BLACK, MID, MID])
                n = np.full(p.shape, (y, u, v)[c], np.float32)
                if c == 0:
                    for a, b, t in self.texts:
                        if a <= i < b:
                            n = np.maximum(n, BLACK + t * 750 * min(1, (i - a + 1) / max(self.fade, 1), (b - i) / max(self.fade, 1)))
            al = sc(area)
            r = p * (1 - al) + n * al
            if text is not None:
                t = sc(text)
                r = r * (1 - t) + (p if c == 0 else float(MID)) * t
            r = np.rint(r)
            o[:] = np.clip(r, 4, 1019)
        return out


def load_edits(film, only=None, change=None):
    """All edits, ready to apply. `only` picks one by name and `change` replaces its settings."""
    L = film.edits()
    check_keys(change or {}, EDIT_KEYS, "--set")
    if only:
        L = [{**e, **(change or {})} for e in L if e["name"] == only]
        if not L:
            raise EditError(f"no edit named {only}")
    else:  # edits inside a removed scene are not needed
        C = cuts(film)
        L = [e for e in L if e.get("op") == "remove" or not any(c.a <= e["a"] and e["b"] <= c.b - c.n for c in C)]
    hidden = np.zeros(len(film.pts), bool)
    for e in L:
        if e.get("op") in ("card", "fill") and not e.get("mask") and not e.get("box"):
            hidden[e["a"] : e["b"]] = True
    return lambda a, b: [Edit(film, e, hidden) for e in L if e.get("op") != "remove" and e["a"] - 60 < b and e["b"] + 60 > a], L


def blend(film, old, new, t, kind):
    """One frame of a transition. t runs from 0, all old, to 1, all new. A wipe is named after the way its edge moves."""
    x0, y0, x1, y1 = film.active
    out = old.copy()
    for c, (p, q, o) in enumerate(zip(*[planes(z, film.W, film.H) for z in (old, new, out)])):
        d = 2 if c else 1
        box = np.s_[y0 // d : y1 // d, x0 // d : x1 // d]
        w = t
        if kind != "dissolve":
            n, soft = (p[box].shape[0], 0.04) if kind in ("wipe-up", "wipe-down") else (p[box].shape[1], 0.04)
            far = (np.arange(n, dtype=np.float32) + 0.5) / n
            far = 1 - far if kind in ("wipe-up", "wipe-left") else far
            w = np.clip((t * (1 + soft) - far) / soft, 0, 1)
            w = w[:, None] if kind in ("wipe-up", "wipe-down") else w[None]
        o[box] = np.rint(p[box] * (1 - w) + q[box] * w)
    return out


def edited(film, edits, a, b, C=()):
    """Yields (frame number, film frame, edited frame) for a..b-1, without the scenes that the cuts C remove."""

    def part(lo, hi):
        if lo >= hi:
            return
        for i, raw in zip(range(lo, hi), film.frames(lo, hi)):
            src = np.frombuffer(raw, np.uint16)
            out = src
            for e in edits:
                if i in e.touched:
                    out = e.apply(out, i)
            yield i, src, out

    for c in C:
        if c.a < b and c.b > a:
            yield from part(a, c.a - c.n)
            for k, ((i, src, x), (_, _, y)) in enumerate(zip(part(c.a - c.n, c.a), part(c.b - c.n, c.b))):
                yield i, src, blend(film, x, y, (k + 1) / (c.n + 1), c.kind)
            a = c.b
    yield from part(a, b)
