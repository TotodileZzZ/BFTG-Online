@echo off
REM Aponta a Steam (neste PC) pro servidor BFTG no NOTEBOOK (192.168.3.19).
REM Rodar como ADMINISTRADOR. Depois, pra reverter, use desapontar_steam.cmd.
set HOSTS=%WINDIR%\System32\drivers\etc\hosts
REM tira qualquer linha antiga da nWay antes (evita apontar pro PC .9)
findstr /v /C:"nwayplay.io" "%HOSTS%" > "%TEMP%\hosts_bftg.tmp"
copy /Y "%TEMP%\hosts_bftg.tmp" "%HOSTS%" >nul
del "%TEMP%\hosts_bftg.tmp" >nul 2>&1
echo 192.168.3.19 lobby.nwayplay.io>>"%HOSTS%"
echo 192.168.3.19 message.nwayplay.io>>"%HOSTS%"
ipconfig /flushdns >nul
echo.
echo  OK - a Steam deste PC agora fala com o NOTEBOOK (192.168.3.19).
findstr /C:"nwayplay.io" "%HOSTS%"
echo.
pause
