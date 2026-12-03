' Open native desktop Disk Watch (no browser port). ASCII-only.
Option Explicit
Dim sh, fso, root, errFile, ok, exePath, py312
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = root
errFile = root & "\data\launch_error.txt"
py312 = sh.ExpandEnvironmentStrings("%LocalAppData%") & "\Programs\Python\Python312\pythonw.exe"

If Not fso.FolderExists(root & "\data") Then
  fso.CreateFolder root & "\data"
End If

exePath = "D:\Tools\DiskWatch\DiskWatch.exe"
If fso.FileExists(exePath) Then
  sh.Run """" & exePath & """", 1, False
  WScript.Quit 0
End If
exePath = root & "\dist\DiskWatch\DiskWatch.exe"
If fso.FileExists(exePath) Then
  sh.Run """" & exePath & """", 1, False
  WScript.Quit 0
End If

ok = False
If fso.FileExists(py312) Then
  If RunStart("""" & py312 & """ gui_main.py") = 0 Then ok = True
End If
If Not ok Then
  If RunStart("py -3 gui_main.py") = 0 Then ok = True
End If
If Not ok Then
  If RunStart("pythonw gui_main.py") = 0 Then ok = True
End If
If Not ok Then
  If RunStart("python gui_main.py") = 0 Then ok = True
End If

If ok Then WScript.Quit 0

WriteErr "Native GUI launch failed. Install Python 3.12+ with tcl/tk, then: pip install -r requirements.txt"
MsgBox "Launch failed. See data\launch_error.txt", vbExclamation, "Disk Watch"
WScript.Quit 1

Function RunStart(cmdline)
  On Error Resume Next
  sh.Run cmdline, 1, False
  If Err.Number = 0 Then
    RunStart = 0
  Else
    WriteErr "Run failed: " & cmdline & " / Err=" & Err.Number
    Err.Clear
    RunStart = 1
  End If
  On Error GoTo 0
End Function

Sub WriteErr(msg)
  Dim ts
  Set ts = fso.OpenTextFile(errFile, 8, True)
  ts.WriteLine Now & "  " & msg
  ts.Close
End Sub
