# SPDX-License-Identifier: Apache-2.0
"""Replay arguments must refer to the current checkout and proof cache."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from check import replay_arg


class ReplayTest(unittest.TestCase):
    @patch.dict(os.environ, {
        "RATTLE_PROVE_KEY_CACHE": "/original/cache",
        "RATTLE_PROVE_CACHE": "/copy/cache",
        "RATTLE_PROVE_KEY_SOURCE": "/original",
        "RATTLE_SOURCE": "/current",
    }, clear=True)
    def test_copied_cache(self):
        self.assertEqual(replay_arg("/original/cache/crates/core.interface"),
                         str(Path("/copy/cache").resolve() / "crates/core.interface"))
        self.assertEqual(replay_arg("/original/library/core/src/lib.rt"),
                         str(Path("/current").resolve() / "library/core/src/lib.rt"))
        for arg in ("--feature", "std/linux-calls", "/original-other/file", "/work/out"):
            self.assertEqual(replay_arg(arg), arg)

    @patch.dict(os.environ, {}, clear=True)
    def test_plain_checkout(self):
        self.assertEqual(replay_arg("/original/file"), "/original/file")


if __name__ == "__main__":
    unittest.main()
