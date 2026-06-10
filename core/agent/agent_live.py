import asyncio
import sys
import os
from pathlib import Path

# -------------------------------------------------
# FIX FOR EXE + DJANGO
# -------------------------------------------------

if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(BASE_DIR))

from core.agent.agent import main

LIVE_BASE_URL = "https://agents.zettalgor.com"

# -------------------------------------------------

if __name__ == "__main__":
    try:
        asyncio.run(main(LIVE_BASE_URL))

    except KeyboardInterrupt:
        sys.exit(0)

    except Exception as e:
        print(f"Error: {e}")
        input("Press Enter to exit...")
        sys.exit(1)
