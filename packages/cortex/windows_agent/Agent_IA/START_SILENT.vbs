Set WshShell = CreateObject("WScript.Shell")
' Lance Agent_IA et ComfyUI a 100% en arriere-plan (zero fenetre visible, code 0 = Hidden)
WshShell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\start_agent.ps1", 0, False
WshShell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\start_comfyui.ps1", 0, False
