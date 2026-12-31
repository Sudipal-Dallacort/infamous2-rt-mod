# -*- coding: utf-8 -*-
"""Light source bounce up to 400%, a "Bounce spread" slider (reach beyond the
lamp's radius, computed in world space from the game's lights), and a wider
denoise filter for Bounce light. Run in the port's folder after
fix_bounce_limit.py. All places are looked for first; else nothing is written."""
import os, re, shutil, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
MENU = V + "vk_overlay_menu.inc"
OVER = V + "vk_overlay.cpp"

MENU_ROW = '''    { const int v = ps3_lightfx_get(PS3_LFX_BOUNCE_SPREAD);
      lrow(mrow_slider(R, "bspread", "Bounce spread", (float)v, 0.0f, 200.0f, 10.0f, v ? sfmt("+%d%%", v) : std::string("Off"), [](float x) { lfx_choose(PS3_LFX_BOUNCE_SPREAD, (int)x); })
           .d("Bounced light travels further than the lamp itself.").c(2).cm(CMP_F3), PS3_LFX_BOUNCE_SPREAD, gpu_light); }
'''

def after(x): return lambda m: m[0] + x
def before(x): return lambda m: x + m[0]
EDITS = [
    # reach: 1x..3x of the lamp's radius; further out the light loses its direction
    (GLSL, r"float fr = clamp\(1\.0 - d / L\.oacbn\.x, 0\.0, 1\.0\);",
        lambda m: "float fr = clamp(1.0 - d / (L.oacbn.x * max(p.l[1019].pos_type.w, 1.0)), 0.0, 1.0);", "falloff"),
    (GLSL, r"\(0\.6 \+ 0\.4 \* dot\(N, l\)\) \* bg",
        lambda m: "mix(0.6 + 0.4 * dot(N, l), 0.7, clamp(d / L.oacbn.x - 0.5, 0.0, 1.0)) * bg", "scattering"),
    # both cull tests must let those lamps through
    (GLSL, r"L\.oacbn\.x \* L\.oacbn\.x \* 1\.001\) continue;",
        lambda m: "L.oacbn.x * L.oacbn.x * 1.001 * max(p.l[1019].pos_type.w * p.l[1019].pos_type.w, 1.0)) continue;", "pixel cull"),
    (GLSL, r"keep = !\(dot\(dv, dv\) > L\.oacbn\.x \* L\.oacbn\.x \* 1\.001\);",
        lambda m: "keep = !(dot(dv, dv) > L.oacbn.x * L.oacbn.x * 1.001 * max(p.l[1019].pos_type.w * p.l[1019].pos_type.w, 1.0));", "tile cull"),
    # Bounce light: 8x8 instead of 4x4 depth-aware filter
    (GLSL, r"for \(int y = -2; y < 2; y\+\+\) for \(int x = -2; x < 2; x\+\+\) \{",
        lambda m: "for (int y = -4; y < 4; y++) for (int x = -4; x < 4; x++) {", "denoise"),
    (BACK, r"f\[1\] = \(float\)ps3_lightfx_get\(PS3_LFX_LIGHT_BOUNCE\) / 100\.0f;",
        after("\n        f[3] = 1.0f + (float)ps3_lightfx_get(PS3_LFX_BOUNCE_SPREAD) / 100.0f;"), "setting upload"),
    (BACK, r"static int vk_lfx_apply_blimit\(const char\* v\)[^\n]*\n",
        after("static int vk_lfx_apply_bspread(const char* v)  { ps3_lightfx_set(PS3_LFX_BOUNCE_SPREAD, v); return 1; }\n"), "applier"),
    (BACK, r'ps3_setting_register\("PS3RECOMP_BOUNCE_LIMIT", vk_lfx_apply_blimit\);',
        after('\n    ps3_setting_register("PS3RECOMP_BOUNCE_SPREAD", vk_lfx_apply_bspread);'), "register"),
    (LFX, r"PS3_LFX_COUNT(\s*\n\};)", lambda m: "PS3_LFX_BOUNCE_SPREAD,      /* percent, 0..200 */\n    PS3_LFX_COUNT" + m[1], "setting id"),
    (LFX, r'("PS3RECOMP_[A-Z_]+") \};', lambda m: m[1] + ', "PS3RECOMP_BOUNCE_SPREAD" };', "setting name"),
    (LFX, r"(case PS3_LFX_LIGHT_BOUNCE:\s*return x < 0 \? 0 : )x > 200 \? 200 : x;", lambda m: m[1] + "x > 400 ? 400 : x;", "400% range"),
    (LFX, r"(case PS3_LFX_LIGHT_DITHER:\s*return x != 0;)", lambda m: "case PS3_LFX_BOUNCE_SPREAD: return x < 0 ? 0 : x > 200 ? 200 : x;\n    " + m[1], "setting range"),
    (MENU, r'("Light source bounce", \(float\)v, 0\.0f, )200\.0f', lambda m: m[1] + "400.0f", "400% slider"),
    (MENU, r'(?m)^ +lrow\(mrow_toggle\(R, "rtsh",', before(MENU_ROW), "menu slider"),
    (MENU, r'"PS3RECOMP_BOUNCE_LIMIT",', after(' "PS3RECOMP_BOUNCE_SPREAD",'), "menu census"),
    (OVER, r"5:blimit,", after("5:bspread,"), "menu order"),
]

def read(p):
    with open(p, "rb") as f:
        return f.read().decode("utf-8", "surrogateescape")

def main():
    if "PS3_LFX_BOUNCE_SPREAD" in read(LFX):
        print("Already applied.")
        return 0
    text, crlf, missing = {}, {}, []
    for path, pat, rep, name in EDITS:
        if path not in text:
            s = read(path)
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
        shutil.copy2(path, path + ".before_spread")
        with open(path, "wb") as f:
            f.write(s.encode("utf-8", "surrogateescape"))
        print("changed " + path)
    print("Done. Now build the engine again.")
    return 0

sys.exit(main())
