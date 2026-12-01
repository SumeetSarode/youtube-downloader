"""Tiny launcher PyInstaller freezes; it just calls the real entry point."""

from ytd.__main__ import main

raise SystemExit(main())
