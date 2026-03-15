@echo off
echo Starting AI Tutor Server...

:: Check if virtual environment exists
if not exist "venv\Scripts\activate.bat" (
    echo Virtual environment not found. Please create one named 'venv'.
    pause
    exit /b 1
)

:: Activate the virtual environment
call ".\venv\Scripts\activate.bat"

:: Run the server
python app.py

pause
