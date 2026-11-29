@echo off
setlocal
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (
  echo Visual Studio Installer vswhere.exe was not found. 1>&2
  exit /b 2
)
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSROOT=%%i"
if not defined VSROOT (
  echo No Visual C++ build tools installation was found. 1>&2
  exit /b 2
)
call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" || exit /b 1
cmake -S "%~dp0." -B "%~dp0..\..\..\build\orbit-oracle-msvc" -G "NMake Makefiles" -DRINGS_SOURCE_ROOT=F:\GitHub\3rdParty\Mutable-Instruments-Eurorack || exit /b 1
cmake --build "%~dp0..\..\..\build\orbit-oracle-msvc" --config Release || exit /b 1
