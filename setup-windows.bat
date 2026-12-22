@echo off
rem  PrivAI Guard for Windows 10 and 11. Double-click this file.
rem
rem  The first time it installs what is missing, downloads the project if this
rem  file is not already inside it, and prepares it. Then it starts PrivAI with
rem  debugging on. Later it only starts PrivAI. Your data is always kept.
rem
rem    setup-windows.bat                  set up if needed, then start
rem    setup-windows.bat --repair         install everything again, then start
rem    setup-windows.bat --setup-only     set up, but do not start
rem    setup-windows.bat --port 8090      use another port
rem    setup-windows.bat --no-pause       do not wait for a key at the end
rem
rem  Logs: privai-setup.log next to this file, privai-app.log in the project.

setlocal EnableExtensions DisableDelayedExpansion
rem  Some computers have a damaged PATH. These folders are always needed.
set "PATH=%PATH%;%SystemRoot%\System32;%SystemRoot%\System32\WindowsPowerShell\v1.0"
if "%~1"=="--worker" goto worker

set "HERE=%~dp0"
set "HERE=%HERE:~0,-1%"
set "LOG=%HERE%\privai-setup.log"
set "REPAIR="
set "SETUP_ONLY="
set "NO_PAUSE="
set "PORT=8080"
set "CODE=1"

:args
if "%~1"=="" goto args_done
if /i "%~1"=="--repair" set "REPAIR=1" & shift & goto args
if /i "%~1"=="--setup-only" set "SETUP_ONLY=1" & shift & goto args
if /i "%~1"=="--no-pause" set "NO_PAUSE=1" & shift & goto args
if /i "%~1"=="--port" set "PORT=%~2" & shift & shift & goto args
echo Unknown option: %1
echo The options are: --repair  --setup-only  --port NUMBER  --no-pause
exit /b 2
:args_done
set "DIGITS="
for /f "tokens=1* delims=0123456789" %%a in ("x%PORT%y") do if "%%a%%b"=="xy" if not "%%b"=="" set "DIGITS=1"
if not defined DIGITS echo --port needs a number, such as 8090.& exit /b 2

title PrivAI Guard
echo.
echo   PrivAI Guard for Windows
echo   ------------------------

rem  Situations in which the setup could never work
if "%HERE:~0,2%"=="\\" (
  echo.
  echo This folder is on a network drive. Copy the file to a folder on this computer, such as C:\PrivAI, and start it there.
  goto finish
)
if not "%HERE:\AppData\Local\Temp\=%"=="%HERE%" (
  echo.
  echo This file was opened from inside a ZIP file. Right-click the ZIP, choose "Extract All", and start the file from the new folder.
  goto finish
)
powershell -NoProfile -Command "exit 0" >nul 2>&1
if errorlevel 1 (
  echo.
  echo PowerShell was not found. It is part of Windows 10 and 11. PrivAI cannot be set up without it.
  goto finish
)
rem  (the redirection comes first: "echo 1>file" would write nothing)
2>nul >"%LOG%" echo PrivAI setup
if not exist "%LOG%" (
  echo.
  echo Windows does not allow writing in this folder:
  echo   "%HERE%"
  echo Move the file to a folder of your own, such as Documents\PrivAI, and start it there.
  goto finish
)

rem  Inside the project, or on its own?
set "ROOT=%HERE%"
if not exist "%HERE%\privai.py" set "ROOT=%HERE%\PrivAI"
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
set "READY="
if exist "%ROOT%\.venv\run" if exist "%PYTHON%" if exist "%ROOT%\frontend\dist\.stamp" set "READY=1"
if defined REPAIR set "READY="

echo.
if defined READY echo Step 1 of 2: checking that everything is up to date
if not defined READY echo Step 1 of 2: setting up. The first time this takes several minutes.
if not defined READY echo Windows may ask for permission to install Git and Tesseract.
echo.

rem  The worker does the step. Its messages go to the screen and to the log.
set "SELF=%~f0"
powershell -NoProfile -Command "$q=[char]34; $w=[IO.File]::AppendText($env:LOG); $w.AutoFlush=$true; & $env:ComSpec /d /c call ($q+'%%SELF%%'+$q) --worker | ForEach-Object { if($_ -notmatch '^\s*[-\\|/]?\s*$|[\u2588\u2592]'){ Write-Host $_; $w.WriteLine($_) } }; $c=$LASTEXITCODE; $w.Close(); exit $c"
set "CODE=%errorlevel%"
if not "%CODE%"=="0" (
  set "FAILED=The setup"
  goto failed
)
if not exist "%PYTHON%" (
  set "CODE=1"
  set "FAILED=The setup"
  goto failed
)
echo.
echo The setup is complete.
if defined SETUP_ONLY goto finish

