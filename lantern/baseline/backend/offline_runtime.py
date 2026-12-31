"""Process-local Scapy setup for this file-only application (Scapy 2.6.1).
No OS settings are changed. Disable interface discovery before loading dot11.
"""
from scapy.config import conf
conf.route_autoload = False
conf.route6_autoload = False
from scapy.interfaces import NetworkInterfaceDict

class FileOnlyInterfaces(NetworkInterfaceDict):
    def reload(self):
        # Scapy's normal reload enumerates live interfaces.
        self.clear()
    def load_confiface(self):
        # Normal implementation validates BPF access on macOS.
        return None

conf.ifaces = FileOnlyInterfaces()

def no_live_socket(*args, **kwargs):
    raise RuntimeError('Live packet sockets are disabled in the offline viewer')

def disable_packet_sockets():
    for name in ('L2socket','L2listen','L3socket','L3socket6'):
        setattr(conf,name,no_live_socket)
