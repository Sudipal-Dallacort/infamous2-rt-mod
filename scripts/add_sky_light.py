# -*- coding: utf-8 -*-
"""Sky light (PS3RECOMP_SKY=0..100): the visible sky's brightness and colour drive
the light on the scene, smoothed over time; a dark sky darkens it. Also widens the
on-screen light sources of fix_light_spill.py. Run in the port's folder after
add_bounce_light.py. All places are looked for first; else nothing is written."""
import os, re, shutil, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
MENU = V + "vk_overlay_menu.inc"
OVER = V + "vk_overlay.cpp"

# sky = (strength, linear depth of the sky, 1 = no history yet, -)
SHADERS = r'''/* PS3RECOMP_SKY. Measure: a 32x18 grid over the frame; the pixels at the far plane are sky.
 * Their mean colour is blended into a 1x1 history (slowly; not at all with no sky on
 * screen, so looking down does not change the light). Apply: geometry is scaled by the
 * sky's brightness (never by more than 1.1) and takes a little of its hue; bright
 * pixels (lamps, neon), the far haze and the sky itself are left alone. */
#define VK_SKY_HEAD \
"#version 450\n" \
"layout(std140, set = 0, binding = 0) uniform ToneP { vec4 c; vec4 sz; vec4 gi; vec4 gi2; vec4 sky; } p;\n" \
"layout(set = 0, binding = 1) uniform sampler2D src;\n" \
"layout(set = 0, binding = 2) uniform sampler2D zt;\n" \
"layout(set = 0, binding = 3) uniform sampler2D hist;\n" \
"layout(location = 0) out vec4 o;\n"
static const char kVkSkyMeasureFS[] = VK_SKY_HEAD
"void main() {\n"
"    vec3 sum = vec3(0.0); float n = 0.0;\n"
"    for (int y = 0; y < 18; y++) for (int x = 0; x < 32; x++) {\n"
"        vec2 uv = (vec2(x, y) + 0.5) / vec2(32.0, 18.0);\n"
"        if ((uv.x < 0.52 && uv.y < 0.22) || (uv.x > 0.80 && uv.y > 0.72)) continue;\n"
"        if (texelFetch(zt, ivec2(uv * vec2(textureSize(zt, 0))), 0).r < p.sky.y * 0.99) continue;\n"
"        vec3 c = texelFetch(src, ivec2(uv * vec2(textureSize(src, 0))), 0).rgb;\n"
"        sum += c * c; n += 1.0;\n"
"    }\n"
"    float presence = smoothstep(10.0, 60.0, n);\n"
"    vec4 h = p.sky.z > 0.5 ? vec4(0.0) : texelFetch(hist, ivec2(0), 0);\n"
"    if (presence <= 0.0) { o = h; return; }\n"
"    vec3 now = sum / n;\n"
"    o = vec4(h.a < 0.5 ? now : mix(h.rgb, now, 0.03 * presence), 1.0);\n"
"}\n";
static const char kVkSkyApplyFS[] = VK_SKY_HEAD
"void main() {\n"
"    ivec2 px = ivec2(gl_FragCoord.xy);\n"
"    vec3 c = texelFetch(src, px, 0).rgb;\n"
"    o = vec4(c, 1.0);\n"
"    if (gl_FragCoord.x < p.sz.z) return;\n"
"    vec4 h = texelFetch(hist, ivec2(0), 0);\n"
"    vec2 uv = gl_FragCoord.xy / p.sz.xy;\n"
"    if (h.a < 0.5 || (uv.x < 0.52 && uv.y < 0.22) || (uv.x > 0.80 && uv.y > 0.72)) return;\n"
"    float d = texelFetch(zt, ivec2(uv * vec2(textureSize(zt, 0))), 0).r;\n"
"    if (d >= p.sky.y * 0.99) return;\n"
"    float Y = max(dot(h.rgb, vec3(0.2126, 0.7152, 0.0722)), 1e-4);\n"
"    float keep = max(smoothstep(0.55, 0.9, max(c.r, max(c.g, c.b))), smoothstep(0.05, 0.3, d / p.sky.y));\n"
"    float s = p.sky.x * (1.0 - keep);\n"
"    float k = mix(1.0, clamp(sqrt(Y / 0.25), 0.45, 1.1), s);\n"
"    vec3 tint = mix(vec3(1.0), clamp(h.rgb / Y, 0.6, 1.5), 0.25 * s);\n"
"    o.rgb = sqrt(clamp(c * c * k * tint, 0.0, 1.0));\n"
"}\n";

'''

STATE = '''/* PS3RECOMP_SKY: the 1x1 sky colour (two, written in turn) and the relit frame */
static struct {
    vk_image h[2], out;
    VkFramebuffer fh[2], fout;
    VkRenderPass rp_h;
    float depth;            /* linear depth of the far plane, from the AO's constants */
    u32 w, hgt;
    int cur, have;
} s_sky;

'''

