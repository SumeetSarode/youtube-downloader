"""Make Qt run without a display so GUI tests work on CI and in terminals."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
