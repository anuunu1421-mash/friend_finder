@echo off
cd /D "%~dp0"

echo Checking MySQL server on port 3306...
netstat -ano | findstr ":3306 " | findstr "LISTENING" >nul
if errorlevel 1 (
    if exist "C:\mysql\mysql\bin\mysqld.exe" (
        echo Starting MySQL server...
        start "MySQL Server" /B "C:\mysql\mysql\bin\mysqld.exe" --defaults-file="C:\mysql\mysql\bin\my.ini" --standalone
        timeout /t 3 /nobreak >nul
    ) else (
        echo Warning: MySQL not detected on port 3306. Ensure MySQL is running.
    )
)

echo Starting Christmas Friend Finder at http://127.0.0.1:5000 ...
".venv\Scripts\python.exe" app.py
