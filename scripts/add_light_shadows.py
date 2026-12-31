# -*- coding: utf-8 -*-
"""Ray traced shadows for the game's point and spot lights (PS3RECOMP_RT_SHADOWS=1).
Run in the port's folder after add_bounce_light.py. All places are looked for first;
if one is missing, nothing is written."""
import os, re, shutil, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
CLUS = V + "vk_light_cluster.inc"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
MENU = V + "vk_overlay_menu.inc"
OVER = V + "vk_overlay.cpp"

def cstr(code):
    """GLSL lines -> lines of a C string inside a #define."""
    return "".join('"%s\\n" \\\n' % line for line in code.strip("\n").split("\n"))

# 12 steps from the surface towards the light; a step behind the depth buffer (but not far behind) blocks it
FUNC = cstr("""
#ifdef RT_SHADOW
float rt_shadow(vec3 P, vec3 N, vec3 Lp, float range, mat4 inv, float jit) {
    vec3 Lv = Lp - P; float d = length(Lv);
    float len = min(d * 0.8, range * 0.6), dist = length(P);
    vec3 o = P + N * (dist * 0.004), l = Lv / d;
    for (int i = 0; i < 12; i++) {
        float t = (float(i) + jit) / 12.0;
        vec4 r = inv * vec4(o + l * (len * t), 1.0);
        vec3 c = r.xyz / r.w;
        ivec2 q = ivec2(floor(c.xy * p.misc.zw + 0.5));
        if (any(lessThan(q, ivec2(0))) || any(greaterThanEqual(q, textureSize(zt, 0)))) break;
        uint z = uint(clamp(texelFetch(zt, q, 0).x, 0.0, 1.0) * 16777215.0);
        if (z >= 0xFFFFFFu) continue;
        vec2 uv = vec2(q) / p.misc.zw;
        vec4 h = uv.x * p.m[0] + uv.y * p.m[1] + (float(z) / 16777216.0) * p.m[2] + p.m[3];
        float behind = length(o + l * (len * t)) - length(h.xyz / h.w);
        if (behind > dist * 0.004 && behind < dist * 0.05) return t * t * 0.5;
    }
    return 1.0;
}
#endif
""")
SETUP = cstr("""
#ifdef RT_SHADOW
    int traced = 0;
    mat4 inv = inverse(mat4(p.m[0], p.m[1], p.m[2], p.m[3]));
#endif
""")
# at most 8 lights per pixel are traced, only those that add something visible
APPLY = cstr("""
#ifdef RT_SHADOW
        if (traced < 8 && w * max(C.r, max(C.g, C.b)) > 0.01) {
            w *= rt_shadow(P, N, L.pos_type.xyz, L.oacbn.x, inv, ign(gl_FragCoord.xy));
            traced++;
        }
#endif
""")
VARIANTS = r'''static const char kVkLightRtFS[] = VK_LIGHT_GLSL("#define RT_SHADOW 1\n#define LQ(x, n) max(floor((x) + (n) - 0.5), 0.0)\n");
static const char kVkLightRtCullFS[] = VK_LIGHT_GLSL_X("#define RT_SHADOW 1\n#define LQ(x, n) max(floor((x) + (n) - 0.5), 0.0)\n",
                                                      VK_LIGHT_TILE_DECL, VK_LIGHT_LOOP_TILES, VK_LIGHT_CULL, "    } }\n");
'''
MENU_ROW = '''    lrow(mrow_toggle(R, "rtsh", "Ray traced light shadows", ps3_lightfx_get(PS3_LFX_RT_SHADOWS) != 0,
                     [](bool on) { lfx_choose(PS3_LFX_RT_SHADOWS, on ? 1 : 0); }).d("Lamps and powers cast shadows.").c(2).cm(CMP_F3),
         PS3_LFX_RT_SHADOWS, gpu_light);
'''

