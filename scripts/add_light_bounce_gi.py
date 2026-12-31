# -*- coding: utf-8 -*-
"""One bounce of the game's own point and spot lights (PS3RECOMP_LIGHT_BOUNCE=0..200):
nearby surfaces lit by a lamp light their neighbours. Run in the port's folder after
add_light_shadows.py. All places are looked for first; else nothing is written."""
import os, re, shutil, sys

V = "engine/libs/video/"
GLSL = V + "vulkan/rsx_vk_passes_glsl.h"
BACK = V + "rsx_vulkan_backend.c"
CLUS = V + "vk_light_cluster.inc"
LFX = "engine/include/ps3emu/ps3_lightfx.h"
MENU = V + "vk_overlay_menu.inc"
OVER = V + "vk_overlay.cpp"

def cstr(code):
    return "".join('"%s\\n" \\\n' % line for line in code.strip("\n").split("\n"))

# the settings travel in the last light slot: l[1019].pos_type = (shadows, bounce strength)
# 12 points around the pixel, rebuilt from depth and normals, shared by all lights
SAMPLES = cstr("""
    float bg = p.l[1019].pos_type.y;
    vec3 bP[12]; vec3 bN[12]; int ns = 0;
    float r0 = max(length(P) * 0.08, 1e-4);
    if (bg > 0.0) {
        float rot = float((px.x & 3u) * 4u + (px.y & 3u)) * 0.3927;
        ivec2 zs = textureSize(zt, 0);
        for (int i = 0; i < 12; i++) {
            float a = float(i) * 2.3999632 + rot, rr = sqrt((float(i) + 0.5) / 12.0) * 0.14 * float(zs.y);
            ivec2 q = ivec2(px) + ivec2(floor(vec2(cos(a), sin(a)) * rr + 0.5));
            if (any(lessThan(q, ivec2(0))) || any(greaterThanEqual(q, zs))) continue;
            uint z = uint(clamp(texelFetch(zt, q, 0).x, 0.0, 1.0) * 16777215.0);
            if (z >= 0xFFFFFFu) continue;
            vec2 uv = vec2(q) / p.misc.zw;
            vec4 g = uv.x * p.m[0] + uv.y * p.m[1] + (float(z) / 16777216.0) * p.m[2] + p.m[3];
            bP[ns] = g.xyz / g.w;
            if (distance(bP[ns], P) > r0 * 6.0) continue;
            bN[ns] = normalize(floor(texelFetch(nt, q, 0).rgb * 255.0 + 0.5) * (2.0 / 255.0) - 1.0);
            ns++;
        }
    }
""")
# what each point receives from this light, passed on by the form factor between point and pixel
BOUNCE = cstr("""
#ifdef RT_SHADOW
        if (ns > 0 && L.oacbn.x > L.col_inner.w) {
            float sum = 0.0;
            for (int j = 0; j < ns; j++) {
                vec3 Ls = L.pos_type.xyz - bP[j]; float ds = length(Ls); vec3 ls = Ls / ds;
                float e = clamp((L.oacbn.x - ds) / (L.oacbn.x - L.col_inner.w), 0.0, 1.0); e *= e;
                if (L.pos_type.w > 1.5) {
                    float c = clamp((dot(-ls, L.dir.xyz) - L.oacbn.z) * -L.oacbn.y, 0.0, 1.0);
                    e *= c * c * (ds > L.oacbn.w ? 1.0 : 0.0);
                }
                vec3 to = bP[j] - P; float r2 = dot(to, to); vec3 wd = to / sqrt(r2 + 1e-12);
                sum += e * max(dot(bN[j], ls), 0.0) * max(dot(N, wd), 0.0) * max(dot(bN[j], -wd), 0.0) * (r0 * r0) / (r2 + r0 * r0);
            }
            float fade = clamp((L.oacbn.x - d) / (L.oacbn.x * 0.25), 0.0, 1.0);
            acc += L.col_inner.xyz * p.misc.x * (sum / 12.0) * fade * bg * 8.0;
        }
#endif
""")
FLAGS = '''    /* PS3RECOMP_RT_SHADOWS / _LIGHT_BOUNCE: the two settings, in the last light slot */
    if (rtsh && cap >= offsetof(rsx_gpu_light_params, light) + 1020u * sizeof(((rsx_gpu_light_params*)0)->light[0])) {
        rsx_gpu_light_params* gp = (rsx_gpu_light_params*)lubo->ptr;
        float* f = (float*)&gp->light[1019];
        if (gp->count > 1019.0f) gp->count = 1019.0f;
        f[0] = ps3_lightfx_get(PS3_LFX_RT_SHADOWS) ? 1.0f : 0.0f;
        f[1] = (float)ps3_lightfx_get(PS3_LFX_LIGHT_BOUNCE) / 100.0f;
    }
'''
MENU_ROW = '''    { const int v = ps3_lightfx_get(PS3_LFX_LIGHT_BOUNCE);
      lrow(mrow_slider(R, "lbounce", "Light source bounce", (float)v, 0.0f, 200.0f, 5.0f, v ? sfmt("%d%%", v) : std::string("Off"), [](float x) { lfx_choose(PS3_LFX_LIGHT_BOUNCE, (int)x); })
           .d("Light from lamps and powers reflects off nearby surfaces.").c(2).cm(CMP_F3), PS3_LFX_LIGHT_BOUNCE, gpu_light); }
'''

