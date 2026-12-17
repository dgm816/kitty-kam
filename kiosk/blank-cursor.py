#!/usr/bin/env python3
"""Write an invisible Xcursor theme, so the kiosk never shows a mouse pointer.

labwc has no "hide the pointer" setting, so every cursor name points at a 1x1
transparent image. Usage: blank-cursor.py <theme dir>, e.g.
~/.local/share/icons/kiosk-blank. Select it with XCURSOR_THEME=kiosk-blank.
"""

import os
import struct
import sys

IMAGE = 0xFFFD0002  # Xcursor image chunk type
NAMES_FROM = "/usr/share/icons/Adwaita/cursors"
FALLBACK_NAMES = ["left_ptr", "pointer", "hand2", "text", "xterm", "wait", "watch", "grabbing"]


def blank_cursor() -> bytes:
    header = struct.pack("<4sIII", b"Xcur", 16, 0x10000, 1)
    toc = struct.pack("<III", IMAGE, 1, 16 + 12)  # one image, nominal size 1, right after the TOC
    image = struct.pack("<9I", 36, IMAGE, 1, 1, 1, 1, 0, 0, 0) + b"\0\0\0\0"  # 1x1, fully transparent
    return header + toc + image


def main(theme: str) -> None:
    cursors = os.path.join(theme, "cursors")
    os.makedirs(cursors, exist_ok=True)
    with open(os.path.join(cursors, "default"), "wb") as f:
        f.write(blank_cursor())
    names = os.listdir(NAMES_FROM) if os.path.isdir(NAMES_FROM) else FALLBACK_NAMES
    for name in names:
        path = os.path.join(cursors, name)
        if name != "default" and not os.path.lexists(path):
            os.symlink("default", path)
    with open(os.path.join(theme, "index.theme"), "w") as f:
        f.write(f"[Icon Theme]\nName={os.path.basename(theme.rstrip('/'))}\n")


if __name__ == "__main__":
    main(sys.argv[1])
