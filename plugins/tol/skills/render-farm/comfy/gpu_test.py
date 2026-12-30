"""Finds the fastest graphics card, compares it with the CPU, and writes the start settings. usage: gpu_test.py <worker.json>"""
import json
import os
import subprocess
import sys
import time


def one():
    """Tests the only visible card. Runs in its own process, because an unsupported built-in GPU can crash it."""
    import torch
    import torch.nn.functional as F

    if not torch.cuda.is_available():
        return
    d, sync = "cuda:0", torch.cuda.synchronize
    p = torch.cuda.get_device_properties(0)
    worst = lambda a, b: float((a - b.cpu()).abs().max())
    a, q = torch.randn(512, 512), torch.randn(1, 8, 600, 64)
    x, w = torch.randn(1, 8, 4, 64, 64), torch.randn(8, 8, 3, 3, 3)
    wrong = dict(matmul=worst(a @ a, a.to(d) @ a.to(d)), attention=worst(F.scaled_dot_product_attention(q, q, q), F.scaled_dot_product_attention(*[q.to(d)] * 3)), conv3d=worst(F.conv3d(x, w), F.conv3d(x.to(d), w.to(d))))

    def seconds(f, n):
        f()
        sync()
        t = time.time()
        for _ in range(n):
            f()
        sync()
        return (time.time() - t) / n

    b = torch.randn(4096, 4096, device=d, dtype=torch.float16)
    speed = 2 * 4096**3 / seconds(lambda: b @ b, 20) / 1e12

    def split(q, k=1024):
        o, r = torch.empty_like(q), q.transpose(-1, -2)
        for i in range(0, q.shape[2], k):
            o[:, :, i : i + k] = ((q[:, :, i : i + k] @ r) * (q.shape[-1] ** -0.5)).softmax(-1) @ q
        return o

    q, t = torch.randn(1, 40, 7800, 128, device=d, dtype=torch.float16), {}
    for name, f in (("pytorch", lambda: F.scaled_dot_product_attention(q, q, q)), ("split", lambda: split(q))):
        try:
            t[name] = seconds(f, 3)
        except torch.OutOfMemoryError:
            t[name] = 99.0
    print(json.dumps(dict(name=p.name, gb=round(p.total_memory / 2**30, 1), kind="amd" if torch.version.hip else "nvidia", tflops=round(speed, 1), wrong=wrong, attention=t)))


def main(out):
    best = None
    for i in range(4):
        env = {**os.environ, "HIP_VISIBLE_DEVICES": str(i), "CUDA_VISIBLE_DEVICES": str(i)}
        if subprocess.run([sys.executable, "-c", "import torch,sys;sys.exit(not torch.version.hip)"]).returncode:
            env.pop("HIP_VISIBLE_DEVICES")
        else:
            env.pop("CUDA_VISIBLE_DEVICES")
        p = subprocess.run([sys.executable, __file__, "--one"], env=env, capture_output=True, text=True, timeout=600)
        if not p.stdout.strip():
            if p.returncode:
                print(f"card {i} does not work: {p.stderr.strip()[-200:] or p.returncode}")
            continue
        c = {**json.loads(p.stdout.strip().splitlines()[-1]), "gpu": str(i)}
        good = max(c["wrong"].values()) < 0.1
        print(f"card {i}: {c['name']}, {c['gb']} GB, {c['tflops']} TFLOPS, attention {c['attention']}, {'results correct' if good else 'WRONG RESULTS ' + str(c['wrong'])}")
        if good and (not best or c["tflops"] > best["tflops"]):
            best = c
    if not best:
        sys.exit("no graphics card passed")
    use = min(best["attention"], key=best["attention"].get)
    flag = "--use-pytorch-cross-attention" if use == "pytorch" else "--use-split-cross-attention"
    with open(out, "w") as f:
        json.dump(dict(gpu=best["gpu"], kind=best["kind"], name=best["name"], attention=flag), f)
    print(f"uses card {best['gpu']} with {use} attention")


if __name__ == "__main__":
    one() if sys.argv[1] == "--one" else main(sys.argv[1])