FREE = '''static void vk_sky_free(void)
{
    for (int i = 0; i < 2; i++) { if (s_sky.fh[i]) pvkDestroyFramebuffer(s_vk.device, s_sky.fh[i], NULL); vk_destroy_image(&s_sky.h[i]); s_sky.fh[i] = VK_NULL_HANDLE; }
    if (s_sky.fout) pvkDestroyFramebuffer(s_vk.device, s_sky.fout, NULL);
    s_sky.fout = VK_NULL_HANDLE;
    vk_destroy_image(&s_sky.out);
    s_sky.w = s_sky.hgt = 0; s_sky.have = 0;
}

'''

SETUP = '''    /* PS3RECOMP_SKY */
    float sky = (float)ps3_lightfx_get(PS3_LFX_SKY) / 100.0f;
    VkPipeline skm = VK_NULL_HANDLE, ska = VK_NULL_HANDLE;
    VkImageView base = src->im.view;           /* what the later passes read */
    if (sky > 0.0f && zok && s_sky.depth > 0.0f) {
        VkRenderPass rph = vk_pass_render_pass(&s_sky.rp_h, VK_FORMAT_R16G16B16A16_SFLOAT, 1);
        skm = rph ? vk_pass_pipeline(VK_PASS_SKY_MEASURE, kVkSkyMeasureFS, "sky measure", rph, 1) : VK_NULL_HANDLE;
        ska = vk_pass_pipeline(VK_PASS_SKY_APPLY, kVkSkyApplyFS, "sky light", rp, 1);
        if (skm && ska && (!s_sky.fout || s_sky.w != di_w || s_sky.hgt != di_h)) {
            if (s_sky.fout) { vk_batch_flush(); vk_fif_wait_other(); }
            vk_sky_free();
            if (!vk_pass_image(&s_sky.h[0], VK_FORMAT_R16G16B16A16_SFLOAT, 1, 1) &&
                !vk_pass_image(&s_sky.h[1], VK_FORMAT_R16G16B16A16_SFLOAT, 1, 1) &&
                !vk_pass_image(&s_sky.out, VK_FORMAT_R8G8B8A8_UNORM, di_w, di_h)) {
                s_sky.fh[0] = vk_pass_framebuffer(rph, &s_sky.h[0].view, 1, 1, 1);
                s_sky.fh[1] = vk_pass_framebuffer(rph, &s_sky.h[1].view, 1, 1, 1);
                s_sky.fout = vk_pass_framebuffer(rp, &s_sky.out.view, 1, di_w, di_h);
                s_sky.w = di_w; s_sky.hgt = di_h;
            }
        }
    }
    if (!skm || !ska || !s_sky.fout || !s_sky.fh[0] || !s_sky.fh[1]) sky = 0.0f;
    if (sky > 0.0f) base = s_sky.out.view;
'''

PARAMS = '''
    const float skyp[4] = { sky, s_sky.depth, s_sky.have ? 0.0f : 1.0f, 0.0f };
    memcpy((char*)s_lp.tone_ubo.ptr + sizeof gp, skyp, sizeof skyp);'''

RECORD = '''    if (sky > 0.0f) {
        const int nx = s_sky.cur ^ 1;
        vk_pass_write_set(s_lp.set[VK_PASS_SKY_MEASURE], &s_lp.tone_ubo, src->im.view, s_lp.lfx_hd.view, s_sky.h[s_sky.cur].view);
        vk_pass_write_set(s_lp.set[VK_PASS_SKY_APPLY], &s_lp.tone_ubo, src->im.view, s_lp.lfx_hd.view, s_sky.h[nx].view);
        vk_pass_record(s_sky.rp_h, s_sky.fh[nx], skm, s_lp.set[VK_PASS_SKY_MEASURE], 1, 1);
        vk_pass_record(rp, s_sky.fout, ska, s_lp.set[VK_PASS_SKY_APPLY], di_w, di_h);
        s_sky.cur = nx; s_sky.have = 1;
    }
'''

DEPTH = '''
                {   /* PS3RECOMP_SKY: ssao_lin(0xFFFFFF) */
                    const float z = 16777215.0f * (cf[0] / 16777216.0f) + cf[1];
                    s_sky.depth = z > 0.0f ? 1.0f / z : 0.0f;
                }'''

MENU_ROW = '''    { const int v = ps3_lightfx_get(PS3_LFX_SKY);
      lrow(mrow_slider(R, "sky", "Sky light", (float)v, 0.0f, 100.0f, 5.0f, v ? sfmt("%d%%", v) : std::string("Off"), [](float x) { lfx_choose(PS3_LFX_SKY, (int)x); })
           .d("The sky's brightness and colour light the scene. Needs Ambient occlusion: Full or higher.").c(1).cm(CMP_F3), PS3_LFX_SKY, gpu_ssao); }
'''

