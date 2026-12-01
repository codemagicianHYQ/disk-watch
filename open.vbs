' Double-click to open Disk Watch. ASCII-only for WScript.
Option Explicit
Dim sh, fso, root, errFile, ok
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = root
errFile = root & "\data\launch_error.txt"

If Not fso.FolderExists(root & "\data") Then
  fso.CreateFolder root & "\data"
End If

ok = False
If RunWait("py -3 launch.py") = 0 Then ok = True
If Not ok Then
  If RunWait("python launch.py") = 0 Then ok = True
End If
If Not ok Then
  If RunWait("pythonw launch.py") = 0 Then ok = True
End If

If ok Then WScript.Quit 0

WriteErr "All python launchers failed. Install Python 3.10+ and: pip install -r requirements.txt"
MsgBox "Launch failed. See data\launch_error.txt", vbExclamation, "Disk Watch"
WScript.Quit 1

Function RunWait(cmdline)
  On Error Resume Next
  RunWait = sh.Run(cmdline, 0, True)
  If Err.Number <> 0 Then
    WriteErr "Run failed: " & cmdline & " / Err=" & Err.Number & " " & Err.Description
    Err.Clear
    RunWait = 1
  End If
  On Error GoTo 0
End Function

Sub WriteErr(msg)
  Dim ts
  Set ts = fso.OpenTextFile(errFile, 8, True)
  ts.WriteLine Now & "  " & msg
  ts.Close
End Sub
