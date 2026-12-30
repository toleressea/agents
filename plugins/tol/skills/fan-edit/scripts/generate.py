"""Draws new content inside a tracked mask with Wan 2.1 VACE, using one fixed reference picture per look."""
import hashlib
import io
import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

from film import PROXY_W, EditError, check_keys
from ops import Edit, load_edits

sys.path.append(str(Path(__file__).resolve().parents[2] / "render-farm" / "scripts"))
from farm import FarmError, farm, node  # noqa: E402

GRAY = 127
DEFAULTS = dict(style="Cinematic film still, 35mm film grain.", negative="blurry, distorted hands, extra limbs, overexposed", steps=6, seed=7, long_side=832, short_side=480, max_frames=81,
    unet="vace-Q5_K_M.gguf", lora="lightx2v.safetensors", clip="umt5_xxl_fp8.safetensors", vae="wan_2.1_vae.safetensors")


def crop_for(film, masks, cfg):
    """One fixed crop for the whole shot, with room around the mask, in the shape the model wants."""
    s = film.W / masks.shape[2]
    y, x = np.nonzero(masks.any(0))
    if not len(x):
        raise EditError("the mask is empty")
    ax0, ay0, ax1, ay1 = film.active
    x0, x1, y0, y1 = max(x.min() * s, ax0), min((x.max() + 1) * s, ax1), max(y.min() * s, ay0), min((y.max() + 1) * s, ay1)
    w, h = (x1 - x0) * 1.3, (y1 - y0) * 1.3
    gw, gh = (cfg["long_side"], cfg["short_side"]) if w >= h else (cfg["short_side"], cfg["long_side"])
    w = max(w, h * gw / gh)
    k = min(1, (ax1 - ax0) / w, (ay1 - ay0) / (w * gh / gw))
    w, h = int(w * k) // 2 * 2, int(w * k * gh / gw) // 2 * 2
    # 1% is rounding. More would leave a strip of the old picture at the edge of the mask
    if w < (x1 - x0) * 0.99 or h < (y1 - y0) * 0.99:
        raise EditError(f"the mask needs {x1 - x0:.0f}x{y1 - y0:.0f} film pixels, but one crop covers {w}x{h}. Split the edit where the subject moves, or give it a size with another shape, such as [960, 400]")
    left = int(np.clip((x0 + x1 - w) / 2, ax0, ax1 - w)) // 2 * 2
    top = int(np.clip((y0 + y1 - h) / 2, ay0, ay1 - h)) // 2 * 2
    return [left, top, w, h], gw, gh


def letterbox(path, w, h):
    im = cv2.imread(str(path))
    if im is None:
        raise EditError(f"reference picture not found: {path}")
    k = min(w * 0.96 / im.shape[1], h * 0.96 / im.shape[0])
    im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    out = np.full((h, w, 3), 255, np.uint8)
    y, x = (h - im.shape[0]) // 2, (w - im.shape[1]) // 2
    out[y : y + im.shape[0], x : x + im.shape[1]] = im
    return out


