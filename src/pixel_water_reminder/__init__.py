"""Pixel Water Reminder: a tiny pixel-art popup that reminds you to drink water.

The popup is a short-lived process started by Windows Task Scheduler. It slides
in, waits for a click (or a timeout), slides out and exits, so nothing stays
resident between reminders.
"""

__version__ = "1.2.0"
APP_NAME = "PixelWaterReminder"
DISPLAY_NAME = "Pixel Water Reminder"
