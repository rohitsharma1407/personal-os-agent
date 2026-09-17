
import platform
import psutil

def get_hardware_info():

    memory = psutil.virtual_memory()

    return {
        "OS": platform.platform(),
        "System": platform.system(),
        "Windows Version": platform.release(),
        "Architecture": platform.machine(),
        "Processor": platform.processor(),
        "Physical CPU Cores": psutil.cpu_count(logical=False),
        "Logical CPU Threads": psutil.cpu_count(logical=True),
        "RAM GB": round(memory.total / (1024 ** 3), 2),
    }
