# SPDX-License-Identifier: GPL-3.0-or-later
"""python -m sato_config"""

from __future__ import annotations

import sys

from sato_config.cli import main

if __name__ == "__main__":
    sys.exit(main())