def after(x): return lambda m: m[0] + x
def before(x): return lambda m: x + m[0]
EDITS = [
    (GLSL, r"static const char kVkToneFS\[\] =", before(SHADERS), "shaders"),
    (BACK, r"VK_PASS_COUNT(\s*\}\s*;)", lambda m: "VK_PASS_SKY_MEASURE, VK_PASS_SKY_APPLY, VK_PASS_COUNT" + m[1], "pass list"),
    (BACK, r"/\* the parked slot's pass UBOs", before(STATE), "state"),
    (BACK, r"s_gi\.ez\[0\] = cf\[62\]; s_gi\.ez\[1\] = cf\[63\];", after(DEPTH), "sky depth"),
    (BACK, r"(?m)^static int vk_lfx_tone\(const vk_eng_obj\* src\)\n\{", before(FREE), "free function"),
    (BACK, r"!ps3_lightfx_get\(PS3_LFX_GI\)", after(" && !ps3_lightfx_get(PS3_LFX_SKY)"), "tone condition"),
    (BACK, r"(?m)^ +/\* \[menu-e\] sz\.z: the F2 menu's compare line in pixels", before(SETUP), "setup"),
    (BACK, r"memcpy\(s_lp\.tone_ubo\.ptr, gp, sizeof gp\);", after(PARAMS), "shader settings"),
    (BACK, r"memset\(&s_gi, 0, sizeof s_gi\);", after("\n        vk_sky_free();\n        if (s_sky.rp_h) pvkDestroyRenderPass(d, s_sky.rp_h, NULL);\n        memset(&s_sky, 0, sizeof s_sky);"), "cleanup"),
    (BACK, r"static int vk_lfx_apply_gi\(const char\* v\)[^\n]*\n",
        after("static int vk_lfx_apply_sky(const char* v)      { ps3_lightfx_set(PS3_LFX_SKY, v); return 1; }\n"), "applier"),
    (BACK, r'ps3_setting_register\("PS3RECOMP_GI", vk_lfx_apply_gi\);',
        after('\n    ps3_setting_register("PS3RECOMP_SKY", vk_lfx_apply_sky);'), "register"),
    (LFX, r"PS3_LFX_COUNT(\s*\n\};)", lambda m: "PS3_LFX_SKY,                /* percent, 0..100 */\n    PS3_LFX_COUNT" + m[1], "setting id"),
    (LFX, r'("PS3RECOMP_(?:GI|RT_SHADOWS|CINEMA|LIGHT_BOUNCE)") \};', lambda m: m[1] + ', "PS3RECOMP_SKY" };', "setting name"),
    (LFX, r"(case PS3_LFX_LIGHT_DITHER:\s*return x != 0;)", lambda m: "case PS3_LFX_SKY:           return x < 0 ? 0 : x > 100 ? 100 : x;\n    " + m[1], "setting range"),
    (MENU, r"(?m)^ +\{ const int v = ps3_lightfx_get\(PS3_LFX_GI\);", before(MENU_ROW), "menu slider"),
    (MENU, r'"PS3RECOMP_GI",', after(' "PS3RECOMP_SKY",'), "menu census"),
    (OVER, r"5:gi,", after("5:sky,"), "menu order"),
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
            if path == GLSL and "kVkSkyApplyFS" in s:
                print("Already applied.")
                return 0
        text[path], n = re.subn(pat, rep, text[path])
        if n != 1:
            missing.append("%s: found %d times in %s" % (name, n, path))
    if not missing:
        s = text[BACK]
        # the tone buffer grows by one vec4
        s, n = re.subn(r"(tone_ubo, )64(?=,)", r"\g<1>80", s)
        if n != 2:
            missing.append("tone buffer: found %d times" % n)
        # everything in the tone pass after the setup reads the relit frame
        a = s.find("    float gp[16] = {")
        b = s.find("\n}\n", a)
        if a < 0 or b < 0:
            missing.append("tone pass body")
        else:
            body = s[a:b].replace("src->im.view", "base")
            body, n = re.subn(r"(?m)^    if \(vk_begin\(\)\) return 0;\n", lambda m: m[0] + RECORD, body, count=1)
            if n != 1:
                missing.append("tone pass begin")
            s = s[:a] + body + s[b:]
        text[BACK] = s
    if missing:
        print("NOTHING CHANGED. Not found:")
        for x in missing:
            print("  " + x)
        return 1
    # more kinds of on-screen sources: white lamps and windows too, a wider reach
    g = text[GLSL]
    old = 'float e = smoothstep(0.5, 0.85, hi) * smoothstep(0.3, 0.6, (hi - lo) / max(hi, 1e-3));'
    wide = old in g
    if wide:
        g = g.replace(old, 'float e = max(smoothstep(0.5, 0.85, hi) * smoothstep(0.3, 0.6, (hi - lo) / max(hi, 1e-3)), 0.5 * smoothstep(0.8, 0.97, hi));')
        g = g.replace('0.22 * float(zs.y)', '0.3 * float(zs.y)')
        text[GLSL] = g
    print("wider light sources: " + ("yes" if wide else "fix_light_spill.py not applied, skipped"))
    for path, s in text.items():
        if crlf[path]:
            s = s.replace("\n", "\r\n")
        shutil.copy2(path, path + ".before_sky")
        with open(path, "wb") as f:
            f.write(s.encode("utf-8", "surrogateescape"))
        print("changed " + path)
    print("Done. Now build the engine again.")
    return 0

sys.exit(main())
