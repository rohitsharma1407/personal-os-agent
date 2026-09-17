import psutil

def verify_system():

    memory = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=1)

    return {
        "cpu_usage_percent": cpu,
        "ram_usage_percent": memory.percent,
        "ram_available_gb": round(
            memory.available / (1024 ** 3), 2
        ),
    }
