# -*- coding: utf-8 -*-
"""1) All the lighting passes run on the scene BEFORE the HUD is drawn (at the
game's final composite), so text and interface are not touched or picked up.
2) Bounce light picks up only bright sources, is less grainy and gentler, and has
a "Bounce light rays" slider. 3) Light source bounce goes to 400%.
Run in the port's folder. Runs upgrade_bounce_spread.py first if it is missing.
All places are looked for first; if one is missing, nothing is written."""
import os, re, shutil, subprocess, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
UPS = V + "vk_upscale.inc"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
MENU = V + "vk_overlay_menu.inc"
OVER = V + "vk_overlay.cpp"

def read(p):
    with open(p, "rb") as f:
        return f.read().decode("utf-8", "surrogateescape")

COMPOSITE = '''/* The lighting passes on the finished scene, before the HUD: the tone pass draws
 * into the display image (scratch here), which is copied back into the target. */
static int s_lfx_comp;          /* this frame has them already */
static void vk_lfx_composite(vk_eng_obj* s)
{
    vk_image* const di = vk_disp_img();
    if (!s || !di || !di->img || s->im.fmt != VK_FORMAT_R8G8B8A8_UNORM || s->w != vk_disp_w() || s->h != vk_disp_h() || vk_begin()) return;
    vk_barrier_image(s->im.img, VK_IMAGE_ASPECT_COLOR_BIT, VK_IMAGE_LAYOUT_GENERAL);
    vk_barrier_image(di->img, VK_IMAGE_ASPECT_COLOR_BIT, VK_IMAGE_LAYOUT_GENERAL);
    vk_barrier_all();
    if (!vk_lfx_tone(s)) return;
    const VkImageSubresourceLayers cl = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };
    VkImageCopy c;
    memset(&c, 0, sizeof c);
    c.srcSubresource = cl; c.dstSubresource = cl;
    c.extent.width = s->w; c.extent.height = s->h; c.extent.depth = 1;
    if (vk_begin()) return;
    vk_barrier_all();
    pvkCmdCopyImage(s_vk.cmd, di->img, VK_IMAGE_LAYOUT_GENERAL, s->im.img, VK_IMAGE_LAYOUT_GENERAL, 1, &c);
    vk_barrier_all();
    vk_bb_forget();
    if (s->ms.img) { s->ms_ok = 0; vk_ms_dirty(s, s->w, s->h); }
    if (!s_lfx_comp) { static int said; if (!said) { said = 1; VK_LOG("[lfx] lighting applied before the HUD\\n"); } }
    s_lfx_comp = 1;
    if (!s_batch.recording) vk_submit_and_wait();
}

'''

MENU_ROW = '''    { const int v = ps3_lightfx_get(PS3_LFX_GI_RAYS);
      lrow(mrow_slider(R, "girays", "Bounce light rays", (float)v, 0.0f, 32.0f, 4.0f, v ? sfmt("%d", v) : std::string("8"), [](float x) { lfx_choose(PS3_LFX_GI_RAYS, (int)x); })
           .d("More rays: smoother bounce light, lower frame rate.").c(2).cm(CMP_F3), PS3_LFX_GI_RAYS, gpu_ssao); }
'''

def after(x): return lambda m: m[0] + x
def before(x): return lambda m: x + m[0]

# file, pattern, replacement(match), name, required
EDITS = [
    (UPS, r"(?m)^static void vk_ip_finish\(void\)\n\{", before(COMPOSITE), "composite hook", True),
    (UPS, r"s_ip\.pending = 0;\n    vk_postfx_set_resolved\(resolved\);\n",
        lambda m: "s_ip.pending = 0;\n    vk_lfx_composite(s);\n    vk_postfx_set_resolved(resolved);\n", "composite call", True),
    (BACK, r'(?m)^#include "vk_upscale\.inc"', before("static int vk_lfx_tone(const vk_eng_obj* src);\n"), "declaration", True),
    (BACK, r"if \(vk_lfx_tone\(o\)\) \{", lambda m: "const int lfx_done = s_lfx_comp; s_lfx_comp = 0;\n        if (!lfx_done && vk_lfx_tone(o)) {", "present", True),
    (BACK, r"(const float skyp\[4\] = \{ sky, s_sky\.depth, s_sky\.have \? 0\.0f : 1\.0f, )0\.0f \};",
        lambda m: m[1] + "ps3_lightfx_get(PS3_LFX_GI_RAYS) ? (float)ps3_lightfx_get(PS3_LFX_GI_RAYS) : 8.0f };", "rays upload", True),
    (BACK, r"static int vk_lfx_apply_gi\(const char\* v\)[^\n]*\n",
        after("static int vk_lfx_apply_girays(const char* v)   { ps3_lightfx_set(PS3_LFX_GI_RAYS, v); return 1; }\n"), "applier", True),
    (BACK, r'ps3_setting_register\("PS3RECOMP_GI", vk_lfx_apply_gi\);',
        after('\n    ps3_setting_register("PS3RECOMP_GI_RAYS", vk_lfx_apply_girays);'), "register", True),
    (LFX, r"PS3_LFX_COUNT(\s*\n\};)", lambda m: "PS3_LFX_GI_RAYS,            /* 0 = 8, else 4..32 */\n    PS3_LFX_COUNT" + m[1], "setting id", True),
    (LFX, r'("PS3RECOMP_[A-Z_]+") \};', lambda m: m[1] + ', "PS3RECOMP_GI_RAYS" };', "setting name", True),
    (LFX, r"(case PS3_LFX_LIGHT_DITHER:\s*return x != 0;)",
        lambda m: "case PS3_LFX_GI_RAYS:       return x <= 0 ? 0 : x < 4 ? 4 : x > 32 ? 32 : x;\n    " + m[1], "setting range", True),
    (LFX, r"(case PS3_LFX_LIGHT_BOUNCE:\s*return x < 0 \? 0 : )x > \d+ \? \d+ : x;", lambda m: m[1] + "x > 400 ? 400 : x;", "400% range", True),
    (MENU, r'("Light source bounce", \(float\)v, 0\.0f, )\d+\.0f', lambda m: m[1] + "400.0f", "400% slider", True),
    (MENU, r"(?m)^ +\{ const int v = ps3_lightfx_get\(PS3_LFX_SSAO_STRENGTH\);", before(MENU_ROW), "menu slider", True),
    (MENU, r'"PS3RECOMP_GI",', after(' "PS3RECOMP_GI_RAYS",'), "menu census", True),
    (OVER, r"5:gi,", after("5:girays,"), "menu order", True),
]

