#!/usr/bin/env python3
"""Rebuild the reviewable, regularized road model from frozen source evidence."""
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
science_overlay=ROOT/'scripts/apply-science-continuity.py'
if science_overlay.exists():
    subprocess.run([sys.executable,str(science_overlay),'--restore-base-layout'],cwd=ROOT,check=True)
overlay=ROOT/'scripts/apply-bilateral-layout.py'
if overlay.exists():
    subprocess.run([sys.executable,str(overlay),'--restore-base-layout'],cwd=ROOT,check=True)
tasks=['reconstruct-north-access.py','reconstruct-entrance-access.py','reconstruct-sports-access.py',
       'regularize-campus-structure.py','apply-gallery-refinements.py','align-campus-buildings.py',
       'apply-bilateral-layout.py','apply-science-continuity.py','apply-science-foyer-layout.py','regularize-campus-roads.py',
       'reconstruct-two-halls-access.py','reconstruct-garden-access.py','assemble-road-network.py',
       'reconstruct-elevated-links.py','apply-elevated-link-entries.py',
       'verify-campus-structure.py','verify-science-continuity.py','verify-road-connectivity.py','publish-structure-model.py']
for name in tasks:
    path=ROOT/'scripts'/name
    if name in ['reconstruct-garden-access.py','apply-gallery-refinements.py','align-campus-buildings.py']and not path.exists():continue
    if name=='regularize-campus-structure.py' and (ROOT/'scripts/align-campus-buildings.py').exists():
        subprocess.run([sys.executable,str(ROOT/'scripts/align-campus-buildings.py'),
                        '--prepare-legacy-regularization'],cwd=ROOT,check=True)
    print(f'Building {name}',flush=True)
    subprocess.run([sys.executable,str(path)],cwd=ROOT,check=True)
