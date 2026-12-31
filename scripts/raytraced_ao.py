# -*- coding: utf-8 -*-
"""Adds ray traced AO (PS3RECOMP_SSAO=3) to the sources in the current folder.
All required places are looked for first; if one is missing, nothing is written."""
import os, re, shutil, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
SHADER = r"""/* ---- PS3RECOMP_SSAO=3: screen-space ray traced ambient occlusion.
 * 12 cosine-weighted rays per pixel over the hemisphere of the surface normal,
 * each marched 8 steps against the full-res linear depth; a hit nearer to the
 * origin darkens more. Ray space is the game's own sampling sphere: x, y in
 * units of its screen radius (D0.yz / depth), z in units of its depth radius
 * (D0.w), so M * normal divided by D0.yzw is the normal there. The 4x4 noise is
 * static (no flicker) and removed by the LFX 9-tap depth-aware blur.
 * Limit: only what is on screen and in the depth buffer can occlude. */
static const char kVkLfxRtFS[] = VK_SSAO_GLSL_COMMON
"layout(location = 0) out float o;\n"
"const float bayer4[16] = float[16](0.0, 8.0, 2.0, 10.0, 12.0, 4.0, 14.0, 6.0, 3.0, 11.0, 1.0, 9.0, 15.0, 7.0, 13.0, 5.0);\n"
"const int RAYS = 12, STEPS = 8;\n"
"const float RADIUS = 2.0;\n"   /* in game AO radii */
"void main() {\n"
"    ivec2 p = ivec2(gl_FragCoord.xy);\n"
"    ivec2 fm = ivec2(floor(vec2(c.dims.xy) * rs + 0.5)) - 1;\n"
"    float d = texelFetch(t0, p, 0).r;\n"
"    if (!(d > 0.0)) { o = 1.0; return; }\n"
"    float rcp = 1.0 / clamp(d, c.E0.z, c.E0.w);\n"
"    vec3 n = roundEven(texelFetch(t1, p, 0).rgb * 255.0) * (1.0 / 127.5) - 1.0;\n"
"    vec3 n2 = n.x * c.M[0].xyz + n.y * c.M[1].xyz + n.z * c.M[2].xyz;\n"
"    vec3 N = n2 / c.D0.yzw;\n"
"    float nl = length(N);\n"
"    if (!(nl > 1e-6 && nl < 1e30)) { o = 1.0; return; }\n"
"    N /= nl;\n"
"    vec2 sc = 2.0 * rs * c.D0.yz * rcp;\n"   /* pixels per radius */
"    float hz = c.D0.w * d * rcp;\n"          /* depth per radius */
"    float R = min(RADIUS, 0.15 * float(fm.y + 1) / max(abs(sc.x), 1e-3));\n"
"    float sg = N.z >= 0.0 ? 1.0 : -1.0;\n"   /* basis: Duff et al. 2017 */
"    float a = -1.0 / (sg + N.z), b = N.x * N.y * a;\n"
"    vec3 T = vec3(1.0 + sg * N.x * N.x * a, sg * b, -sg * N.x);\n"
"    vec3 B = vec3(b, sg + N.y * N.y * a, -N.y);\n"
"    float rot = (bayer4[(p.y & 3) * 4 + (p.x & 3)] + 0.5) / 16.0;\n"
"    float jit = (bayer4[((p.y + 2) & 3) * 4 + ((p.x + 1) & 3)] + 0.5) / 16.0;\n"
"    float occ = 0.0;\n"
"    for (int i = 0; i < RAYS; i++) {\n"
"        float u = (float(i) + 0.5) / float(RAYS);\n"
"        float phi = float(i) * 2.3999632 + rot * 6.2831853;\n"
"        vec3 dir = sqrt(u) * (cos(phi) * T + sin(phi) * B) + sqrt(1.0 - u) * N;\n"
"        for (int k = 0; k < STEPS; k++) {\n"
"            float s = (float(k) + jit) / float(STEPS);\n"
"            float t = s * s * R;\n"         /* denser near the surface */
"            vec3 q = N * 0.03 + dir * t;\n"
"            ivec2 h = p + ivec2(floor(q.xy * sc + 0.5));\n"
"            if (any(lessThan(h, ivec2(0))) || any(greaterThan(h, fm))) break;\n"
"            if (h == p) continue;\n"
"            float behind = d + q.z * hz - texelFetch(t0, h, 0).r;\n"
"            if (behind > 0.04 * abs(hz) && behind < abs(hz)) {\n"
"                occ += 1.0 - s * s * s * s;\n"
"                break;\n"
"            }\n"
"        }\n"
"    }\n"
"    o = clamp(1.0 - occ / float(RAYS), 0.0, 1.0);\n"
"}\n";

"""

