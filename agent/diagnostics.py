from system.hardware import get_hardware_info
from system.storage import get_storage_info
from system.performance import get_performance_info
from system.network import get_network_info
from system.processes import get_top_processes
from system.analyzer import analyze_system

def collect_system_data():

    hardware = get_hardware_info()
    storage = get_storage_info()
    performance = get_performance_info()
    network = get_network_info()
    processes = get_top_processes()

    return {
        "hardware": hardware,
        "storage": storage,
        "performance": performance,
        "network": network,
        "processes": processes
    }

def run_full_diagnosis():

    data = collect_system_data()

    analysis = analyze_system(
        data["hardware"],
        data["storage"],
        data["performance"],
        data["network"],
        data["processes"]
    )

    return data, analysis

def analyze_ram():

    performance = get_performance_info()

    return performance

def analyze_cpu():

    performance = get_performance_info()

    return performance

def analyze_storage():

    return get_storage_info()

def analyze_network():

    return get_network_info()

def analyze_processes():

    return get_top_processes()
