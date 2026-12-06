# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Regression cases for dependency direction and function-local imports."""

from graphlib import CycleError
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.check_architecture import LAYERS, check


class ArchitectureTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        for layer in LAYERS:
            for name in layer:
                filename = "__init__" if name == "ontograph" else name
                (self.root / (filename + ".py")).touch()

    def test_reverse_absolute_import(self):
        (self.root / "model.py").write_text("def example():\n    import ontograph.studio\n")
        with self.assertRaisesRegex(ValueError, "model -> studio"):
            check(self.root)

    def test_cycle_with_relative_imports(self):
        (self.root / "model.py").write_text("from . import studio\n")
        (self.root / "studio.py").write_text("from .model import validate\n")
        with self.assertRaises(CycleError):
            check(self.root)
