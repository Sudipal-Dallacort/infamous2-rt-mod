# -*- coding: utf-8 -*-
"""Cinematic lighting (PS3RECOMP_CINEMA=0..100): wide soft glow around bright
sources and a filmic contrast curve. Run in the port's folder after
add_bounce_light.py. All places are looked for first; else nothing is written."""
import os, re, shutil, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
MENU = V + "vk_overlay_menu.inc"
OVER = V + "vk_overlay.cpp"

# strength is p.sz.w; images hold the square root of linear light
SHADERS = r'''/* PS3RECOMP_CINEMA: bright parts at quarter size -> two rounds of a gaussian ->
 * screened over the frame, then a filmic S curve. The tone pass reads the result. */
#define VK_CIN_HEAD \
"#version 450\n" \
"layout(std140, set = 0, binding = 0) uniform ToneP { vec4 c; vec4 sz; vec4 gi; vec4 gi2; } p;\n" \
"layout(set = 0, binding = 1) uniform sampler2D t0;\n" \
"layout(set = 0, binding = 2) uniform sampler2D t1;\n" \
"layout(location = 0) out vec4 o;\n"
static const char kVkCinDownFS[] = VK_CIN_HEAD
"void main() {\n"
"    ivec2 b = ivec2(gl_FragCoord.xy) * 4, m = textureSize(t0, 0) - 1;\n"
"    vec3 sum = vec3(0.0);\n"
"    for (int y = 0; y < 4; y++) for (int x = 0; x < 4; x++) {\n"
"        vec3 c = texelFetch(t0, min(b + ivec2(x, y), m), 0).rgb;\n"
"        sum += c * c * smoothstep(0.6, 0.95, max(c.r, max(c.g, c.b)));\n"
"    }\n"
"    o = vec4(sqrt(sum / 16.0), 1.0);\n"
"}\n";
#define VK_CIN_BLUR(DIR) VK_CIN_HEAD \
"void main() {\n" \
"    ivec2 q = ivec2(gl_FragCoord.xy), m = textureSize(t0, 0) - 1;\n" \
"    vec3 sum = vec3(0.0); float ws = 0.0;\n" \
"    for (int i = -8; i <= 8; i++) {\n" \
"        float w = exp(-float(i * i) / 32.0);\n" \
"        vec3 c = texelFetch(t0, clamp(q + " DIR " * i, ivec2(0), m), 0).rgb;\n" \
"        sum += c * c * w; ws += w;\n" \
"    }\n" \
"    o = vec4(sqrt(sum / ws), 1.0);\n" \
"}\n"
static const char kVkCinBlurHFS[] = VK_CIN_BLUR("ivec2(1, 0)");
static const char kVkCinBlurVFS[] = VK_CIN_BLUR("ivec2(0, 1)");
static const char kVkCinCompFS[] = VK_CIN_HEAD
"void main() {\n"
"    ivec2 px = ivec2(gl_FragCoord.xy);\n"
"    vec3 c = texelFetch(t0, px, 0).rgb;\n"
"    if (gl_FragCoord.x < p.sz.z) { o = vec4(c, 1.0); return; }\n"
"    ivec2 m = textureSize(t1, 0) - 1;\n"
"    vec2 g = gl_FragCoord.xy / 4.0 - 0.5;\n"
"    ivec2 i = ivec2(floor(g)); vec2 f = g - vec2(i);\n"
"    vec3 a = texelFetch(t1, clamp(i, ivec2(0), m), 0).rgb, b = texelFetch(t1, clamp(i + ivec2(1, 0), ivec2(0), m), 0).rgb;\n"
"    vec3 d = texelFetch(t1, clamp(i + ivec2(0, 1), ivec2(0), m), 0).rgb, e = texelFetch(t1, clamp(i + ivec2(1, 1), ivec2(0), m), 0).rgb;\n"
"    vec3 glow = mix(mix(a * a, b * b, f.x), mix(d * d, e * e, f.x), f.y);\n"
"    vec3 lin = 1.0 - (1.0 - c * c) * (1.0 - min(glow * 1.6 * p.sz.w, vec3(1.0)));\n"
"    vec3 v = sqrt(clamp(lin, 0.0, 1.0));\n"
"    o = vec4(mix(v, v * v * (3.0 - 2.0 * v), 0.3 * p.sz.w), 1.0);\n"
"}\n";

'''

STATE = '''/* PS3RECOMP_CINEMA: two quarter-size images for the glow and one full-size result */
static struct {
    vk_image a, b, c;
    VkFramebuffer fa, fb, fc;
    u32 w, h;
} s_cin;

'''

