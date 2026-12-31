@echo off
cd /d "%~dp0.."
set "OURS=work\engine-rt\Infamous2Recomp.exe"
set "GAME=work\port\build\Infamous2Recomp.exe"
if not exist "%OURS%" goto nobuild
if not exist "%GAME%" goto nosetup
rem an exe without our setting name is the stock one: keep a copy of it
findstr /m "PS3RECOMP_GI_RAYS" "%GAME%" >nul || copy /y "%GAME%" "%GAME%.stock" >nul
copy /y "%OURS%" "%GAME%" >nul
if errorlevel 1 goto locked
call "Play inFAMOUS 2.cmd"
goto :eof
:nobuild
echo ERROR: run 2_build.bat first.
goto end
:nosetup
echo ERROR: the game is not set up yet. Run Setup.cmd first.
goto end
:locked
echo ERROR: could not replace the exe. Close the game and try again.
:end
pause
