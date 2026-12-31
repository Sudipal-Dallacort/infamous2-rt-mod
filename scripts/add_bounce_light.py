# -*- coding: utf-8 -*-
"""Adds screen-space ray traced bounce light (PS3RECOMP_GI=0..200) on top of the
ray traced AO change. Run in the port's folder. Every place is looked for first;
if one is missing, nothing is written."""
import os, re, shutil, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
MENU = V + "vk_overlay_menu.inc"
OVER = V + "vk_overlay.cpp"

# ---- shaders -----------------------------------------------------------------
GI_UBO = r'''"layout(std140, set = 0, binding = 0) uniform ToneP { vec4 c; vec4 sz; vec4 gi; vec4 gi2; } p;\n"'''

GI_SHADER = r'''/* PS3RECOMP_GI: one bounce of light, screen space, at half resolution. 8 rays per
 * pixel march the full-res linear depth; a ray that hits takes the finished
 * frame's colour there. gi = (strength, D0.y, D0.z, D0.w), gi2 = (E0.z, E0.w, rs).
 * The normal comes from depth differences (the nearer of the two sides). */
static const char kVkGiFS[] =
"#version 450\n"
''' + GI_UBO + r'''
"layout(set = 0, binding = 1) uniform sampler2D src;\n"
"layout(set = 0, binding = 2) uniform sampler2D zt;\n"
"layout(location = 0) out vec4 o;\n"
"const float bayer4[16] = float[16](0.0, 8.0, 2.0, 10.0, 12.0, 4.0, 14.0, 6.0, 3.0, 11.0, 1.0, 9.0, 15.0, 7.0, 13.0, 5.0);\n"
"const int RAYS = 8, STEPS = 12;\n"
"void main() {\n"
"    o = vec4(0.0);\n"
"    ivec2 hp = ivec2(gl_FragCoord.xy);\n"
"    ivec2 zs = textureSize(zt, 0), m = zs - 1;\n"
"    ivec2 cs0 = textureSize(src, 0);\n"
"    ivec2 pp = min(hp * 2, m);\n"
"    float d = texelFetch(zt, pp, 0).r;\n"
"    if (!(d > 0.0)) return;\n"
"    float rcp = 1.0 / clamp(d, p.gi2.x, p.gi2.y);\n"
"    vec2 sc = 2.0 * p.gi2.zw * p.gi.yz * rcp;\n"
"    float hz = p.gi.w * d * rcp;\n"
"    if (!(abs(hz) > 0.0)) return;\n"
"    float xa = texelFetch(zt, min(pp + ivec2(1, 0), m), 0).r - d, xb = d - texelFetch(zt, max(pp - ivec2(1, 0), ivec2(0)), 0).r;\n"
"    float ya = texelFetch(zt, min(pp + ivec2(0, 1), m), 0).r - d, yb = d - texelFetch(zt, max(pp - ivec2(0, 1), ivec2(0)), 0).r;\n"
"    vec2 slope = vec2(abs(xa) < abs(xb) ? xa : xb, abs(ya) < abs(yb) ? ya : yb) * sc / hz;\n"
"    vec3 N = sign(hz) * normalize(vec3(slope, -1.0));\n"
"    float R = min(6.0, 0.3 * float(zs.y) / max(abs(sc.x), 1e-3));\n"
"    float sg = N.z >= 0.0 ? 1.0 : -1.0;\n"
"    float a = -1.0 / (sg + N.z), b = N.x * N.y * a;\n"
"    vec3 T = vec3(1.0 + sg * N.x * N.x * a, sg * b, -sg * N.x);\n"
"    vec3 B = vec3(b, sg + N.y * N.y * a, -N.y);\n"
"    float rot = (bayer4[(hp.y & 3) * 4 + (hp.x & 3)] + 0.5) / 16.0;\n"
"    float jit = (bayer4[((hp.y + 2) & 3) * 4 + ((hp.x + 1) & 3)] + 0.5) / 16.0;\n"
"    vec3 sum = vec3(0.0);\n"
"    for (int i = 0; i < RAYS; i++) {\n"
"        float u = (float(i) + 0.5) / float(RAYS);\n"
"        float phi = float(i) * 2.3999632 + rot * 6.2831853;\n"
"        vec3 dir = sqrt(u) * (cos(phi) * T + sin(phi) * B) + sqrt(1.0 - u) * N;\n"
"        for (int k = 0; k < STEPS; k++) {\n"
"            float s = (float(k) + jit) / float(STEPS);\n"
"            float t = s * s * R;\n"
"            vec3 q = N * 0.05 + dir * t;\n"
"            ivec2 h = pp + ivec2(floor(q.xy * sc + 0.5));\n"
"            if (any(lessThan(h, ivec2(0))) || any(greaterThan(h, m))) break;\n"
"            if (h == pp) continue;\n"
"            float behind = d + q.z * hz - texelFetch(zt, h, 0).r;\n"
"            if (behind > 0.05 * abs(hz) && behind < 1.5 * abs(hz)) {\n"
"                vec3 c = texelFetch(src, ivec2((vec2(h) + 0.5) / vec2(zs) * vec2(cs0)), 0).rgb;\n"
"                sum += c * c * (1.0 - s * s);\n"
"                break;\n"
"            }\n"
"        }\n"
"    }\n"
"    o = vec4(sqrt(clamp(sum / float(RAYS), 0.0, 1.0)), 1.0);\n"
"}\n";

'''

