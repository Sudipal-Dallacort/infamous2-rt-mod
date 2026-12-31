# -*- coding: utf-8 -*-
"""Undoes fix_bounce_overexposure.py and limits only the WHITE part of the light
source bounce: the coloured part stays as it was. Run in the port's folder."""
import os, re, shutil, sys

PATH = "engine/libs/video/vulkan/rsx_vk_passes_glsl.h"
BACKUP = PATH + ".before_cap"

def read(p):
    with open(p, "rb") as f:
        return f.read().decode("utf-8", "surrogateescape")

cur = read(PATH)
if "float white = min(fill.r" in cur:
    print("Already applied.")
    sys.exit(0)
# the shader as it was before the previous fix
if "vec3 fill" in cur:
    if not os.path.isfile(BACKUP):
        print("NOTHING CHANGED. No backup " + BACKUP)
        sys.exit(1)
    cur = read(BACKUP)
crlf = "\r\n" in cur
s = cur.replace("\r\n", "\n")

def cstr(code):
    return "".join('"%s\\n" \\\n' % x for x in code.strip("\n").split("\n"))

problems = []
def sub(pat, rep, name):
    global s
    s, n = re.subn(pat, rep, s)
    if n != 1:
        problems.append("%s: found %d times" % (name, n))

sub(r'(?m)^("\s+)acc (\+= L\.col_inner\.xyz \* p\.misc\.x \* )', lambda m: m[1] + "fill " + m[2], "bounce line")
sub(r'(?m)^"    mat4 inv = inverse\(mat4\(p\.m\[0\], p\.m\[1\], p\.m\[2\], p\.m\[3\]\)\);\\n" \\\n',
    lambda m: m[0] + cstr("    vec3 fill = vec3(0.0);"), "declaration")
# white = what all three channels share; only it has a low ceiling
sub(r'(?m)^(?="    const float K = 0\.35355339 \* 255\.0;\\n" \\\n)', lambda m: cstr("""
#ifdef RT_SHADOW
    float white = min(fill.r, min(fill.g, fill.b));
    float cap = max(0.04 * p.l[1019].pos_type.y, 1e-4);
    acc += (fill - white) + vec3(white / (1.0 + white / cap));
#endif
"""), "ceiling")

if problems:
    print("NOTHING CHANGED. Not found:")
    for x in problems:
        print("  " + x)
    sys.exit(1)
shutil.copy2(PATH, PATH + ".before_white")
with open(PATH, "wb") as f:
    f.write((s.replace("\n", "\r\n") if crlf else s).encode("utf-8", "surrogateescape"))
print("Done. Now build the engine again.")