# file, required, pattern, replacement(match), name
EDITS = [
    (GLSL, True, r"#define VK_LFX_BLUR\b", lambda m: SHADER + m[0], "shader"),
    (BACK, True, r"VK_PASS_COUNT(\s*\}\s*;)", lambda m: "VK_PASS_LFX_RT, VK_PASS_COUNT" + m[1], "pass list"),
    (BACK, True, r"const VkPipeline l_ao\s*=\s*lfx_q\s*>=\s*2\s*\?",
     lambda m: 'const VkPipeline l_ao = lfx_q >= 3 ? vk_pass_pipeline(VK_PASS_LFX_RT, kVkLfxRtFS, "ray traced AO", rp_ao, 1) : lfx_q >= 2 ?',
     "pass choice"),
    (BACK, False, r"if \(lfx_q >= 1 && (?=const_bytes <= 320u && rsx_post_knob)",
     lambda m: "if (lfx_q >= 1 && lfx_q < 3 && ", "half-size path"),
    (LFX, True, r"(case PS3_LFX_SSAO:\s*return\s+)x < 0 \? 0 : x > 2 \? 2 : x;",
     lambda m: m[1] + "x < 0 ? 0 : x > 3 ? 3 : x;", "setting range"),
    (V + "vk_overlay_menu.inc", False, r'"Full, high"(?=\s*\}\)\s*,\s*ps3_lightfx_get\(PS3_LFX_SSAO\))',
     lambda m: '"Full, high", "Ray traced"', "menu item"),
    (V + "vk_overlay.cpp", False, r'(\{\s*"PS3RECOMP_SSAO",\s*"0",\s*)"2"(?=,\s*"0"\s*\})',
     lambda m: m[1] + '"3"', "menu range"),
]

def main():
    text, missing, skipped = {}, [], []
    for path, required, pat, rep, name in EDITS:
        if path not in text:
            if not os.path.isfile(path):
                (missing if required else skipped).append(name + ": no file " + path)
                continue
            with open(path, "rb") as f:
                text[path] = f.read().decode("utf-8", "surrogateescape")
        s = text[path]
        if "kVkLfxRtFS" in s and path == GLSL:
            print("Already applied."); return 0
        s2, n = re.subn(pat, rep, s)
        if n != 1:
            (missing if required else skipped).append("%s: found %d times in %s" % (name, n, path))
            continue
        if "\r\n" in s:
            s2 = s2.replace("\r\n", "\n").replace("\n", "\r\n")
        text[path] = s2
    for x in skipped:
        print("skipped (optional) " + x)
    if missing:
        print("NOTHING CHANGED. Not found:")
        for x in missing:
            print("  " + x)
        return 1
    for path, s in text.items():
        data = s.encode("utf-8", "surrogateescape")
        with open(path, "rb") as f:
            if f.read() == data:
                continue
        shutil.copy2(path, path + ".bak")
        with open(path, "wb") as f:
            f.write(data)
        print("changed " + path)
    print("Done. Rebuild the port.")
    return 0

sys.exit(main())
