@echo off
cd /d "%~dp0.."
if not exist "tools\rebuild_win.py" goto nofolder
findstr /m "PS3_LFX_GI_RAYS" "engine\include\ps3emu\ps3_lightfx.h" >nul || goto nopatch
if exist "%~dp0deps_ok.txt" goto build
echo First run: downloads build tools, several GB.
echo By continuing you accept the Microsoft license for the MSVC build tools.
echo Close this window to cancel.
pause
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\fetch_tools.ps1" -AcceptMsvcLicense
if errorlevel 1 goto failed
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\fetch_deps.ps1"
if errorlevel 1 goto failed
python -I "tools\build_deps.py"
if errorlevel 1 goto failed
echo ok> "%~dp0deps_ok.txt"
:build
set "PORT_ENGINE_BUILD=%CD%\work\engine-rt"
python -I "tools\rebuild_win.py" --only port,engine
if errorlevel 1 goto failed
findstr /m "PS3RECOMP_GI_RAYS" "work\engine-rt\Infamous2Recomp.exe" >nul || goto failed
echo OK: built. Now run 3_run.bat
goto end
:nofolder
echo ERROR: put the RT_MOD folder inside the game folder.
goto end
:nopatch
echo ERROR: run 1_apply_patch.bat first.
goto end
:failed
echo ERROR: build failed. See work\logs\compile-engine-rt.log
echo If tools are missing, delete RT_MOD\deps_ok.txt and run again.
:end
pause
