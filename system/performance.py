import psutil


def get_performance_info():

    memory = psutil.virtual_memory()

    return {
        "CPU Usage %": psutil.cpu_percent(interval=1),
        "RAM Usage %": memory.percent,
        "RAM Used GB": round(memory.used / (1024 ** 3), 2),
        "RAM Available GB": round(memory.available / (1024 ** 3), 2),
    }