rem  Already running? Two copies must not use the same data.
powershell -NoProfile -Command "[Net.WebRequest]::DefaultWebProxy=$null; try{ $r=Invoke-RestMethod -TimeoutSec 3 -Uri ('http://127.0.0.1:'+$env:PORT+'/api/v1/auth/config'); if($r.edition){exit 10} }catch{}; exit 0"
if "%errorlevel%"=="10" (
  echo.
  echo PrivAI is already running. Opening http://localhost:%PORT%
  start "" "http://localhost:%PORT%"
  set "CODE=0"
  goto finish
)
rem  The first port that no other program uses, and that Windows lets us use
set "FREE="
for /f %%p in ('powershell -NoProfile -Command "$used=@([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port); $first=[int]$env:PORT; foreach($p in $first..($first+20)){ if($used -contains $p){continue}; try{ $l=New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback,$p); $l.Start(); $l.Stop(); $p; break }catch{} }"') do set "FREE=%%p"
if not defined FREE set "FREE=%PORT%"
if not "%FREE%"=="%PORT%" echo Port %PORT% is used by another program. Using %FREE%.
set "PORT=%FREE%"

echo.
echo Step 2 of 2: starting PrivAI. Your browser opens when it is ready.
echo Keep this window open. Press Ctrl+C or close the window to stop.
echo.
set "LOG=%ROOT%\privai-app.log"
if exist "%LOG%" del "%LOG%"
"%PYTHON%" "%ROOT%\privai.py" --debug --port %PORT%
set "CODE=%errorlevel%"
if "%CODE%"=="0" goto finish
set "FAILED=PrivAI"
goto failed


rem  ---------------------------------------------------------------- worker --
:worker
echo %DATE% %TIME%
powershell -NoProfile -Command "$o=[Environment]::OSVersion.Version; 'Windows '+$o+', 64-bit: '+[Environment]::Is64BitOperatingSystem+', PowerShell '+$PSVersionTable.PSVersion" 2>&1
powershell -NoProfile -Command "$g=[math]::Round((New-Object IO.DriveInfo([IO.Path]::GetPathRoot($env:HERE))).AvailableFreeSpace/1GB,1); 'Free disk space: '+$g+' GB'; if($g -lt 3){'WARNING: the setup needs about 3 GB. It may stop because the disk is full.'}" 2>&1
echo Folder: "%ROOT%"
powershell -NoProfile -Command "foreach($t in 'git','python','node','npm','winget'){ $c=Get-Command $t -ErrorAction SilentlyContinue | Select-Object -First 1; if($c){ $t+': '+$c.Source }else{ $t+': not installed' } }" 2>&1
echo.
set "RESULT=1"
if defined REPAIR if exist "%ROOT%\privai.py" (
  echo Removing the installed packages. Your data stays.
  for %%d in (.venv frontend\node_modules frontend\dist) do if exist "%ROOT%\%%d" rmdir /s /q "%ROOT%\%%d" 2>&1
)
if defined READY goto worker_quick
set "INSTALLER=%HERE%\install.ps1"
if exist "%HERE%\privai.py" goto worker_install
rem  This file is on its own: fetch the installer, which fetches the project
set "INSTALLER=%TEMP%\privai-install-%RANDOM%.ps1"
set "FETCHED=%INSTALLER%"
echo Downloading the installer
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor 3072; Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/abuwalid1998/PrivAI/main/install.ps1' -OutFile $env:INSTALLER" 2>&1
if not exist "%INSTALLER%" echo The installer could not be downloaded.& goto worker_end
powershell -NoProfile -ExecutionPolicy Bypass -File "%INSTALLER%" -Dir "%ROOT%" 2>&1
set "RESULT=%errorlevel%"
del "%FETCHED%"
goto worker_end
:worker_install
powershell -NoProfile -ExecutionPolicy Bypass -File "%INSTALLER%" 2>&1
set "RESULT=%errorlevel%"
goto worker_end
:worker_quick
"%PYTHON%" "%ROOT%\privai.py" --prepare 2>&1
set "RESULT=%errorlevel%"
:worker_end
rem  not "exit /b": this is its own process, and its exit code is the result
exit %RESULT%


