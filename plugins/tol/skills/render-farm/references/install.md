# Installing a helper

`worker.py setup` does all of this in one folder, for example `D:\render`. It changes nothing outside it: no registry
entry, no PATH, no services. Every step can run again.

1. Refuses a folder that holds something else, then copies four files: `worker.ps1`, `gpu_test.py`, `farm_nodes.py`,
   `requirements.txt`.
2. Gets `uv`, Python 3.12 and PyTorch 2.11.0 from the index for the card. All versions are fixed.

   | Card | Index |
   |---|---|
   | AMD RX 7000 | `https://repo.amd.com/rocm/whl/gfx110X-all/` |
   | AMD RX 6000 | `https://repo.amd.com/rocm/whl/gfx103X-all/` |
   | NVIDIA RTX | `https://download.pytorch.org/whl/cu128` |
   | NVIDIA GTX 900, 1000, 1600 | `https://download.pytorch.org/whl/cu126` |

   For another card, find the right index and set `torch = "<address>"` in the PC's config entry.
3. Gets ComfyUI 0.50.0 and ComfyUI-GGUF at fixed commits. It repairs one line in ComfyUI: the split attention falls back
   to one full slice when the length does not divide evenly, and then a 12 GB card runs out of memory.
4. Downloads the models from their public sources, continues where a download stopped, and compares each SHA-256.
5. Tests every graphics card in its own process and compares the results with the CPU. Takes the fastest card that
   works, because a built-in GPU is often number 0. Measures which attention is faster and writes `worker.json`.

**Tested:** a full setup on one AMD RX 6000 card. The two largest models were copied there and only checked, not
downloaded. The NVIDIA part comes from an earlier script that worked on two RTX cards, but `worker.py` has not run there.

**Why the versions are fixed:** uv 0.14.0 refuses AMD's packages ("Invalid entry point name"), 0.9.16 accepts them. To
change a version, change it in `worker.ps1` or `requirements.txt`, and test on one PC first.

## Measured

December 2026, Wan 2.1 VACE 14B, Q5_K_M, 832x480, sampling only. A clip needs 6 steps.

| Card | 17 frames, seconds per step | Longer clips |
|---|---|---|
| RTX 5070 Ti 16 GB | 4.7 | 81 frames fit |
| RTX 5070 12 GB | not measured | a whole clip of 81 frames took under 5 minutes |
| RTX 4070 Ti 12 GB, 31 GB RAM | not measured | 42 frames took under 2 minutes, after the server gave memory back earlier |
| RX 7900 GRE 16 GB | 12.9 | 81 frames fit |
| RX 6700 XT 12 GB | 25 to 30 | 37 frames: 67 to 85. 49 frames: 350, because the card's memory is full |
| GTX 1070 Ti 8 GB | not measured | stills only: 52, against 7 on the RX 7900 GRE |
| Intel Arc 140V laptop, 32 GB shared RAM | ran out of memory | |

RAM counts too. With 31 GB, the server once left 0.3 GB free, and the PC fell off the network for 25 minutes. Below 40 GB
of RAM, `worker.ps1` starts it with settings that use less.

🤖 Generated with stochastic optimism by clankers 🤖
