"""Shared paths for a repository checkout or the Docker application tree.

Runtime data stays at the repository root; UI assets belong to the package.
"""
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent
WEB_ROOT = PACKAGE_ROOT / "web"
