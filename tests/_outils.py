"""Outils communs aux tests : le bash à lancer depuis Python (Git Bash sous Windows)."""
import importlib.util
import os

_spec = importlib.util.spec_from_file_location(
    "_sm_paths_outils", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts",
                                     "sm_paths.py"))
_sm_paths = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sm_paths)

BASH = _sm_paths.bash_exe()
