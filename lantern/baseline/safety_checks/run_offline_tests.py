"""Run the suite with Scapy interface/route discovery disabled before imports."""
import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import offline_runtime
from privilege_policy import require_unprivileged

require_unprivileged()
offline_runtime.disable_packet_sockets()
suite = unittest.defaultTestLoader.discover(str(ROOT / 'offline_tests'))
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
