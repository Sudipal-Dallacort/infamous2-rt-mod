# -*- coding: utf-8 -*-
"""Stronger bounce light, none on the far haze. Run in the port's folder after
add_bounce_light.py. All places are looked for first; else nothing is written."""
import shutil, sys

PATH = "engine/libs/video/vulkan/rsx_vk_passes_glsl.h"
EDITS = [
    # longer rays
    ('float R = min(6.0, 0.3 * float(zs.y)', 'float R = min(10.0, 0.3 * float(zs.y)'),
    # fade out where the radius is only a few pixels (far away)
    ('o = vec4(sqrt(clamp(sum / float(RAYS), 0.0, 1.0)), 1.0);',
     'o = vec4(sqrt(clamp(sum / float(RAYS), 0.0, 1.0) * smoothstep(2.0, 8.0, abs(sc.x))), 1.0);'),
    # three times the gain, less on pixels that are bright already
    ('p.gi.x * 2.0 * (lin * 2.0 + 0.04);', 'p.gi.x * 6.0 * (lin * 2.0 + 0.04) * max(1.0 - lin, 0.0);'),
]

with open(PATH, "rb") as f:
    s = f.read().decode("utf-8", "surrogateescape")
if "p.gi.x * 6.0" in s:
    print("Already applied.")
    sys.exit(0)
bad = [old for old, new in EDITS if s.count(old) != 1]
if bad:
    print("NOTHING CHANGED. Not found:")
    for x in bad:
        print("  " + x)
    sys.exit(1)
for old, new in EDITS:
    s = s.replace(old, new)
shutil.copy2(PATH, PATH + ".before_tune")
with open(PATH, "wb") as f:
    f.write(s.encode("utf-8", "surrogateescape"))
print("Done. Now build the engine again.")
