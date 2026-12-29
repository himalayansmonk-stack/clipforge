"""Desktop configuration stays outside the installed application."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop_entry
import server


class DesktopConfigurationTests(unittest.TestCase):
    def test_default_data_and_config_are_per_user(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,
                {'LOCALAPPDATA': folder, 'PATH': 'system-tools'}, clear=True):
            home = desktop_entry.configure_environment()
            self.assertEqual(home, Path(folder) / 'ClipForge')
            self.assertEqual(os.environ['CLIPFORGE_DATA'], str(home / 'projects'))
            self.assertEqual(os.environ['CLIPFORGE_ENV_FILE'], str(home / '.env'))
            self.assertTrue(home.is_dir())
            self.assertEqual(Path(os.environ['PATH'].split(os.pathsep)[0]).name, 'bin')

    def test_explicit_test_home_and_data_directory_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,
                {'CLIPFORGE_USER_HOME': str(Path(folder) / 'home'),
                 'CLIPFORGE_DATA': str(Path(folder) / 'custom'), 'PATH': ''}, clear=True):
            home = desktop_entry.configure_environment()
            self.assertEqual(home, Path(folder) / 'home')
            self.assertEqual(os.environ['CLIPFORGE_DATA'], str(Path(folder) / 'custom'))

    def test_desktop_config_is_loaded_without_overriding_explicit_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / '.env'
            config.write_text('CLIPFORGE_TEST_OPTION=from-file\nPORT=9999\n', encoding='utf-8')
            with patch.dict(os.environ, {'CLIPFORGE_ENV_FILE': str(config), 'PORT': '1234'}, clear=True):
                server.load_env()
                self.assertEqual(os.environ['CLIPFORGE_TEST_OPTION'], 'from-file')
                self.assertEqual(os.environ['PORT'], '1234')
