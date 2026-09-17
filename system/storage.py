import psutil

def get_storage_info():

    drives = []

    for partition in psutil.disk_partitions():

        try:
            usage = psutil.disk_usage(partition.mountpoint)

            drives.append({
                "drive": partition.device,
                "filesystem": partition.fstype,
                "total_gb": round(
                    usage.total / (1024 ** 3), 2
                ),
                "used_gb": round(
                    usage.used / (1024 ** 3), 2
                ),
                "free_gb": round(
                    usage.free / (1024 ** 3), 2
                ),
                "usage_percent": usage.percent
            })

        except PermissionError:
            pass

    return drives
