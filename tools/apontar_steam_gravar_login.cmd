@echo off
REM Manda o LOGIN do Power Rangers (Steam) passar pelo gravador deste PC.
REM Rodar como ADMINISTRADOR, com o capture_login.py ligado. Depois rode desapontar_login.cmd.
set HOSTS=%WINDIR%\System32\drivers\etc\hosts
findstr /v /C:"prod.prcon.nwaygames.com" /C:"api.nwayplay.io" "%HOSTS%" > "%TEMP%\hosts_bftg.tmp"
echo 127.0.0.1 prod.prcon.nwaygames.com>>"%TEMP%\hosts_bftg.tmp"
echo 127.0.0.1 api.nwayplay.io>>"%TEMP%\hosts_bftg.tmp"
copy /Y "%TEMP%\hosts_bftg.tmp" "%HOSTS%" >nul || (echo ERRO: rode como administrador & pause & exit /b 1)
ipconfig /flushdns >nul
echo.
echo  OK - o login agora passa pelo gravador. Pode abrir o jogo.
findstr /C:"nway" "%HOSTS%"
echo.
pause
