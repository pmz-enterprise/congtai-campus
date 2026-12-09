#!/usr/bin/env python3
"""Compatibility entry point for the corrected straight exterior connections."""
from pathlib import Path
import runpy

if __name__ == '__main__':
    runpy.run_path(str(Path(__file__).with_name('reconstruct-straight-exterior-links.py')), run_name='__main__')
