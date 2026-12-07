' Inicia o Monitor de Precos sem nenhuma janela de console.
' Se o ambiente ainda nao existe, o setup roda em janela visivel para mostrar o progresso.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
pasta = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = pasta
bat = """" & pasta & "\Iniciar_Monitor_Precos.bat"""
If fso.FileExists(pasta & "\.venv\Scripts\pythonw.exe") Then
    sh.Run bat & " /silent", 0, False
Else
    sh.Run bat, 1, False
End If