rem  ---------------------------------------------------------------- errors --
:failed
echo.
echo ==================================================================
echo   %FAILED% stopped because of an error (code %CODE%).
echo ==================================================================
rem  The table below lists known errors: a pattern, then what to do about it
powershell -NoProfile -Command "$log=''; if(Test-Path -LiteralPath $env:LOG){ $log=[IO.File]::ReadAllText($env:LOG) }; $known=$false; foreach($line in [IO.File]::ReadAllLines($env:SELF)){ if(-not $line.StartsWith('::tip ')){continue}; $pattern,$text=$line.Substring(6) -split ' => ',2; if($log -match $pattern){ $known=$true; Write-Host ''; Write-Host ('  What to do: '+$text) } }; if(-not $known){ Write-Host ''; Write-Host '  This error is not a common one. Read the lines below.'; Write-Host '  A repair often helps: setup-windows.bat --repair' }"
echo.
powershell -NoProfile -Command "if(Test-Path -LiteralPath $env:LOG){ $all=@(Get-Content -LiteralPath $env:LOG -Encoding UTF8); $bad=@($all | Where-Object { $_ -cmatch '[A-Za-z]Error\b|\b[Ee]rror\b|ERROR|\b[Ff]atal\b|xception:|\b[Ff]ailed\b|NOT WORKING|No module named|did not work|is needed' } | Select-Object -Last 6); if($bad){ 'Lines that name an error:'; ''; $bad | ForEach-Object { '  > '+$_ }; '' }; 'The last lines of the log:'; ''; $all | Select-Object -Last 12 | ForEach-Object { '  | '+$_ } }"
echo.
echo The full log: "%LOG%"
echo It can contain your Windows user name and folder names. Look through it before you send it to anyone.
goto finish

::tip could not be resolved|Could not resolve host|No such host|getaddrinfo|\bENOTFOUND|\bETIMEDOUT|\bECONNRESET|\bECONNREFUSED|connection refused|installer could not be downloaded|Unable to connect to the remote server|NewConnectionError|timed out|error sending request => The internet connection failed. Check it, then start this file again.
::tip CERTIFICATE_VERIFY_FAILED|SSL certificate problem|self.signed certificate|UNABLE_TO_GET_ISSUER|UNABLE_TO_VERIFY|Could not establish trust|SSL connection could not be established|UnknownIssuer => A company network or an antivirus program replaces secure connections. Try another network, or ask your IT team to allow github.com, pypi.org, npmjs.org and nodejs.org.
::tip No space left|not enough space|\bENOSPC|disk is full => The disk is full. Free about 3 GB, then start this file again.
::tip Long Path support|WinError 206|Filename too long|path is too long => The folder name is too long for Windows. Move the folder to a short path such as C:\PrivAI.
::tip WinError (5|32)\b|Access is denied|Access to the path|PermissionError|\bEPERM|\bEBUSY => Another program is using the files. Close other PrivAI windows. If the folder is in OneDrive, or an antivirus program checks it, move it to C:\PrivAI.
::tip DLL load failed|VCRUNTIME|MSVCP140 => A Microsoft component is missing. Install https://aka.ms/vs/17/release/vc_redist.x64.exe and start this file again.
::tip blocked by (group policy|your organization|your administrator)|language mode|running scripts is disabled => The rules of your organization block the setup. Ask your IT team.
::tip does not match its checksum => A download was damaged, so it was not used. Start this file again.
::tip Git is needed => Install Git from https://git-scm.com/download/win and start this file again.
::tip Not possible to fast-forward|would be overwritten by merge|already exists and is not PrivAI => The PrivAI folder has other files or your own changes in it. Rename that folder and start this file again. To keep your data, copy its data folder into the new one.
::tip (WinError|Errno) 100(48|13)\b|address already in use => The port is blocked or in use. Start this file with another one: setup-windows.bat --port 8090
::tip No module named|ModuleNotFoundError|No pip => The installed packages are incomplete. Run: setup-windows.bat --repair

:finish
echo.
if not defined NO_PAUSE pause
exit /b %CODE%
