# -*- coding: utf-8 -*-
"""Makes light visibly spill: (1) bright coloured surfaces on screen (neon, lamps)
tint what is around them, inside the Bounce light pass; (2) Light source bounce
becomes a soft fill around the game's lights, far cheaper than the 12-point one.
Run in the port's folder after add_bounce_light.py."""
import re, shutil, sys

PATH = "engine/libs/video/vulkan/rsx_vk_passes_glsl.h"

# 16 taps on a wide disk; only bright saturated pixels at a similar depth give light.
# The corners with the HUD gauge and the minimap are left out.
SPILL = r'''"    vec3 spill = vec3(0.0);\n"
"    for (int i = 0; i < 16; i++) {\n"
"        float a = float(i) * 2.3999632 + rot * 6.2831853;\n"
"        float rr = sqrt((float(i) + jit) / 16.0) * 0.22 * float(zs.y);\n"
"        ivec2 h = pp + ivec2(floor(vec2(cos(a), sin(a)) * rr + 0.5));\n"
"        if (any(lessThan(h, ivec2(0))) || any(greaterThan(h, m))) continue;\n"
"        vec2 uv = (vec2(h) + 0.5) / vec2(zs);\n"
"        if ((uv.x < 0.52 && uv.y < 0.22) || (uv.x > 0.80 && uv.y > 0.72)) continue;\n"
"        vec3 c = texelFetch(src, ivec2(uv * vec2(cs0)), 0).rgb;\n"
"        float hi = max(c.r, max(c.g, c.b)), lo = min(c.r, min(c.g, c.b));\n"
"        float e = smoothstep(0.5, 0.85, hi) * smoothstep(0.3, 0.6, (hi - lo) / max(hi, 1e-3));\n"
"        float near = 1.0 - smoothstep(0.1, 0.4, abs(texelFetch(zt, h, 0).r - d) / max(abs(d), 1e-6));\n"
"        spill += c * c * (e * near * (1.0 - 0.5 * rr / (0.22 * float(zs.y))));\n"
"    }\n"
'''
FILL = '''"        if (bg > 0.0 && L.oacbn.x > 0.0) {\\n" \\
"            float fr = clamp(1.0 - d / L.oacbn.x, 0.0, 1.0);\\n" \\
"            acc += L.col_inner.xyz * p.misc.x * fr * (0.6 + 0.4 * dot(N, l)) * bg * 0.3;\\n" \\
"        }\\n" \\
'''

with open(PATH, "rb") as f:
    raw = f.read().decode("utf-8", "surrogateescape")
crlf = "\r\n" in raw
s = raw.replace("\r\n", "\n")
if "vec3 spill" in s:
    print("Already applied.")
    sys.exit(0)

# (1) required
pat = r'(?m)^"    o = vec4\(sqrt\(clamp\(sum / float\(RAYS\), 0\.0, 1\.0\)([^\n]*?)\), 1\.0\);\\n"$'
s, n = re.subn(pat, lambda m: SPILL + '"    o = vec4(sqrt(clamp(sum / float(RAYS), 0.0, 1.0)' + m[1] +
               ' + spill * 0.25, 1.0);\\n"'.replace("+ spill * 0.25, 1.0", "+ clamp(spill * 0.25, 0.0, 1.0)), 1.0"), s)
if n != 1:
    print("NOTHING CHANGED. Bounce light shader not found (run add_bounce_light.py first).")
    sys.exit(1)
s = s.replace("p.gi.x * 2.0 * (lin * 2.0 + 0.04);", "p.gi.x * 6.0 * (lin * 2.0 + 0.04) * max(1.0 - lin, 0.0);")

# (2) only if add_light_bounce_gi.py was applied
s, a = re.subn(r'(?m)^"        if \(ns > 0 && L\.oacbn\.x > L\.col_inner\.w\) \{\\n" \\\n(?:".*\\n" \\\n)*?(?="#endif\\n")',
               lambda m: FILL, s)
s, b = re.subn(r'(?m)^"    if \(bg > 0\.0\) \{\\n" \\\n(?="        float rot )', lambda m: '"    if (false) {\\n" \\\n', s)
print("light source fill: " + ("changed" if a == 1 and b == 1 else "not present, skipped"))

shutil.copy2(PATH, PATH + ".before_spill")
with open(PATH, "wb") as f:
    f.write((s.replace("\n", "\r\n") if crlf else s).encode("utf-8", "surrogateescape"))
print("Done. Now build the engine again.")
