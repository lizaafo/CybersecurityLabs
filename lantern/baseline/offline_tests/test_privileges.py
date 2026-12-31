"""Reject privilege misuse before creating directories or opening SQLite."""
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
from local_viewer import create_viewer
from deauth_store import DeauthStore
from privilege_policy import require_unprivileged


class PrivilegeTests(unittest.TestCase):
    def test_root_viewer_rejected_before_any_directory_write(self):
        with patch('privilege_policy.os.geteuid', return_value=0), patch.object(pathlib.Path, 'mkdir') as mkdir:
            with self.assertRaises(PermissionError):
                create_viewer('must-not-be-created')
            mkdir.assert_not_called()

    def test_root_store_rejected_before_sqlite_open(self):
        with patch('privilege_policy.os.geteuid', return_value=0), patch('deauth_store.sqlite3.connect') as connect:
            with self.assertRaises(PermissionError):
                DeauthStore('must-not-be-created.sqlite')
            connect.assert_not_called()

    def test_setuid_process_rejected(self):
        with patch('privilege_policy.os.geteuid', return_value=1001), patch('privilege_policy.os.getuid', return_value=1000):
            with self.assertRaises(PermissionError):
                require_unprivileged()

    def test_ordinary_user_allowed(self):
        with patch('privilege_policy.os.geteuid', return_value=1000), patch('privilege_policy.os.getuid', return_value=1000):
            require_unprivileged()
