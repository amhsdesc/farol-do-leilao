# Cria a tarefa do Windows que coleta a Caixa a cada 8 horas. Rode uma vez.
# Para remover:  Unregister-ScheduledTask -TaskName "Farol - coleta Caixa"
$script = Join-Path $PSScriptRoot "coletar-caixa.ps1"
$acao = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
$quando = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 8)
# StartWhenAvailable: se o computador estava desligado na hora, roda quando ligar.
$regras = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 7) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "Farol - coleta Caixa" -Action $acao -Trigger $quando -Settings $regras -Force
