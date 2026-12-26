@echo off
rem ==========================================================================
rem  Builds the plugin and runs the tests that need no game files.
rem
rem    test.cmd <SDK folder of the Civ6DllLoader 1.5.5 release>
rem
rem  1. tests\test_dll.cpp    how the plugin writes files, with a stand-in for
rem                           the loader; writes only below out\test
rem  2. tests\test_viewer.py  every table of the page = parse_blog.py
rem                           (Python 3.12+, Edge or Chrome)
rem  3. tests\test_drop.py    dragging files onto the page (needs the Python
rem                           package playwright; skipped without it)
rem ==========================================================================
setlocal EnableExtensions
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "T=%ROOT%\out\test"
set "SDK=%~1"
if not defined SDK set "SDK=%CIV6DLLLOADER_SDK%"
if not defined SDK (echo [test] usage: test.cmd ^<SDK folder of Civ6DllLoader 1.5.5^> & exit /b 1)
for %%I in ("%SDK%\.") do set "SDK=%%~fI"
call "%ROOT%\build.cmd" "%SDK%" || exit /b 1

where cl >nul 2>nul && goto :have_cl
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul 2>nul
:have_cl
if exist "%T%" rmdir /s /q "%T%"
mkdir "%T%\docs"
cl /nologo /std:c++17 /O1 /W4 /WX /EHsc /MT /utf-8 /DWIN32_LEAN_AND_MEAN /DGDR_TEST /I"%SDK%" /Fo"%T%\\" /Fe"%T%\test_dll.exe" "%ROOT%\tests\test_dll.cpp" "%ROOT%\out\obj\viewer.res" shell32.lib ole32.lib || exit /b 1
for %%F in ("%ROOT%\viewer\*.html") do "%T%\test_dll.exe" "%T%\docs" "%%F" "%ROOT%\out\bin\GameDataRecorder.dll" || exit /b 1

set PYTHONUTF8=1
python "%ROOT%\tests\test_viewer.py" || exit /b 1
python -c "import playwright" 2>nul || (echo SKIP  drag and drop: the Python package playwright is not installed & goto :done)
python "%ROOT%\tests\test_drop.py" || exit /b 1
:done
echo [test] all tests passed
exit /b 0
