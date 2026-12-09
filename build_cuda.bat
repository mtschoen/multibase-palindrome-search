@echo off
setlocal
rem Builds src\tripal_cuda.cu and src\tripal_dual_cuda.cu with nvcc. nvcc needs the MSVC host compiler on PATH;
rem if cl.exe is not already there, this loads it from any Visual Studio 2022 edition.
rem Set CUDA_ARCH to override the GPU architecture of tripal_cuda (default: native, the GPU in this machine).
rem tripal_dual_cuda always builds for sm_89 (RTX 4090) and sm_75 (RTX 2080 Ti).
rem Pass check to also build and run the focused GPU regressions. The dual-lattice test reads the plans that
rem python -B -m unittest experiments.dual_lattice.test_parity_cpu dumps under bin\dual_lattice\parity_plans.
rem Pass audit to build only the enumeration-audit binaries under bin\dual_lattice\audit (nothing else is touched):
rem tripal_dual_cuda_audit.exe (the normal program) and tripal_dual_cuda_fault1/2/3/5/6/7.exe (TEST ONLY fault
rem injection, DUAL_AUDIT_FAULT in src\dual\audit.h: drop a frontier subtree, run one twice, drop a resumed item,
rem replace one subtree with a copy of another, prune a child whose tests passed, perturb the audit window copy). Each is stamped with the source identity of the files it compiles
rem (experiments\dual_lattice\source_identity.py), printed by --build-identity.

where cl >nul 2>nul
if not errorlevel 1 goto :build

for /d %%d in ("%ProgramFiles%\Microsoft Visual Studio\2022\*") do (
    if exist "%%d\VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=%%d\VC\Auxiliary\Build\vcvars64.bat"
)
if not defined VCVARS (
    echo MSVC not found: install Visual Studio 2022 with the C++ workload, or run from a developer prompt.
    exit /b 1
)
call "%VCVARS%" >nul
if errorlevel 1 exit /b 1

:build
if not defined CUDA_ARCH set "CUDA_ARCH=native"
if not exist bin mkdir bin
set "DUAL_GENCODE=-gencode arch=compute_89,code=sm_89 -gencode arch=compute_75,code=sm_75"
set "DUAL_SOURCES=src\dual\frontier.c src\dual\search_cpu.c src\dual\plan.c src\dual\plan_load.c src\dual\audit.c"
if /i not "%~1"=="audit" goto :production
if not exist bin\dual_lattice\audit mkdir bin\dual_lattice\audit
set "SOURCE_IDENTITY="
for /f "delims=" %%i in ('python -B -m experiments.dual_lattice.source_identity gpu') do set "SOURCE_IDENTITY=%%i"
if not defined SOURCE_IDENTITY (
    echo could not compute the source identity with python
    exit /b 1
)
set "STAMP=-DDUAL_SOURCE_IDENTITY=%SOURCE_IDENTITY%"
nvcc -O3 %DUAL_GENCODE% %STAMP% -o bin\dual_lattice\audit\tripal_dual_cuda_audit.exe src\tripal_dual_cuda.cu %DUAL_SOURCES%
if errorlevel 1 exit /b 1
for %%f in (1 2 3 5 6 7) do (
    nvcc -O3 %DUAL_GENCODE% %STAMP% -DDUAL_AUDIT_FAULT=%%f -o bin\dual_lattice\audit\tripal_dual_cuda_fault%%f.exe src\tripal_dual_cuda.cu %DUAL_SOURCES%
    if errorlevel 1 exit /b 1
)
echo built bin\dual_lattice\audit\tripal_dual_cuda_audit.exe and tripal_dual_cuda_fault1/2/3/5/6/7.exe source %SOURCE_IDENTITY%
exit /b 0

:production
nvcc -O3 -arch=%CUDA_ARCH% -o bin\tripal_cuda.exe src\tripal_cuda.cu
if errorlevel 1 exit /b 1
echo built bin\tripal_cuda.exe
nvcc -O3 %DUAL_GENCODE% -o bin\tripal_dual_cuda.exe src\tripal_dual_cuda.cu %DUAL_SOURCES%
if errorlevel 1 exit /b 1
echo built bin\tripal_dual_cuda.exe
if /i not "%~1"=="check" exit /b 0
nvcc -O3 -arch=%CUDA_ARCH% -o bin\tripal_cuda_test.exe tests\tripal_cuda_test.cu
if errorlevel 1 exit /b 1
bin\tripal_cuda_test.exe
if errorlevel 1 exit /b 1
nvcc -O3 %DUAL_GENCODE% -o bin\tripal_dual_cuda_test.exe tests\tripal_dual_cuda_test.cu %DUAL_SOURCES%
if errorlevel 1 exit /b 1
bin\tripal_dual_cuda_test.exe bin\dual_lattice\parity_plans
if errorlevel 1 exit /b 1
