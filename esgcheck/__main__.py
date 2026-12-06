"""Allows `python -m esgcheck`."""

import os
import sys
from pathlib import Path

from esgcheck.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ, sys.stdout, sys.stderr, Path.cwd()))
