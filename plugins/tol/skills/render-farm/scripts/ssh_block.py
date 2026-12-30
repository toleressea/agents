"""Prints the setup block for a helper PC. usage: ssh_block.py <public key file> <address of this PC>"""
import sys
from pathlib import Path

if len(sys.argv) != 3:
    sys.exit(__doc__)
block = (Path(__file__).resolve().parent.parent / "comfy" / "worker-ssh.ps1").read_text(encoding="utf-8")
print(block.replace("__KEY__", Path(sys.argv[1]).expanduser().read_text().strip()).replace("__FROM__", sys.argv[2]))
