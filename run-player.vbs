Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

root = fso.GetParentFolderName(WScript.ScriptFullName)
script = root & "\main.py"
shell.Run """pythonw.exe"" """ & script & """", 1, False
