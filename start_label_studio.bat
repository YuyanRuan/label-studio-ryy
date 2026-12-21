@echo off
REM ====================================================================
REM  Start Label Studio 1.23 with local image serving enabled.
REM  Double-click this file. Close the old Label Studio first (Ctrl+C in its window).
REM
REM  Moving to another machine: edit the SETTINGS block below.
REM    DATA_ROOT      - folder that contains 00_artifacts\pooled_patches\...
REM                     Every image to be labeled must be under this folder.
REM    CONDA_ACTIVATE - leave empty: Anaconda/Miniconda in the default location is
REM                     found automatically, and plain "pip install" needs nothing.
REM                     Otherwise set it to your ...\Scripts\activate.bat
REM    CONDA_ENV      - conda environment that has label-studio installed (default base),
REM                     e.g. labelstudio if you made one with "conda create -n labelstudio".
REM
REM  Why not .env: Label Studio 1.23 computes the LOCAL_FILES_* settings BEFORE it
REM  reads .env, so these two variables only work when set before startup.
REM ====================================================================

REM ---------- SETTINGS ----------
set DATA_ROOT=E:\codex_data
set CONDA_ACTIVATE=
set CONDA_ENV=base
REM ------------------------------

REM Look for Anaconda / Miniconda in the usual install locations (later lines win).
if "%CONDA_ACTIVATE%"=="" (
  for %%D in ("%ProgramData%\miniconda3" "%ProgramData%\anaconda3" "%USERPROFILE%\miniconda3" "%LOCALAPPDATA%\miniconda3" "%USERPROFILE%\anaconda3" "%LOCALAPPDATA%\anaconda3") do (
    if exist "%%~D\Scripts\activate.bat" set "CONDA_ACTIVATE=%%~D\Scripts\activate.bat"
  )
)
if not "%CONDA_ACTIVATE%"=="" call "%CONDA_ACTIVATE%" %CONDA_ENV%

if not exist "%DATA_ROOT%\" (
  echo [ERROR] DATA_ROOT does not exist: %DATA_ROOT%
  echo         Open this .bat in Notepad and fix DATA_ROOT in the SETTINGS block.
  pause
  exit /b 1
)

REM Prefer the label-studio command; if pip put it in a Scripts folder that is not
REM on PATH ("'label-studio' is not recognized"), run the same entry point via python -m.
set LS_CMD=
where label-studio >nul 2>nul && set "LS_CMD=label-studio"
if not defined LS_CMD (
  python -c "import label_studio.server" >nul 2>nul && set "LS_CMD=python -m label_studio.server"
)
if not defined LS_CMD (
  echo [ERROR] Label Studio not found. Needs Python 3.10 or newer. Install it first:
  echo         pip install label-studio==1.23.0
  echo         If it is in a conda env, set CONDA_ACTIVATE in the SETTINGS block.
  pause
  exit /b 1
)

set LABEL_STUDIO_LOCAL_FILES_SERVING_ENABLED=true
set LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT=%DATA_ROOT%

echo Local images root: %DATA_ROOT%
echo Starting with: %LS_CMD% start
%LS_CMD% start
pause
