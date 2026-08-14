@echo off
title Grabadora de llamadas
rem Graba sistema + microfono. ENTER para parar. Luego lanza la transcripcion en WSL.
rem Python de python.org (el de la Microsoft Store NO puede abrir el microfono)
"C:\Users\Jordi\AppData\Local\Programs\Python\Python312\python.exe" "C:\Users\Jordi\Transcriber\recorder.py"
if errorlevel 1 (
  echo.
  echo Hubo un error en la grabacion.
  pause
  exit /b 1
)
echo.
echo Lanzando transcripcion en WSL (sigue sola en segundo plano)...
wsl.exe -- bash -lc "/home/jordybc1503/code/mcp/transcriber/transcribe_pending.sh" >> "C:\Users\Jordi\Transcriber\bat.log" 2>&1
rem (si este paso falla o cierras la ventana, el vigilante de la UI en WSL
rem  transcribe igual lo pendiente en menos de un minuto)
echo.
echo Listo. Puedes cerrar esta ventana. Transcripciones en http://127.0.0.1:8089
timeout /t 8 >nul
