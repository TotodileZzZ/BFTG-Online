@echo off
REM Aponta a Steam (neste PC) pro nosso servidor BFTG (192.168.3.9).
REM Rodar como ADMINISTRADOR (botao direito -> Executar como administrador).
set HOSTS=%WINDIR%\System32\drivers\etc\hosts
findstr /C:"lobby.nwayplay.io" "%HOSTS%" >nul || echo 192.168.3.9 lobby.nwayplay.io>>"%HOSTS%"
findstr /C:"message.nwayplay.io" "%HOSTS%" >nul || echo 192.168.3.9 message.nwayplay.io>>"%HOSTS%"
ipconfig /flushdns >nul
echo.
echo  OK - a Steam deste PC agora fala com o nosso servidor (192.168.3.9).
echo  (prod.prcon continua real, entao o jogo ainda pega o token.)
echo.
echo  Linhas no hosts agora:
findstr /C:"nwayplay.io" "%HOSTS%"
echo.
pause
