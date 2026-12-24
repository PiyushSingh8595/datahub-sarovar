@echo off
echo ========================================
echo  Sarovar - Table Health Dashboard
echo ========================================
echo.
echo Installing dependencies...
pip install -r requirements.txt
echo.
echo Starting Sarovar server...
echo Open http://localhost:9090 in your browser
echo.
python run_server.py
pause
