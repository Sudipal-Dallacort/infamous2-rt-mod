# -*- coding: utf-8 -*-
"""Light source bounce, third take. Restores the fill as it was before the two
limit attempts, then: (1) spotlights (headlights) keep to their cone, (2) many
lamps together give at most 1.6x the strongest one, hue kept, (3) a new slider
"Bounce limit". Run in the port's folder. All places are looked for first."""
import os, re, shutil, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
MENU = V + "vk_overlay_menu.inc"
OVER = V + "vk_overlay.cpp"
BACKUP = GLSL + ".before_cap"

def cstr(code):
    return "".join('"%s\\n" \\\n' % x for x in code.strip("\n").split("\n"))

FILL = cstr("""
            float cone = 1.0;
            if (L.pos_type.w > 1.5) {
                float c = clamp((dot(-l, L.dir.xyz) - L.oacbn.z) * -L.oacbn.y, 0.0, 1.0);
                cone = 0.1 + 0.9 * c * c;
            }
            vec3 one = L.col_inner.xyz * p.misc.x * fr * (0.6 + 0.4 * dot(N, l)) * bg * 0.3 * cone;
            fill += one; top = max(top, max(one.r, max(one.g, one.b)));
""")
# pos_type.z of the settings slot: the slider's ceiling, 0 = none. The whole colour is scaled, so hue stays.
LIMIT = cstr("""
#ifdef RT_SHADOW
    float fm = max(fill.r, max(fill.g, fill.b));
    if (fm > 0.0) {
        float allow = top * 1.6, lim = p.l[1019].pos_type.z;
        if (lim > 0.0) allow = min(allow, lim);
        acc += fill * min(1.0, allow / fm);
    }
#endif
""")
MENU_ROW = '''    { const int v = ps3_lightfx_get(PS3_LFX_BOUNCE_LIMIT);
      lrow(mrow_slider(R, "blimit", "Bounce limit", (float)v, 0.0f, 100.0f, 5.0f, v ? sfmt("%d%%", v) : std::string("Auto"), [](float x) { lfx_choose(PS3_LFX_BOUNCE_LIMIT, (int)x); })
           .d("Higher values cap the light source bounce harder.").c(1).cm(CMP_F3), PS3_LFX_BOUNCE_LIMIT, gpu_light); }
'''

def after(x): return lambda m: m[0] + x
def before(x): return lambda m: x + m[0]
EDITS = [
    (GLSL, r'(?m)^"            acc \+= L\.col_inner\.xyz \* p\.misc\.x \* fr [^\n]*\\n" \\\n', lambda m: FILL, "fill"),
    (GLSL, r'(?m)^"    mat4 inv = inverse\(mat4\(p\.m\[0\], p\.m\[1\], p\.m\[2\], p\.m\[3\]\)\);\\n" \\\n',
        after(cstr("    vec3 fill = vec3(0.0); float top = 0.0;")), "declaration"),
    (GLSL, r'(?m)^(?="    const float K = 0\.35355339 \* 255\.0;\\n" \\\n)', lambda m: LIMIT, "limit"),
    (BACK, r"f\[1\] = \(float\)ps3_lightfx_get\(PS3_LFX_LIGHT_BOUNCE\) / 100\.0f;",
        after("\n        { const int lv = ps3_lightfx_get(PS3_LFX_BOUNCE_LIMIT);\n          f[2] = lv ? 2.0f * powf(0.015f, (float)lv / 100.0f) : 0.0f; }"), "setting upload"),
    (BACK, r"static int vk_lfx_apply_lbounce\(const char\* v\)[^\n]*\n",
        after("static int vk_lfx_apply_blimit(const char* v)   { ps3_lightfx_set(PS3_LFX_BOUNCE_LIMIT, v); return 1; }\n"), "applier"),
    (BACK, r'ps3_setting_register\("PS3RECOMP_LIGHT_BOUNCE", vk_lfx_apply_lbounce\);',
        after('\n    ps3_setting_register("PS3RECOMP_BOUNCE_LIMIT", vk_lfx_apply_blimit);'), "register"),
    (LFX, r"PS3_LFX_COUNT(\s*\n\};)", lambda m: "PS3_LFX_BOUNCE_LIMIT,       /* percent, 0..100 */\n    PS3_LFX_COUNT" + m[1], "setting id"),
    (LFX, r'("PS3RECOMP_[A-Z_]+") \};', lambda m: m[1] + ', "PS3RECOMP_BOUNCE_LIMIT" };', "setting name"),
    (LFX, r"(case PS3_LFX_LIGHT_DITHER:\s*return x != 0;)", lambda m: "case PS3_LFX_BOUNCE_LIMIT:  return x < 0 ? 0 : x > 100 ? 100 : x;\n    " + m[1], "setting range"),
    (MENU, r'(?m)^ +lrow\(mrow_toggle\(R, "rtsh",', before(MENU_ROW), "menu slider"),
    (MENU, r'"PS3RECOMP_LIGHT_BOUNCE",', after(' "PS3RECOMP_BOUNCE_LIMIT",'), "menu census"),
    (OVER, r"5:lbounce,", after("5:blimit,"), "menu order"),
]

def read(p):
    with open(p, "rb") as f:
        return f.read().decode("utf-8", "surrogateescape")

def main():
    if "PS3_LFX_BOUNCE_LIMIT" in read(LFX):
        print("Already applied.")
        return 0
    text, crlf, missing = {}, {}, []
    for path, pat, rep, name in EDITS:
        if path not in text:
            s = read(path)
            # undo both limit attempts: take the shader as it was before them
            if path == GLSL and "vec3 fill" in s:
                if not os.path.isfile(BACKUP):
                    print("NOTHING CHANGED. No backup " + BACKUP)
                    return 1
                s = read(BACKUP)
            crlf[path] = "\r\n" in s
            text[path] = s.replace("\r\n", "\n")
        text[path], n = re.subn(pat, rep, text[path])
        if n != 1:
            missing.append("%s: found %d times in %s" % (name, n, path))
    if missing:
        print("NOTHING CHANGED. Not found:")
        for x in missing:
            print("  " + x)
        return 1
    for path, s in text.items():
        if crlf[path]:
            s = s.replace("\n", "\r\n")
        shutil.copy2(path, path + ".before_blimit")
        with open(path, "wb") as f:
            f.write(s.encode("utf-8", "surrogateescape"))
        print("changed " + path)
    print("Done. Now build the engine again.")
    return 0

sys.exit(main())
