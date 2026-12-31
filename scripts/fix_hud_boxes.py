# -*- coding: utf-8 -*-
"""Sky light: no more rectangles in the corners. Only the round health gauge and
the minimap are left unchanged. Run in the port's folder after add_sky_light.py."""
import shutil, sys

PATH = "engine/libs/video/vulkan/rsx_vk_passes_glsl.h"
EDITS = [
    ('"    if (h.a < 0.5 || (uv.x < 0.52 && uv.y < 0.22) || (uv.x > 0.80 && uv.y > 0.72)) return;\\n"',
     '"    if (h.a < 0.5) return;\\n"'),
    ('"    float s = p.sky.x * (1.0 - keep);\\n"',
     '"    vec2 asp = vec2(p.sz.x / p.sz.y, 1.0);\\n"\n'
     '"    float hud = max(1.0 - smoothstep(0.064, 0.072, length((uv - vec2(0.103, 0.138)) * asp)),\\n"\n'
     '"                    1.0 - smoothstep(0.086, 0.094, length((uv - vec2(0.875, 0.835)) * asp)));\\n"\n'
     '"    float s = p.sky.x * (1.0 - keep) * (1.0 - hud);\\n"'),
]

with open(PATH, "rb") as f:
    raw = f.read().decode("utf-8", "surrogateescape")
crlf = "\r\n" in raw
s = raw.replace("\r\n", "\n")
if "float hud = max(" in s:
    print("Already applied.")
    sys.exit(0)
if any(s.count(old) != 1 for old, new in EDITS):
    print("NOTHING CHANGED. Sky light shader not found (run add_sky_light.py first).")
    sys.exit(1)
for old, new in EDITS:
    s = s.replace(old, new)
shutil.copy2(PATH, PATH + ".before_hudfix")
with open(PATH, "wb") as f:
    f.write((s.replace("\n", "\r\n") if crlf else s).encode("utf-8", "surrogateescape"))
print("Done. Now build the engine again.")
