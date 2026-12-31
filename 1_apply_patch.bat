@echo off
cd /d "%~dp0.."
if not exist "engine\libs\video\rsx_vulkan_backend.c" goto nofolder
findstr /m "PS3_LFX_GI_RAYS" "engine\include\ps3emu\ps3_lightfx.h" >nul && goto already
git apply --check --ignore-whitespace "%~dp0lighting-final.patch" 2>nul
if errorlevel 1 goto fallback
git apply --ignore-whitespace "%~dp0lighting-final.patch"
if errorlevel 1 goto failed
findstr /m "PS3_LFX_GI_RAYS" "engine\include\ps3emu\ps3_lightfx.h" >nul || goto fallback
echo OK: patch applied. Now run 2_build.bat
goto end
:fallback
echo The patch does not fit these sources, trying the step scripts...
python "%~dp0scripts\apply_all.py"
if errorlevel 1 goto failed
echo OK. Now run 2_build.bat
goto end
:already
echo The changes are already there. Run 2_build.bat
goto end
:nofolder
echo ERROR: put the RT_MOD folder inside the game folder, next to the "engine" folder.
goto end
:failed
echo ERROR: not applied. Copy the text above and send it to Claude.
:end
pause