SETUP = '''    /* PS3RECOMP_CINEMA */
    float cin = (float)ps3_lightfx_get(PS3_LFX_CINEMA) / 100.0f;
    VkPipeline cpd = VK_NULL_HANDLE, cph = VK_NULL_HANDLE, cpv = VK_NULL_HANDLE, cpc = VK_NULL_HANDLE;
    const u32 cw = (di_w + 3u) / 4u, ch = (di_h + 3u) / 4u;
    if (cin > 0.0f) {
        cpd = vk_pass_pipeline(VK_PASS_CIN_DOWN, kVkCinDownFS, "cinematic bright", rp, 1);
        cph = vk_pass_pipeline(VK_PASS_CIN_H, kVkCinBlurHFS, "cinematic blur h", rp, 1);
        cpv = vk_pass_pipeline(VK_PASS_CIN_V, kVkCinBlurVFS, "cinematic blur v", rp, 1);
        cpc = vk_pass_pipeline(VK_PASS_CIN_COMP, kVkCinCompFS, "cinematic", rp, 1);
        if (!s_cin.fc || s_cin.w != di_w || s_cin.h != di_h) {
            if (s_cin.fa) { vk_batch_flush(); vk_fif_wait_other(); }
            vk_cin_free();
            if (!vk_pass_image(&s_cin.a, VK_FORMAT_R8G8B8A8_UNORM, cw, ch) &&
                !vk_pass_image(&s_cin.b, VK_FORMAT_R8G8B8A8_UNORM, cw, ch) &&
                !vk_pass_image(&s_cin.c, VK_FORMAT_R8G8B8A8_UNORM, di_w, di_h)) {
                s_cin.fa = vk_pass_framebuffer(rp, &s_cin.a.view, 1, cw, ch);
                s_cin.fb = vk_pass_framebuffer(rp, &s_cin.b.view, 1, cw, ch);
                s_cin.fc = vk_pass_framebuffer(rp, &s_cin.c.view, 1, di_w, di_h);
                s_cin.w = di_w; s_cin.h = di_h;
            }
        }
    }
    if (!cpd || !cph || !cpv || !cpc || !s_cin.fa || !s_cin.fb || !s_cin.fc) cin = 0.0f;
'''

FREE = '''static void vk_cin_free(void)
{
    if (s_cin.fa) pvkDestroyFramebuffer(s_vk.device, s_cin.fa, NULL);
    if (s_cin.fb) pvkDestroyFramebuffer(s_vk.device, s_cin.fb, NULL);
    if (s_cin.fc) pvkDestroyFramebuffer(s_vk.device, s_cin.fc, NULL);
    vk_destroy_image(&s_cin.a); vk_destroy_image(&s_cin.b); vk_destroy_image(&s_cin.c);
    memset(&s_cin, 0, sizeof s_cin);
}

'''

RECORD = '''if (vk_begin()) return 0;
    if (cin > 0.0f) {
        vk_pass_write_set(s_lp.set[VK_PASS_CIN_DOWN], &s_lp.tone_ubo, src->im.view, VK_NULL_HANDLE, VK_NULL_HANDLE);
        vk_pass_write_set(s_lp.set[VK_PASS_CIN_H], &s_lp.tone_ubo, s_cin.a.view, VK_NULL_HANDLE, VK_NULL_HANDLE);
        vk_pass_write_set(s_lp.set[VK_PASS_CIN_V], &s_lp.tone_ubo, s_cin.b.view, VK_NULL_HANDLE, VK_NULL_HANDLE);
        vk_pass_write_set(s_lp.set[VK_PASS_CIN_COMP], &s_lp.tone_ubo, src->im.view, s_cin.a.view, VK_NULL_HANDLE);
        vk_pass_record(rp, s_cin.fa, cpd, s_lp.set[VK_PASS_CIN_DOWN], cw, ch);
        for (int i = 0; i < 2; i++) {
            vk_pass_record(rp, s_cin.fb, cph, s_lp.set[VK_PASS_CIN_H], cw, ch);
            vk_pass_record(rp, s_cin.fa, cpv, s_lp.set[VK_PASS_CIN_V], cw, ch);
        }
        vk_pass_record(rp, s_cin.fc, cpc, s_lp.set[VK_PASS_CIN_COMP], di_w, di_h);
    }'''

MENU_ROW = '''    { const int v = ps3_lightfx_get(PS3_LFX_CINEMA);
      lrow(mrow_slider(R, "cinema", "Cinematic lighting", (float)v, 0.0f, 100.0f, 5.0f, v ? sfmt("%d%%", v) : std::string("Off"), [](float x) { lfx_choose(PS3_LFX_CINEMA, (int)x); })
           .d("Soft glow around lights and film-like contrast.").c(1).cm(CMP_F3), PS3_LFX_CINEMA, true); }
'''

