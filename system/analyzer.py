import psutil

def analyze_hardware(hardware):
    findings = []

    ram = hardware.get("RAM GB", 0)
    cores = hardware.get("Physical CPU Cores", 0)

    if ram < 8:
        findings.append({
            "category": "HARDWARE",
            "severity": "MEDIUM",
            "title": "Low installed RAM",
            "message": f"System has only {ram} GB RAM.",
            "evidence": f"Installed RAM: {ram} GB",
            "recommendation": "Consider increasing RAM if the device supports an upgrade."
        })

    if cores < 4:
        findings.append({
            "category": "HARDWARE",
            "severity": "LOW",
            "title": "Limited CPU cores",
            "message": f"System has {cores} physical CPU cores.",
            "evidence": f"Physical CPU cores: {cores}",
            "recommendation": "Avoid running many CPU-intensive applications simultaneously."
        })

    return findings

def analyze_performance(performance):
    findings = []

    cpu = performance.get("CPU Usage %", 0)
    ram = performance.get("RAM Usage %", 0)
    available = performance.get("RAM Available GB", 0)

    # CPU
    if cpu >= 90:
        findings.append({
            "category": "CPU",
            "severity": "CRITICAL",
            "title": "Very high CPU usage",
            "message": f"CPU usage is {cpu}%.",
            "evidence": f"CPU usage: {cpu}%",
            "recommendation": "Inspect CPU-heavy processes before taking any action."
        })

    elif cpu >= 75:
        findings.append({
            "category": "CPU",
            "severity": "HIGH",
            "title": "High CPU usage",
            "message": f"CPU usage is {cpu}%.",
            "evidence": f"CPU usage: {cpu}%",
            "recommendation": "Check processes consuming significant CPU resources."
        })

    # RAM
    if ram >= 90:
        findings.append({
            "category": "MEMORY",
            "severity": "CRITICAL",
            "title": "Very high RAM usage",
            "message": f"RAM usage is {ram}%.",
            "evidence": f"RAM available: {available} GB",
            "recommendation": "Close unnecessary applications and investigate memory-heavy processes."
        })

    elif ram >= 80:
        findings.append({
            "category": "MEMORY",
            "severity": "HIGH",
            "title": "High RAM usage",
            "message": f"RAM usage is {ram}%.",
            "evidence": f"RAM available: {available} GB",
            "recommendation": "Consider closing unnecessary applications and browser tabs."
        })

    return findings

def analyze_storage(storage):
    findings = []

    for drive in storage:

        usage = drive.get("usage_percent", 0)
        drive_name = drive.get("drive", "Unknown")
        free = drive.get("free_gb", 0)

        if usage >= 95:
            findings.append({
                "category": "STORAGE",
                "severity": "CRITICAL",
                "title": f"Critically low storage on {drive_name}",
                "message": f"{drive_name} is {usage}% full.",
                "evidence": f"Free space: {free} GB",
                "recommendation": f"Free storage space on {drive_name} immediately."
            })

        elif usage >= 85:
            findings.append({
                "category": "STORAGE",
                "severity": "HIGH",
                "title": f"Low storage on {drive_name}",
                "message": f"{drive_name} is {usage}% full.",
                "evidence": f"Free space: {free} GB",
                "recommendation": f"Remove unnecessary files from {drive_name}."
            })

    return findings

def analyze_network(network):
    findings = []

    active_interfaces = []

    for interface in network:

        if interface.get("is_up"):

            active_interfaces.append(
                interface.get("interface", "Unknown")
            )

    if not active_interfaces:

        findings.append({
            "category": "NETWORK",
            "severity": "HIGH",
            "title": "No active network interface",
            "message": "No network interface appears to be active.",
            "evidence": "No interface reported as UP.",
            "recommendation": "Check Wi-Fi or Ethernet connectivity."
        })

    return findings

def analyze_processes(processes):
    findings = []

    if not processes:
        return findings

    top_process = processes[0]

    name = top_process.get("name", "Unknown")
    memory = top_process.get("memory_percent", 0)

    if memory >= 20:

        findings.append({
            "category": "PROCESS",
            "severity": "HIGH",
            "title": "Process using significant RAM",
            "message": f"{name} is using {memory}% of system memory.",
            "evidence": f"Process: {name}, Memory: {memory}%",
            "recommendation": "Investigate the process before terminating it."
        })

    return findings

def calculate_overall_status(findings):

    if not findings:
        return "HEALTHY"

    severities = {
        "LOW": 1,
        "MEDIUM": 2,
        "HIGH": 3,
        "CRITICAL": 4
    }

    highest = max(
        severities.get(
            finding.get("severity", "LOW"), 1
        )
        for finding in findings
    )

    if highest >= 4:
        return "CRITICAL"

    if highest == 3:
        return "WARNING"

    if highest == 2:
        return "NOTICE"

    return "HEALTHY"

def analyze_system(
    hardware,
    storage,
    performance,
    network,
    processes
):

    findings = []

    findings.extend(
        analyze_hardware(hardware)
    )

    findings.extend(
        analyze_performance(performance)
    )

    findings.extend(
        analyze_storage(storage)
    )

    findings.extend(
        analyze_network(network)
    )

    findings.extend(
        analyze_processes(processes)
    )

    status = calculate_overall_status(findings)

    return {
        "status": status,
        "overall_status": status,
        "findings": findings,
        "total_findings": len(findings)
    }