class Job:
    def __init__(self, film, e, look_name, frames, name, out):
        self.cfg = {**DEFAULTS, **film.cfg.get("generate", {})}
        check_keys(self.cfg, DEFAULTS, "[generate]")
        if e.get("size"):
            if any(v % 16 for v in e["size"]):
                raise EditError(f"{e['name']}: both numbers in size must be multiples of 16")
            self.cfg.update(long_side=max(e["size"]), short_side=min(e["size"]))
        look = film.cfg.get("look", {}).get(look_name)
        if not look:
            raise EditError(f"{e['name']}: no [look.{look_name}] in edit.toml")
        check_keys(look, ("prompt", "negative", "ref", "fabric", "start", "light"), f"[look.{look_name}]")
        self.cfg["seed"] = e.get("seed", self.cfg["seed"])
        a, b = frames
        self.film, self.name, self.out, self.a, self.b, n = film, name, Path(out), a, b, b - a
        if n > self.cfg["max_frames"]:
            raise EditError(f"{e['name']}: {n} frames is more than {self.cfg['max_frames']}. Split it into several edits and check the join between them")
        self.frames = (n + 2) // 4 * 4 + 1 if n > 1 else 1  # the model needs 4k+1 frames
        self.count = n
        whole = Edit(film, {**e, "op": "blur"}, np.zeros(len(film.pts), bool))
        if not whole.mask:
            raise EditError(f"{e['name']}: replace needs a mask")
        self.caps = whole.caps
        self.masks = np.stack([whole.raw_mask(i) for i in range(e["a"], e["b"])])
        self.crop, self.gw, self.gh = crop_for(film, self.masks, self.cfg)
        self.masks = self.masks[a - e["a"] : b - e["a"]]
        self.text = f"{self.cfg['style']} {e.get('scene', '')} {look['prompt']}".strip()
        self.neg = f"{look.get('negative', '')}, {self.cfg['negative']}".strip(", ")
        ref = e.get("ref") or look.get("ref")
        self.ref = letterbox(film.dir / ref, self.gw, self.gh) if ref else None
        pick = lambda k, d=None: e.get(k, look.get(k, d))
        # without a fabric color the model starts from noise and invents the outline and the light
        self.fabric = np.array([int(pick("fabric").lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)], np.float32) if pick("fabric") else None
        self.start, self.light = (pick("start", 0.88), pick("light", 0.4)) if pick("fabric") else (1.0, 0)
        if not 0 < self.start <= 1:
            raise EditError(f"{e['name']}: start must be above 0 and at most 1")
        h = hashlib.sha256(json.dumps([self.text, self.neg, self.cfg, self.crop, a, b, e.get("keep_text"), e.get("text_min"), pick("fabric"), self.start, self.light], sort_keys=True).encode())
        h.update(np.packbits(self.masks).tobytes())
        h.update(self.ref.tobytes() if ref else b"")
        self.key = h.hexdigest()[:12]

    def done(self):
        old = self.out / "old" / self.key
        if self.current() != self.key and old.exists():  # settings that were rendered before
            self.archive()
            shutil.rmtree(self.out / "out", ignore_errors=True)
            for p in old.iterdir():
                p.rename(self.out / p.name)
            old.rmdir()
        return self.current() == self.key

    def current(self):
        m = self.out / "meta.json"
        return json.loads(m.read_text())["key"] if m.exists() else None

    def archive(self):
        """Keeps the present result as a version, because the operator may like it better than the next one."""
        k = self.current()
        if k and k != self.key:
            d = self.out / "old" / k
            d.mkdir(parents=True, exist_ok=True)
            for n in ("out", "meta.json"):
                (self.out / n).rename(d / n)

    def pack(self):
        """Frames with the masked area gray, the mask, and with a fabric color the start pictures."""
        x, y, w, h = self.crop
        ctl, msk, ini, s = [], [], [], self.masks.shape[2] / self.film.W
        for i, r in enumerate(self.film.crop_frames(self.a, self.b, self.crop, self.gw, self.gh)):
            m = self.masks[i][round(y * s) : round((y + h) * s), round(x * s) : round((x + w) * s)]
            m = cv2.resize(m, (self.gw, self.gh), interpolation=cv2.INTER_NEAREST)
            base, cloth = r, m > 0
            if self.a + i in self.caps:
                # the model copies burned-in letters into the cloth, so it never sees them
                hole = cv2.resize(self.caps[self.a + i][1][y : y + h, x : x + w], (self.gw, self.gh), interpolation=cv2.INTER_AREA)
                m = np.maximum(m, (hole > 0).astype(np.uint8))
                base = cv2.inpaint(r, (hole > 0).astype(np.uint8), 5, cv2.INPAINT_TELEA) if self.fabric is not None else r
            c = r.copy()
            c[m > 0] = GRAY
            ctl.append(c)
            msk.append(m)
            if self.fabric is not None:
                ini.append((base, cloth))
        full = lambda L: np.stack(L + L[-1:] * (self.frames - len(L)))
        return dict(ctl=full(ctl), msk=full(msk), **(dict(ini=full(self.clothed(ini))) if ini else {}))

    def clothed(self, frames):
        """The masked area as plain cloth in the fabric color, with the film's own soft light and shadow on it."""
        blur, L = lambda v: cv2.GaussianBlur(v, (0, 0), 26 * max(self.gw, self.gh) / 832), []
        for r, m in frames:
            g, u = cv2.cvtColor(r, cv2.COLOR_RGB2GRAY).astype(np.float32), m.astype(np.float32)
            L.append(blur(g * u) / np.maximum(blur(u), 0.02))
        # one middle brightness for the whole clip, or the cloth would flicker
        mid = max(float(np.median(np.concatenate([v[m] for v, (_, m) in zip(L, frames)]))), 1)
        out = []
        for v, (r, m) in zip(L, frames):
            c = r.copy()
            c[m] = np.clip(self.fabric * np.clip((v[m] / mid) ** self.light, 0.6, 1.3)[:, None], 0, 255)
            out.append(c)
        return out

    # --- the three steps -----------------------------------------------------
    def encode(self, s):
        buf, pre, c = io.BytesIO(), f"{self.name}-{self.key}", self.cfg
        np.savez(buf, **self.pack())
        s.upload(pre + ".npz", buf.getvalue())
        g = {"4": node("CLIPLoader", clip_name=c["clip"], type="wan", device="default"), "5": node("VAELoader", vae_name=c["vae"]),
            "6": node("CLIPTextEncode", clip=["4", 0], text=self.text), "7": node("CLIPTextEncode", clip=["4", 0], text=self.neg), "8": node("FanEditFrames", name=pre + ".npz"),
            "9": node("WanVaceToVideo", positive=["6", 0], negative=["7", 0], vae=["5", 0], width=self.gw, height=self.gh, length=self.frames, batch_size=1, strength=1.0,
                control_video=["8", 0], control_masks=["8", 1]),
            "20": node("FanEditSave", latent=["9", 2], positive=["9", 0], negative=["9", 1], name=pre + ".pt")}
        if self.ref is not None:
            s.upload(pre + "-ref.png", cv2.imencode(".png", self.ref)[1].tobytes())
            g["15"] = node("LoadImage", image=f"fanedit/{pre}-ref.png")
            g["9"]["inputs"]["reference_image"] = ["15", 0]
        if self.fabric is not None:
            g["16"] = node("VAEEncode", pixels=["8", 2], vae=["5", 0])
            start = ["16", 0]
            if self.ref is not None:
                g["17"], g["18"] = node("VAEEncode", pixels=["15", 0], vae=["5", 0]), node("LatentConcat", samples1=["17", 0], samples2=["16", 0], dim="t")
                start = ["18", 0]
            g["20"]["inputs"]["latent"] = start
        s.run(g)
        return s.download(pre + ".pt")

    def sample(self, s, pack):
        pre, c = f"{self.name}-{self.key}", self.cfg
        s.upload(pre + ".pt", pack)
        s.run({"1": node("UnetLoaderGGUF", unet_name=c["unet"]), "2": node("LoraLoaderModelOnly", model=["1", 0], lora_name=c["lora"], strength_model=1.0),
            "3": node("ModelSamplingSD3", model=["2", 0], shift=5.0), "21": node("FanEditLoad", name=pre + ".pt"),
            "10": node("KSampler", model=["3", 0], positive=["21", 0], negative=["21", 1], latent_image=["21", 2], seed=c["seed"], steps=max(3, round(c["steps"] * self.start)), cfg=1.0,
                sampler_name="euler", scheduler="simple", denoise=self.start),
            "20": node("FanEditSave", latent=["10", 0], name=pre + "-done.pt")})
        return s.download(pre + "-done.pt")

    def decode(self, s, pack):
        pre = f"{self.name}-{self.key}"
        s.upload(pre + "-done.pt", pack)
        g = {"5": node("VAELoader", vae_name=self.cfg["vae"]), "21": node("FanEditLoad", name=pre + "-done.pt")}
        # the reference picture takes one extra latent frame at the start
        g["11"] = node("TrimVideoLatent", samples=["21", 2], trim_amount=int(self.ref is not None))
        if self.frames > 1:
            g["12"] = node("VAEDecodeTiled", samples=["11", 0], vae=["5", 0], tile_size=256, overlap=64, temporal_size=32, temporal_overlap=8)
        else:
            g["12"] = node("VAEDecode", samples=["11", 0], vae=["5", 0])
        g["13"] = node("SaveImage", images=["12", 0], filename_prefix=f"fanedit/{pre}")
        images = s.run(g, front=True)["13"]["images"]
        if len(images) != self.frames:
            raise RuntimeError(f"{self.name}: got {len(images)} pictures, expected {self.frames}")
        tmp = self.out / "out.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        for i, im in enumerate(images[: self.count]):
            (tmp / f"{i:05d}.png").write_bytes(s.download(im["filename"], im["subfolder"]))
        self.archive()
        shutil.rmtree(self.out / "out", ignore_errors=True)
        tmp.rename(self.out / "out")
        (self.out / "meta.json").write_text(json.dumps(dict(key=self.key, a=self.a, b=self.b, crop=self.crop)))


