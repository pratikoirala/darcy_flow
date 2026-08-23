@echo off
REM ============================================================================
REM  GEN-3 MOVING-FRONT WICKING DRIVER  -  solve, then post, then Python
REM
REM  Same shape as run_case.bat: solve and post are separate MAPDL sessions, so
REM  a post-processing mistake never costs you the solve.
REM
REM  USAGE (from a cmd prompt in the folder holding the .inp files):
REM
REM      run_wickG3.bat  <RUNID>  [cores]
REM
REM  EXAMPLES:
REM      run_wickG3.bat 1            smoke or production, 2 cores
REM      run_wickG3.bat 2 4          second case, 4 cores
REM
REM  RUNID must match run_id in wicking_g3_solve.inp AND id_want in
REM  wicking_g3_post.inp. The jobname is wickG3_<RUNID> so .err/.out/.rth/.db
REM  all agree with what the decks write.
REM
REM  ---------------------------------------------------------------------------
REM  BEFORE THE FIRST RUN: leave smoke = 1 in wicking_g3_solve.inp.
REM  That is 1 line / 6 stations / 1,440 elements and takes minutes. Confirm the
REM  two COUNT DELTA lines are 0, then set smoke = 0 for the 4-line production
REM  run (34,560 elements, ~99 load steps).
REM  ---------------------------------------------------------------------------
REM
REM  Disk is NOT a concern here the way it is for the thermal deck. OUTRES is
REM  restricted to one nodal set per load step, so the .rth is a few hundred MB,
REM  not 10-20 GB. No per-case folder needed.
REM ============================================================================

REM --- edit once: path to your MAPDL executable -------------------------------
set "ANSEXE=C:\Program Files\ANSYS Inc\v251\ansys\bin\winx64\ANSYS251.exe"

REM --- optional: python for the figures. Leave blank to skip that step. -------
set "PYEXE=python"

REM --- arguments, with defaults ----------------------------------------------
set "RUNID=%~1"
set "NPROC=%~2"
if "%RUNID%"=="" set "RUNID=1"
if "%NPROC%"=="" set "NPROC=2"

set "SOLVEINP=wicking_g3_solve.inp"
set "POSTINP=wicking_g3_post.inp"
set "WORKDIR=%CD%"
set "JOB=wickG3_%RUNID%"

if not exist "%ANSEXE%"   echo *** MAPDL NOT FOUND: %ANSEXE% *** & pause & exit /b 1
if not exist "%SOLVEINP%" echo *** MISSING: %SOLVEINP% ***       & pause & exit /b 1
if not exist "%POSTINP%"  echo *** MISSING: %POSTINP% ***        & pause & exit /b 1

echo.
echo ============================================================
echo  GEN-3 WICKING   case %RUNID%   job = %JOB%   cores = %NPROC%
echo  folder : %WORKDIR%
echo  started %date% %time%
echo ============================================================

"%ANSEXE%" -b -np %NPROC% -j %JOB% -dir "%WORKDIR%" -i "%SOLVEINP%" -o %JOB%_solve.out

if errorlevel 1 (
    echo.
    echo *** SOLVE RETURNED A NON-ZERO EXIT CODE ***
    echo *** Check %JOB%_solve.out and %JOB%.err before continuing. ***
    pause
    exit /b 1
)

echo.
echo  solve finished %date% %time%
echo.
echo  ---- PRE-FLIGHT CHECKS (read these before trusting anything) ----
findstr /C:"SMOKE TEST ACTIVE" /C:"MESH:" /C:"COUNT DELTA" /C:"FATAL" /C:"WARNING" /C:"capillary fill time" /C:"time to write one line" /C:"SOLVE COMPLETE" %JOB%_solve.out

echo.
echo  BOTH "COUNT DELTA" lines above MUST read 0.
echo  A non-zero NODE COUNT DELTA means the strip/ink interfaces did not merge:
echo  the strips are hydraulically isolated, no lateral wicking is possible,
echo  and penL/penR will sit at zero for the whole run with no other symptom.
echo.

REM --- convergence trouble is the other thing worth catching early -----------
echo  ---- solver complaints (empty is good) ----
findstr /C:"*** ERROR" /C:"not converge" /C:"BISECT" %JOB%_solve.out | findstr /V /C:"BISECTION"
if exist %JOB%.err (
    echo  ---- %JOB%.err tail ----
    findstr /C:"ERROR" /C:"WARNING" %JOB%.err
)

echo.
echo ============================================================
echo  POST    job = %JOB%
echo ============================================================
"%ANSEXE%" -b -np 1 -j %JOB% -dir "%WORKDIR%" -i "%POSTINP%" -o %JOB%_post.out

if errorlevel 1 (
    echo.
    echo *** POST RETURNED A NON-ZERO EXIT CODE - check %JOB%_post.out ***
    echo *** The solve is safe. Fix the post deck and rerun ONLY this step: ***
    echo ***   "%ANSEXE%" -b -np 1 -j %JOB% -dir "%WORKDIR%" -i %POSTINP% -o %JOB%_post.out ***
    pause
    exit /b 1
)

echo.
echo  ---- post-processing report ----
findstr /C:"RESULT SETS" /C:"FRONT SAMPLE NODES" /C:"FRONT TABLE" /C:"written" /C:"FATAL" %JOB%_post.out

REM --- figures and the front-growth fits ------------------------------------
if not "%PYEXE%"=="" (
    echo.
    echo ============================================================
    echo  PYTHON ANALYSIS
    echo ============================================================
    "%PYEXE%" postproc_moving_front.py --id %RUNID% --dir "%WORKDIR%"
    if errorlevel 1 echo *** python step failed - the CSVs are still valid ***
)

echo.
echo ============================================================
echo  CASE %RUNID% DONE  %date% %time%
echo.
echo   logs     : %JOB%_solve.out  %JOB%_post.out  %JOB%.err
echo   headline : g3_%RUNID%_front.csv        penetration vs time, per line
echo   also     : g3_%RUNID%_ink.csv          depletion halo
echo              g3_%RUNID%_mon_L*.csv       point histories
echo              g3_%RUNID%_fldZ_*.csv       field grids (zoom)
echo              g3_%RUNID%_fldW_*.csv       field grids (whole patch)
echo              g3_%RUNID%_laser_schedule.csv
echo   figures  : g3_%RUNID%_fig1_front_vs_time.png
echo              g3_%RUNID%_fig2_asymmetry.png     <<< the key result
echo              g3_%RUNID%_fig3_ink_depletion.png
echo              g3_%RUNID%_fig4_fields_*.png
echo              %JOB%000.png ... contours
echo ============================================================
echo.
echo  FIRST THING TO LOOK AT: fig2. It plots trailing-minus-leading wicked
echo  depth along each line. Gen-1 and Gen-2 predict a flat zero there by
echo  construction; a non-zero peak is the concurrent-sintering effect.
echo.
pause
