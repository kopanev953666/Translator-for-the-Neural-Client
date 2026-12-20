@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo === Установка: Translator for the Neural Client ===
echo.

set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=python"
)

rem A broken or too old .venv is kept under another name (never deleted) and a new one is made.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul || (
    echo Окружение .venv повреждено или с Python старее 3.11 - сохраняю его рядом ^(.venv-old-...^) и создаю новое...
    ren ".venv" ".venv-old-%RANDOM%" || goto :fail
  )
)

if not exist ".venv\Scripts\python.exe" (
  if not defined PY (
    echo Не найден Python 3.11 или новее.
    echo Установите его с https://www.python.org/downloads/ ^(галочка "Add python.exe to PATH"^) и запустите install.bat снова.
    goto :fail
  )
  echo Создаю окружение .venv...
  %PY% -m venv .venv || goto :fail
)

echo Устанавливаю библиотеки ^(нужен интернет, 1-3 минуты^)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail

echo Создаю ярлык на рабочем столе...
".venv\Scripts\python.exe" -m neural_client_translator --create-desktop-shortcut || goto :fail

echo.
echo Готово. Запускайте программу ярлыком "Translator for the Neural Client" на рабочем столе.
if /i not "%~1"=="/quiet" pause
exit /b 0

:fail
echo.
echo Установка не удалась - см. сообщения выше.
if /i not "%~1"=="/quiet" pause
exit /b 1
