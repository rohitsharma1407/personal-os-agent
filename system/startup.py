import subprocess
import json

def get_startup_programs():

    command = """
    Get-CimInstance Win32_StartupCommand |
    Select-Object Name, Command, Location, User |
    ConvertTo-Json
    """

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            command
        ],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        return []

    if not result.stdout.strip():
        return []

    try:
        data = json.loads(result.stdout)

        if isinstance(data, dict):
            data = [data]

        return data

    except json.JSONDecodeError:
        return []
