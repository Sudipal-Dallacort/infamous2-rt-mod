# Fallback when the patch does not fit: the step scripts, which search for short anchors.
# They run on a copy; the real files change only if every step succeeds.
import os, shutil, subprocess, sys, tempfile
STEPS = ("raytraced_ao add_bounce_light tune_bounce_light add_light_shadows add_cinematic_light add_light_bounce_gi "
         "fix_light_spill add_sky_light fix_hud_boxes fix_bounce_overexposure fix_white_only fix_bounce_limit "
         "upgrade_bounce_spread upgrade_hudless_rays").split()
FILES = ["engine/include/ps3emu/ps3_lightfx.h"] + ["engine/libs/video/" + n for n in (
         "rsx_vulkan_backend.c", "vk_light_cluster.inc", "vk_overlay.cpp", "vk_overlay_menu.inc",
         "vk_upscale.inc", "vulkan/rsx_vk_passes_glsl.h")]
here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp()
for f in FILES:
    if not os.path.isfile(f):
        sys.exit("NOTHING CHANGED. Missing file: " + f)
    os.makedirs(os.path.join(tmp, os.path.dirname(f)), exist_ok=True)
    shutil.copy2(f, os.path.join(tmp, f))
for s in STEPS:
    print("--- " + s, flush=True)
    if subprocess.call([sys.executable, os.path.join(here, s + ".py")], cwd=tmp):
        sys.exit("NOTHING CHANGED in your sources. Step failed: " + s)
for f in FILES:
    shutil.copy2(f, f + ".before_rt")
    shutil.copy2(os.path.join(tmp, f), f)
shutil.rmtree(tmp, ignore_errors=True)
print("Applied with the step scripts.")