def after(x): return lambda m: m[0] + x
def before(x): return lambda m: x + m[0]
EDITS = [
    (GLSL, r'(?m)^"    mat4 inv = inverse\(mat4\(p\.m\[0\], p\.m\[1\], p\.m\[2\], p\.m\[3\]\)\);\\n" \\\n', after(SAMPLES), "shader samples"),
    (GLSL, r'(?m)^"        float w = att \* ndl;\\n" \\\n', before(BOUNCE), "shader bounce"),
    (GLSL, r'if \(traced < 8 && ', lambda m: "if (p.l[1019].pos_type.x > 0.5 && traced < 8 && ", "shadow switch"),
    (BACK, r"const int rtsh = ps3_lightfx_get\(PS3_LFX_RT_SHADOWS\) != 0;",
        lambda m: "const int rtsh = ps3_lightfx_get(PS3_LFX_RT_SHADOWS) != 0 || ps3_lightfx_get(PS3_LFX_LIGHT_BOUNCE) != 0;", "pipeline choice"),
    (BACK, r"(?m)^ +/\* \(gpu2\) the 4x4 boxes", before(FLAGS), "shader settings"),
    (CLUS, r"ps3_lightfx_get\(PS3_LFX_RT_SHADOWS\) \|\| ", after("ps3_lightfx_get(PS3_LFX_LIGHT_BOUNCE) || "), "cluster path"),
    (BACK, r"static int vk_lfx_apply_rtsh\(const char\* v\)[^\n]*\n",
        after("static int vk_lfx_apply_lbounce(const char* v)  { ps3_lightfx_set(PS3_LFX_LIGHT_BOUNCE, v); return 1; }\n"), "applier"),
    (BACK, r'ps3_setting_register\("PS3RECOMP_RT_SHADOWS", vk_lfx_apply_rtsh\);',
        after('\n    ps3_setting_register("PS3RECOMP_LIGHT_BOUNCE", vk_lfx_apply_lbounce);'), "register"),
    (LFX, r"PS3_LFX_COUNT(\s*\n\};)", lambda m: "PS3_LFX_LIGHT_BOUNCE,       /* percent, 0..200 */\n    PS3_LFX_COUNT" + m[1], "setting id"),
    (LFX, r'("PS3RECOMP_(?:RT_SHADOWS|CINEMA)") \};', lambda m: m[1] + ', "PS3RECOMP_LIGHT_BOUNCE" };', "setting name"),
    (LFX, r"(case PS3_LFX_LIGHT_DITHER:\s*return x != 0;)", lambda m: "case PS3_LFX_LIGHT_BOUNCE:  return x < 0 ? 0 : x > 200 ? 200 : x;\n    " + m[1], "setting range"),
    (MENU, r'(?m)^ +lrow\(mrow_toggle\(R, "rtsh",', before(MENU_ROW), "menu slider"),
    (MENU, r'"PS3RECOMP_RT_SHADOWS",', after(' "PS3RECOMP_LIGHT_BOUNCE",'), "menu census"),
    (OVER, r"5:rtsh,", after("5:lbounce,"), "menu order"),
]

def main():
    if os.path.isfile(GLSL):
        with open(GLSL, "rb") as f:
            g = f.read()
        if b"kVkLightRtFS" not in g:
            print("NOTHING CHANGED. Run add_light_shadows.py first.")
            return 1
        if b"p.l[1019]" in g:
            print("Already applied.")
            return 0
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
        shutil.copy2(path, path + ".before_lbounce")
        with open(path, "wb") as f:
            f.write(s.encode("utf-8", "surrogateescape"))
        print("changed " + path)
    print("Done. Now build the engine again.")
    return 0

sys.exit(main())