# added to the tone pass: a 4x4 depth-aware filter (removes the ray noise), then the light
GI_APPLY = r'''"    if (p.gi.x > 0.0) {\n"
"        ivec2 zs = textureSize(zt, 0), gs = textureSize(git, 0);\n"
"        ivec2 zp = ivec2(gl_FragCoord.xy / p.sz.xy * vec2(zs));\n"
"        float d = texelFetch(zt, zp, 0).r;\n"
"        ivec2 g0 = zp / 2;\n"
"        vec3 sum = vec3(0.0); float ws = 0.0;\n"
"        for (int y = -2; y < 2; y++) for (int x = -2; x < 2; x++) {\n"
"            ivec2 g = clamp(g0 + ivec2(x, y), ivec2(0), gs - 1);\n"
"            float dz = abs(texelFetch(zt, min(g * 2, zs - 1), 0).r - d) / max(abs(d), 1e-6);\n"
"            float w = max(0.0, 1.0 - dz * 30.0) + 1e-5;\n"
"            vec3 v = texelFetch(git, g, 0).rgb;\n"
"            sum += v * v * w; ws += w;\n"
"        }\n"
"        vec3 lin = c.rgb * c.rgb;\n"
"        lin += sum / ws * p.gi.x * 2.0 * (lin * 2.0 + 0.04);\n"
"        c.rgb = sqrt(clamp(lin, 0.0, 1.0));\n"
"    }\n"
'''

# ---- C -----------------------------------------------------------------------
GI_STATE = '''/* PS3RECOMP_GI: what the last full-res AO left for the bounce light, and its half-res image */
static struct {
    float d0[3], ez[2], rs[2];
    int age;                /* presents since the depth was written; 0 = never */
    vk_image img;
    VkFramebuffer fb;
    u32 w, h;
} s_gi;

'''

