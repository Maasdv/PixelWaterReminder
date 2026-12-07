# Absolute import on purpose: PyInstaller runs this file as a top-level script,
# where relative imports would fail.
from pixel_water_reminder.app import main

raise SystemExit(main())