def shaders(g, missing):
    """The bounce light shader, and the HUD masks that are not needed any more."""
    a = g.find("static const char kVkGiFS[]")
    b = g.find('"}\\n";', a)
    if a < 0 or b < 0:
        missing.append("bounce light shader")
        return g
    gi = g[a:b]
    def sub(old, new, name):
        nonlocal gi
        if old not in gi:
            missing.append(name)
        gi = gi.replace(old, new, 1)
    sub("vec4 gi2; } p;", "vec4 gi2; vec4 sky; } p;", "uniforms")
    sub("const int RAYS = 8, STEPS = 12;", "const int STEPS = 12;", "ray count")
    sub('"void main() {\\n"\n', '"void main() {\\n"\n"    int RAYS = clamp(int(p.sky.w + 0.5), 4, 32);\\n"\n', "main")
    sub("sum += c * c * (1.0 - s * s);",
        "sum += min(c * c, vec3(0.6)) * (1.0 - s * s) * smoothstep(0.4, 0.8, max(c.r, max(c.g, c.b)));", "sources only")
    if "vec3 spill" in gi:
        gi = gi.replace("for (int i = 0; i < 16; i++) {", "for (int i = 0; i < 2 * RAYS; i++) {")
        gi = gi.replace("(float(i) + jit) / 16.0", "(float(i) + jit) / float(2 * RAYS)")
        gi = gi.replace("spill * 0.25", "spill * (2.0 / float(RAYS))")
        gi = re.sub(r'(?m)^"        if \(\(uv\.x < 0\.52 && uv\.y < 0\.22\) \|\| \(uv\.x > 0\.80 && uv\.y > 0\.72\)\) continue;\\n"\n', "", gi)
    g = g[:a] + gi + g[b:]
    # gentler slider, wider denoise
    g = g.replace("p.gi.x * 6.0 * (lin", "p.gi.x * 3.0 * (lin")
    g = g.replace("for (int y = -2; y < 2; y++) for (int x = -2; x < 2; x++) {", "for (int y = -4; y < 4; y++) for (int x = -4; x < 4; x++) {")
    # no HUD in the picture here: sky light needs no holes for it
    g = g.replace('"        if ((uv.x < 0.52 && uv.y < 0.22) || (uv.x > 0.80 && uv.y > 0.72)) continue;\\n"\n', "")
    g = g.replace('float s = p.sky.x * (1.0 - keep) * (1.0 - hud);', 'float s = p.sky.x * (1.0 - keep);')
    return g

def main():
    if "PS3_LFX_GI_RAYS" in read(LFX):
        print("Already applied.")
        return 0
    if "PS3_LFX_BOUNCE_SPREAD" not in read(LFX):
        up = os.path.join(os.path.dirname(os.path.abspath(__file__)), "upgrade_bounce_spread.py")
        print("upgrade_bounce_spread.py was not applied yet, running it:")
        sys.stdout.flush()
        if not os.path.isfile(up) or subprocess.call([sys.executable, up]) or "PS3_LFX_BOUNCE_SPREAD" not in read(LFX):
            print("NOTHING CHANGED. upgrade_bounce_spread.py is needed first.")
            return 1
    text, crlf, missing = {}, {}, []
    for path in (GLSL, BACK, UPS, LFX, MENU, OVER):
        s = read(path)
        crlf[path] = "\r\n" in s
        text[path] = s.replace("\r\n", "\n")
    for path, pat, rep, name, required in EDITS:
        text[path], n = re.subn(pat, rep, text[path])
        if n != 1 and required:
            missing.append("%s: found %d times in %s" % (name, n, path))
    text[GLSL] = shaders(text[GLSL], missing)
    if missing:
        print("NOTHING CHANGED. Not found:")
        for x in missing:
            print("  " + x)
        return 1
    for path, s in text.items():
        if crlf[path]:
            s = s.replace("\n", "\r\n")
        shutil.copy2(path, path + ".before_hudless")
        with open(path, "wb") as f:
            f.write(s.encode("utf-8", "surrogateescape"))
        print("changed " + path)
    print("Done. Now build the engine again.")
    return 0

sys.exit(main())