def cmd_gen(film, args):
    E = [e for e in load_edits(film)[1] if e.get("op") == "replace" and (not args.names or e["name"] in args.names) and "picture" not in e]
    if not args.looks:
        for e in [e for e in E if e.get("version")]:
            print(f"{e['name']} stays at version {e['version']}")
            E.remove(e)
        if not E:
            return
    if not E:
        raise EditError("no replace edits to generate")
    jobs = []
    for e in E:
        if args.looks:
            mid = (e["a"] + e["b"]) // 2
            for k in args.looks:
                jobs.append(Job(film, e, k, (mid, mid + 1), f"{k}__{e['name']}", film.dir / "gen" / "_looks" / f"{k}__{e['name']}"))
        else:
            jobs.append(Job(film, e, e.get("look"), (e["a"], e["b"]), e["name"], film.dir / "gen" / e["name"]))
    logs = film.work / "farm"
    logs.mkdir(exist_ok=True)
    new = [j for j in jobs if not j.done()]
    print(f"{len(jobs)} jobs, {len(jobs) - len(new)} already done")
    if new:
        try:
            farm(new, args.workers, logs)
        except FarmError as e:
            raise EditError(e) from None
    if args.looks:
        from fanedit import grid, label

        def cell(im, text):
            k = 480 / max(im.shape[:2])
            im = label(cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), text, round(im.shape[1] * k))
            c = np.zeros((480, 480, 3), np.uint8)
            c[: im.shape[0], : im.shape[1]] = im[:480, :480]
            return c

        # the film on top, then one row per look, with one column per scene
        cells = []
        for j in jobs[: len(E)]:
            (f,) = film.proxy(j.a, j.b)
            x, y, w, h = [round(v * PROXY_W / film.W) for v in j.crop]
            cells.append(cell(f[y : y + h, x : x + w], f"film / {j.name.split('__')[1]}"))
        for k in args.looks:
            for e in E:
                cells.append(cell(cv2.imread(str(film.dir / "gen" / "_looks" / f"{k}__{e['name']}" / "out" / "00000.png")), f"{k} / {e['name']}"))
        (film.dir / "samples").mkdir(exist_ok=True)
        grid(cells, len(E), film.dir / "samples" / "looks.jpg")
