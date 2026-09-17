import psutil
import socket

def get_network_info():

    interfaces = []

    for name, addresses in psutil.net_if_addrs().items():

        interface = {
            "interface": name,
            "addresses": []
        }

        for address in addresses:

            if address.family == socket.AF_INET:
                interface["addresses"].append({
                    "type": "IPv4",
                    "address": address.address,
                    "netmask": address.netmask
                })

            elif address.family == socket.AF_INET6:
                interface["addresses"].append({
                    "type": "IPv6",
                    "address": address.address,
                    "netmask": address.netmask
                })

            elif address.family == psutil.AF_LINK:
                interface["addresses"].append({
                    "type": "MAC",
                    "address": address.address
                })

        interfaces.append(interface)

    stats = psutil.net_if_stats()

    for interface in interfaces:
        name = interface["interface"]

        if name in stats:
            interface["is_up"] = stats[name].isup
            interface["speed_mbps"] = stats[name].speed

    return interfaces
