"""Offline parsing and user-controlled paths must never run as root."""
import os


def require_unprivileged():
    if hasattr(os, 'geteuid') and (os.geteuid() == 0 or os.getuid() != os.geteuid()):
        raise PermissionError('Offline processing must run as an ordinary user without sudo')