def after(x): return lambda m: m[0] + x
def before(x): return lambda m: x + m[0]
# file, pattern, replacement(match), name
EDITS = [
    (GLSL, r'(?m)^"layout\(location = 0\) out vec4 o_diff;\\n" \\\n', before(FUNC), "shader function"),
    (GLSL, r'(?m)^"    int n = min\(int\(p\.misc\.y\), 1020\);\\n" \\\n(?=LOOP \\)', after(SETUP), "shader setup"),
    (GLSL, r'(?m)^"        vec3 C = L\.col_inner\.xyz \* p\.misc\.x;\\n" \\\n', after(APPLY), "shader loop"),
    (GLSL, r'(?m)^#define VK_LIGHT_TILE_DECL [^\n]*\n(?:static const char kVkLight(?:Dither)?CullFS\[\][^;]*"    \} \}\\n"\);\n)+',
        after(VARIANTS), "shader variants"),
    (BACK, r"VK_PASS_COUNT(\s*\}\s*;)", lambda m: "VK_PASS_LIGHT_RT, VK_PASS_LIGHT_RT_CULL, VK_PASS_COUNT" + m[1], "pass list"),
    (BACK, r"(?m)^ +/\* \(gpu2\) PS3RECOMP_VK_LIGHT_CULL \(default 1\): the tile pass",
        before('''    /* PS3RECOMP_RT_SHADOWS: the same pass, each light traced against the depth buffer */
    const int rtsh = ps3_lightfx_get(PS3_LFX_RT_SHADOWS) != 0;
    if (rtsh) {
        const VkPipeline pr = vk_pass_pipeline(VK_PASS_LIGHT_RT, kVkLightRtFS, "GPU light (ray traced)", rp, 2);
        if (pr) pipe = pr;
    }
'''), "RT pipeline"),
    (BACK, r"(?m)^ +rp_mask = vk_pass_render_pass\(&s_lp\.rp_mask,",
        before('''        const VkPipeline prc = rtsh ? vk_pass_pipeline(VK_PASS_LIGHT_RT_CULL, kVkLightRtCullFS, "GPU light (ray traced, tiled)", rp, 2)
                                    : VK_NULL_HANDLE;
'''), "RT tiled pipeline"),
    (BACK, r"if \(pc && ptile && pbox\) pipe = pc;",
        lambda m: "if (pc && ptile && pbox && (!rtsh || prc)) pipe = rtsh ? prc : pc;", "pipeline choice"),
    (BACK, r"static int vk_lfx_apply_gi\(const char\* v\)[^\n]*\n",
        after("static int vk_lfx_apply_rtsh(const char* v)     { ps3_lightfx_set(PS3_LFX_RT_SHADOWS, v); return 1; }\n"), "applier"),
    (BACK, r'ps3_setting_register\("PS3RECOMP_GI", vk_lfx_apply_gi\);',
        after('\n    ps3_setting_register("PS3RECOMP_RT_SHADOWS", vk_lfx_apply_rtsh);'), "register"),
    # the clustered compute path has no shadows: with them on, the fragment path above runs
    (CLUS, r"if \(!pc_lsi\(PC_LS_CLUSTER\) \|\|(?= param_bytes < sizeof\(rsx_gpu_light_params\)\) return 0;)", lambda m: "if (ps3_lightfx_get(PS3_LFX_RT_SHADOWS) || !pc_lsi(PC_LS_CLUSTER) ||", "cluster path"),
    (LFX, r"PS3_LFX_COUNT(\s*\n\};)", lambda m: "PS3_LFX_RT_SHADOWS,         /* 0 / 1 */\n    PS3_LFX_COUNT" + m[1], "setting id"),
    (LFX, r'"PS3RECOMP_GI" \};', lambda m: '"PS3RECOMP_GI", "PS3RECOMP_RT_SHADOWS" };', "setting name"),
    (LFX, r"(case PS3_LFX_LIGHT_DITHER:\s*return x != 0;)", lambda m: "case PS3_LFX_RT_SHADOWS:\n    " + m[1], "setting range"),
    (MENU, r'(?m)^ +lrow\(mrow_toggle\(R, "dither",', before(MENU_ROW), "menu toggle"),
    (MENU, r'"PS3RECOMP_GI",', after(' "PS3RECOMP_RT_SHADOWS",'), "menu census"),
    (OVER, r"5:gi,", after("5:rtsh,"), "menu order"),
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
            if path == GLSL and "kVkLightRtFS" in s:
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
        shutil.copy2(path, path + ".before_rtsh")
        with open(path, "wb") as f:
            f.write(s.encode("utf-8", "surrogateescape"))
        print("changed " + path)
    print("Done. Now build the engine again.")
    return 0

sys.exit(main())