def after(x): return lambda m: m[0] + x
def before(x): return lambda m: x + m[0]
EDITS = [
    (GLSL, r"static const char kVkToneFS\[\] =", before(SHADERS), "shaders"),
    (BACK, r"VK_PASS_COUNT(\s*\}\s*;)", lambda m: "VK_PASS_CIN_DOWN, VK_PASS_CIN_H, VK_PASS_CIN_V, VK_PASS_CIN_COMP, VK_PASS_COUNT" + m[1], "pass list"),
    (BACK, r"/\* the parked slot's pass UBOs", before(STATE), "state"),
    (BACK, r"(?m)^static int vk_lfx_tone\(const vk_eng_obj\* src\)\n\{", before(FREE), "free function"),
    (BACK, r"!ps3_lightfx_get\(PS3_LFX_GI\)\) return 0;",
        lambda m: "!ps3_lightfx_get(PS3_LFX_GI) && !ps3_lightfx_get(PS3_LFX_CINEMA)) return 0;", "tone condition"),
    (BACK, r"(?m)^ +/\* \[menu-e\] sz\.z: the F2 menu's compare line in pixels", before(SETUP), "setup"),
    (BACK, r"vk_postfx_compare_frac\(\) \* \(float\)di_w, 0\.0f,", lambda m: "vk_postfx_compare_frac() * (float)di_w, cin,", "strength"),
    (BACK, r"vk_pass_write_set\(s_lp\.set\[VK_PASS_TONE\], &s_lp\.tone_ubo, src->im\.view,",
        lambda m: "vk_pass_write_set(s_lp.set[VK_PASS_TONE], &s_lp.tone_ubo, cin > 0.0f ? s_cin.c.view : src->im.view,", "tone input"),
    (BACK, r"if \(vk_begin\(\)\) return 0;(?=\s*if \(gis > 0\.0f\) vk_pass_record)", lambda m: RECORD, "passes"),
    (BACK, r"memset\(&s_gi, 0, sizeof s_gi\);", after("\n        vk_cin_free();"), "cleanup"),
    (BACK, r"static int vk_lfx_apply_gi\(const char\* v\)[^\n]*\n",
        after("static int vk_lfx_apply_cinema(const char* v)   { ps3_lightfx_set(PS3_LFX_CINEMA, v); return 1; }\n"), "applier"),
    (BACK, r'ps3_setting_register\("PS3RECOMP_GI", vk_lfx_apply_gi\);',
        after('\n    ps3_setting_register("PS3RECOMP_CINEMA", vk_lfx_apply_cinema);'), "register"),
    (LFX, r"PS3_LFX_COUNT(\s*\n\};)", lambda m: "PS3_LFX_CINEMA,             /* percent, 0..100 */\n    PS3_LFX_COUNT" + m[1], "setting id"),
    (LFX, r'("PS3RECOMP_GI"(?:, "PS3RECOMP_RT_SHADOWS")?) \};', lambda m: m[1] + ', "PS3RECOMP_CINEMA" };', "setting name"),
    (LFX, r"(case PS3_LFX_LIGHT_DITHER:\s*return x != 0;)", lambda m: "case PS3_LFX_CINEMA:        return x < 0 ? 0 : x > 100 ? 100 : x;\n    " + m[1], "setting range"),
    (MENU, r"(?m)^ +\{ const int v = ps3_lightfx_get\(PS3_LFX_GI\);", before(MENU_ROW), "menu slider"),
    (MENU, r'"PS3RECOMP_GI",', after(' "PS3RECOMP_CINEMA",'), "menu census"),
    (OVER, r"5:gi,", after("5:cinema,"), "menu order"),
]

def main():
    text, crlf, missing = {}, {}, []
    for path, pat, rep, name in EDITS:
        if path not in text:
            if not os.path.isfile(path):
                missing.append(name + ": no file " + path)
                continue
            with open(path, "rb") as f:
                s = f.read().decode("utf-8", "surrogateescape")
            crlf[path] = "\r\n" in s
            text[path] = s.replace("\r\n", "\n")
            if path == GLSL and "kVkCinCompFS" in s:
                print("Already applied.")
                return 0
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
        shutil.copy2(path, path + ".before_cinema")
        with open(path, "wb") as f:
            f.write(s.encode("utf-8", "surrogateescape"))
        print("changed " + path)
    print("Done. Now build the engine again.")
    return 0

sys.exit(main())
