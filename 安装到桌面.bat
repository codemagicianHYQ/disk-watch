@echo off
chcp 65001 >nul
set SRC=%~dp0dist\DiskWatch
set DEST=D:\Tools\DiskWatch
if not exist "%SRC%\DiskWatch.exe" (
  echo 请先运行 build_exe.bat 打包
  pause
  exit /b 1
)
if exist "%DEST%" rmdir /s /q "%DEST%"
xcopy /E /I /Y "%SRC%" "%DEST%" >nul
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell); $p='%DEST%\DiskWatch.exe'; $d=[Environment]::GetFolderPath('Desktop')+'\磁盘监控.lnk'; $l=$s.CreateShortcut($d); $l.TargetPath=$p; $l.WorkingDirectory='%DEST%'; $l.IconLocation=$p+',0'; $l.Save(); $l2=$s.CreateShortcut('D:\Tools\磁盘监控.lnk'); $l2.TargetPath=$p; $l2.WorkingDirectory='%DEST%'; $l2.IconLocation=$p+',0'; $l2.Save()"
echo 已安装到：%DEST%
echo 桌面快捷方式：磁盘监控.lnk
pause