GI_PREPARE = '''    /* PS3RECOMP_GI: the half-res bounce light image and its pipeline */
    float gis = (float)ps3_lightfx_get(PS3_LFX_GI) / 100.0f;
    VkPipeline gip = VK_NULL_HANDLE;
    const int zok = s_gi.age > 0 && s_gi.age <= 2 && s_lp.lfx_hd.view && s_lp.lfx_w && s_lp.lfx_h;
    if (s_gi.age > 0 && s_gi.age < 1000) s_gi.age++;
    if (gis > 0.0f && zok) {
        const u32 gw = (s_lp.lfx_w + 1u) / 2u, gh = (s_lp.lfx_h + 1u) / 2u;
        gip = vk_pass_pipeline(VK_PASS_GI, kVkGiFS, "bounce light", rp, 1);
        if (gip && (!s_gi.fb || s_gi.w != gw || s_gi.h != gh)) {
            if (s_gi.fb) { vk_batch_flush(); vk_fif_wait_other(); pvkDestroyFramebuffer(s_vk.device, s_gi.fb, NULL); s_gi.fb = VK_NULL_HANDLE; vk_destroy_image(&s_gi.img); }
            if (!vk_pass_image(&s_gi.img, VK_FORMAT_R8G8B8A8_UNORM, gw, gh)) {
                s_gi.fb = vk_pass_framebuffer(rp, &s_gi.img.view, 1, gw, gh);
                if (!s_gi.fb) vk_destroy_image(&s_gi.img);
            }
            s_gi.w = gw; s_gi.h = gh;
        }
    }
    if (!gip || !s_gi.fb) gis = 0.0f;
'''

TONE_TAIL = '''    float gp[16] = { (float)sh / 100.0f, (float)mt / 100.0f, (float)hl / 100.0f, (float)cl / 100.0f,
                     (float)di_w, (float)di_h, vk_postfx_compare_frac() * (float)di_w, 0.0f,
                     gis, s_gi.d0[0], s_gi.d0[1], s_gi.d0[2], s_gi.ez[0], s_gi.ez[1], s_gi.rs[0], s_gi.rs[1] };
    memcpy(s_lp.tone_ubo.ptr, gp, sizeof gp);
    vk_pass_write_set(s_lp.set[VK_PASS_TONE], &s_lp.tone_ubo, src->im.view,
                      gis > 0.0f ? s_lp.lfx_hd.view : VK_NULL_HANDLE, gis > 0.0f ? s_gi.img.view : VK_NULL_HANDLE);
    if (gis > 0.0f) vk_pass_write_set(s_lp.set[VK_PASS_GI], &s_lp.tone_ubo, src->im.view, s_lp.lfx_hd.view, VK_NULL_HANDLE);
    if (vk_begin()) return 0;
    if (gis > 0.0f) vk_pass_record(rp, s_gi.fb, gip, s_lp.set[VK_PASS_GI], s_gi.w, s_gi.h);
    vk_pass_record(rp, s_lp.tone_fb, pipe, s_lp.set[VK_PASS_TONE], di_w, di_h);'''

SAVE_DEPTH = '''            {   /* PS3RECOMP_GI: this frame's depth is in lfx_hd */
                const float* cf = (const float*)consts;
                s_gi.d0[0] = cf[57]; s_gi.d0[1] = cf[58]; s_gi.d0[2] = cf[59];
                s_gi.ez[0] = cf[62]; s_gi.ez[1] = cf[63];
                s_gi.rs[0] = ssc ? s_res.sx : 1.0f; s_gi.rs[1] = ssc ? s_res.s : 1.0f;
                s_gi.age = 1;
            }
'''

MENU_ROW = '''    { const int v = ps3_lightfx_get(PS3_LFX_GI);
      lrow(mrow_slider(R, "gi", "Bounce light", (float)v, 0.0f, 200.0f, 5.0f, v ? sfmt("%d%%", v) : std::string("Off"), [](float x) { lfx_choose(PS3_LFX_GI, (int)x); })
           .d("Lit surfaces light their surroundings. Needs Ambient occlusion: Full or higher.").c(2).cm(CMP_F3), PS3_LFX_GI, gpu_ssao); }
'''

