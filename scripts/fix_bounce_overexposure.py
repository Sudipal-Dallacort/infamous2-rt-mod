# -*- coding: utf-8 -*-
"""Light source bounce: the sum over all lights now has a soft ceiling, so many
lamps together cannot wash the picture out. Run in the port's folder after
add_light_bounce_gi.py. All places are looked for first; else nothing is written."""
import re, shutil, sys

PATH = "engine/libs/video/vulkan/rsx_vk_passes_glsl.h"
with open(PATH, "rb") as f:
    raw = f.read().decode("utf-8", "surrogateescape")
crlf = "\r\n" in raw
s = raw.replace("\r\n", "\n")
if "vec3 fill" in s:
    print("Already applied.")
    sys.exit(0)

def cstr(code):
    return "".join('"%s\\n" \\\n' % x for x in code.strip("\n").split("\n"))

problems = []
def sub(pat, rep, name, count=1):
    global s
    s, n = re.subn(pat, rep, s)
    if n != count:
        problems.append("%s: found %d times" % (name, n))

# the bounce of every light goes into its own sum
sub(r'(?m)^("\s+)acc (\+= L\.col_inner\.xyz \* p\.misc\.x \* )', lambda m: m[1] + "fill " + m[2], "bounce line")
sub(r'(?m)^"    mat4 inv = inverse\(mat4\(p\.m\[0\], p\.m\[1\], p\.m\[2\], p\.m\[3\]\)\);\\n" \\\n',
    lambda m: m[0] + cstr("    vec3 fill = vec3(0.0);"), "declaration")
# the ceiling: fill never exceeds 0.06 x strength in any channel
sub(r'(?m)^(?="    const float K = 0\.35355339 \* 255\.0;\\n" \\\n)', lambda m: cstr("""
#ifdef RT_SHADOW
    float cap = max(0.06 * p.l[1019].pos_type.y, 1e-4);
    acc += fill / (1.0 + max(fill.r, max(fill.g, fill.b)) / cap);
#endif
"""), "ceiling")
# the soft fill of fix_light_spill.py: the light's own falloff and spot cone, not a linear one
s = s.replace("p.misc.x * fr * (0.6 + 0.4 * dot(N, l))", "p.misc.x * att * (0.6 + 0.4 * dot(N, l))")

if problems:
    print("NOTHING CHANGED. Not found:")
    for x in problems:
        print("  " + x)
    sys.exit(1)
shutil.copy2(PATH, PATH + ".before_cap")
with open(PATH, "wb") as f:
    f.write((s.replace("\n", "\r\n") if crlf else s).encode("utf-8", "surrogateescape"))
print("Done. Now build the engine again.")
