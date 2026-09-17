import subprocess

def get_running_services():

    result = subprocess.run(
        [
            "powershell",
            "-Command",
            "Get-Service | Where-Object {$_.Status -eq 'Running'} | Select-Object Name, DisplayName, Status | ConvertTo-Json"
        ],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        return []

    return result.stdout
