#!/usr/bin/env python3
"""Rebuild ibkr-portfolio-insight.zip from its Base64 payload."""
from pathlib import Path
import base64

here = Path(__file__).resolve().parent
src = here / "ibkr-portfolio-insight.zip.b64"
dst = here / "ibkr-portfolio-insight.zip"
dst.write_bytes(base64.b64decode(src.read_text(encoding="ascii")))
print(f"written: {dst} ({dst.stat().st_size} bytes)")