# file, pattern, replacement(match), name
def after(x): return lambda m: m[0] + x
def before(x): return lambda m: x + m[0]
EDITS = [
    (GLSL, r"static const char kVkToneFS\[\] =", before(GI_SHADER), "GI shader"),
    (GLSL, r'("#version 450\\n"\s*)"layout\(std140, set = 0, binding = 0\) uniform ToneP \{ vec4 c; vec4 sz; \} p;\\n"',
        lambda m: m[1] + GI_UBO + '\n"layout(set = 0, binding = 2) uniform sampler2D zt;\\n"\n"layout(set = 0, binding = 3) uniform sampler2D git;\\n"', "tone block"),
    (GLSL, r'"    if \(p\.c\.x != 0\.0 \|\| p\.c\.y != 0\.0 \|\| p\.c\.z != 0\.0\) \{\\n"', before(GI_APPLY), "tone body"),
    (BACK, r"VK_PASS_COUNT(\s*\}\s*;)", lambda m: "VK_PASS_GI, VK_PASS_COUNT" + m[1], "pass list"),
    (BACK, r"/\* the parked slot's pass UBOs", before(GI_STATE), "state"),
    (BACK, r"(?m)^ +for \(u32 k = 0; k < 4; k\+\+\)\s+vk_pass_record\(ls\[k\]\.rp, ls\[k\]\.fb, ls\[k\]\.pipe, sset\[ls\[k\]\.set\], ow, oh\);\n",
        after(SAVE_DEPTH), "depth save"),
    (BACK, r"if \(!sh && !mt && !hl && !cl\) return 0;",
        lambda m: "if (!sh && !mt && !hl && !cl && !ps3_lightfx_get(PS3_LFX_GI)) return 0;", "tone condition"),
    (BACK, r"(?m)^ +/\* \[menu-e\] sz\.z: the F2 menu's compare line in pixels", before(GI_PREPARE), "GI setup"),
    (BACK, r"(?s) +const float tp\[8\] = \{.*?vk_pass_record\(rp, s_lp\.tone_fb, pipe, s_lp\.set\[VK_PASS_TONE\], di_w, di_h\);",
        lambda m: TONE_TAIL, "tone draw"),
    (BACK, r"if \(s_lp\.tone_fb\) pvkDestroyFramebuffer\(d, s_lp\.tone_fb, NULL\);",
        after("\n        if (s_gi.fb) pvkDestroyFramebuffer(d, s_gi.fb, NULL);\n        vk_destroy_image(&s_gi.img);\n        memset(&s_gi, 0, sizeof s_gi);"), "cleanup"),
    (BACK, r"static int vk_lfx_apply_clarity\(const char\* v\)[^\n]*\n",
        after("static int vk_lfx_apply_gi(const char* v)       { ps3_lightfx_set(PS3_LFX_GI, v); return 1; }\n"), "applier"),
    (BACK, r'ps3_setting_register\("PS3RECOMP_CLARITY", vk_lfx_apply_clarity\);',
        after('\n    ps3_setting_register("PS3RECOMP_GI", vk_lfx_apply_gi);'), "register"),
    (LFX, r"PS3_LFX_COUNT(\s*\n\};)", lambda m: "PS3_LFX_GI,                 /* percent, 0..200 */\n    PS3_LFX_COUNT" + m[1], "setting id"),
    (LFX, r'"PS3RECOMP_CLARITY" \};', lambda m: '"PS3RECOMP_CLARITY", "PS3RECOMP_GI" };', "setting name"),
    (LFX, r"(case PS3_LFX_LIGHT_DITHER:\s*return x != 0;)", lambda m: "case PS3_LFX_GI:            return x < 0 ? 0 : x > 200 ? 200 : x;\n    " + m[1], "setting range"),
    (MENU, r"(?m)^ +\{ const int v = ps3_lightfx_get\(PS3_LFX_SSAO_STRENGTH\);", before(MENU_ROW), "menu slider"),
    (MENU, r'"PS3RECOMP_CLARITY",', after(' "PS3RECOMP_GI",'), "menu census"),
    (OVER, r"5:shadowres,5:shdist,5:soft,5:ao,", after("5:gi,"), "menu order"),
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
            if path == GLSL and "kVkGiFS" in s:
                print("Already applied.")
                return 0
        if path == GLSL and name == "GI shader" and "kVkLfxRtFS" not in text[path]:
            missing.append("the ray traced AO change is not in " + path)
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
        shutil.copy2(path, path + ".before_gi")
        with open(path, "wb") as f:
            f.write(s.encode("utf-8", "surrogateescape"))
        print("changed " + path)
    print("Done. Now build the engine again.")
    return 0

sys.exit(main())
