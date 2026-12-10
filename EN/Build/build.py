# SPDX-FileCopyrightText: 2026 Diana G. Sadikova
# SPDX-License-Identifier: GPL-3.0-or-later
#
# DanioDrive tracks fish in annular and square arenas.
# Copyright (C) 2026 Diana G. Sadikova
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""Build the offline Windows x64 installer using CPython 3.14 and Inno Setup 6."""
import argparse
from importlib.metadata import distribution
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4


SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / 'Components'))
from release import APP_NAME, VERSION

PACKAGES = (
    'numpy', 'opencv-python', 'Pillow', 'scipy', 'matplotlib', 'contourpy',
    'cycler', 'fonttools', 'kiwisolver', 'packaging', 'pyparsing',
    'python-dateutil', 'six', 'av',
)


def copy_runtime(target, crt):
    python = Path(sys.base_prefix)
    target.mkdir()
    for name in ('python.exe', 'pythonw.exe', 'python314.dll', 'python3.dll', 'LICENSE.txt'):
        shutil.copy2(python / name, target)
    if not (crt / 'msvcp140.dll').is_file():
        raise FileNotFoundError(f'Missing Visual C++ x64 redistributable in {crt}')
    for binary in crt.glob('*.dll'):
        shutil.copy2(binary, target)
    shutil.copytree(python / 'DLLs', target / 'DLLs', ignore=shutil.ignore_patterns('_test*', '*.pdb'))
    shutil.copytree(python / 'tcl', target / 'tcl', ignore=shutil.ignore_patterns('*.lib', 'demos'))
    shutil.copytree(python / 'Lib', target / 'Lib', ignore=shutil.ignore_patterns(
        'site-packages', '__pycache__', 'test', 'tests', 'idlelib', 'ensurepip', 'turtledemo'))

    packages = target / 'Lib' / 'site-packages'
    for name in PACKAGES:
        dist = distribution(name)
        for entry in dist.files:
            if '..' in entry.parts or any(part in {'tests', '__pycache__'} for part in entry.parts):
                continue
            if entry.suffix in {'.whl', '.pyc', '.pdb'}:
                continue
            dest = packages / entry
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dist.locate_file(entry), dest)
    # A ._pth file excludes registry, environment and user-installed Python packages.
    (target / 'python314._pth').write_text(
        '.\nLib\nDLLs\nLib/site-packages\n../Components\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('iscc', type=Path, help='Inno Setup 6 Unicode ISCC.exe')
    parser.add_argument('crt', type=Path, help='Visual Studio redistributable x64 Microsoft.VC143.CRT')
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 14) or platform.machine().upper() != 'AMD64' or sys.maxsize <= 2**32:
        parser.error('Use 64-bit CPython 3.14 on x64 Windows')
    with TemporaryDirectory(prefix='danio-fish-build-') as folder:
        stage = Path(folder)
        copy_runtime(stage / 'Runtime', args.crt)
        components = stage / 'Components'
        components.mkdir()
        for source in (SOURCE / 'Components').iterdir():
            if source.suffix in ('.py', '.pyw'):
                shutil.copy2(source, components)
        # Validate the offline runtime before packaging it.
        env = dict(os.environ, TCL_LIBRARY=str(stage / 'Runtime/tcl/tcl8.6'),
                   TK_LIBRARY=str(stage / 'Runtime/tcl/tk8.6'))
        subprocess.run([stage / 'Runtime/python.exe', '-B', '-c',
                        "import danio, cv2, numpy, scipy.optimize, matplotlib, tkinter, av; "
                        "assert danio.VERSION == " + repr(VERSION)], env=env, check=True)
        for options in ([], ['--light']):
            subprocess.run([stage / 'Runtime/python.exe', '-B', '-X', 'utf8',
                            SOURCE / 'Examples/check_square.py', stage / 'verification', *options],
                           env=env, check=True)
        subprocess.run([stage / 'Runtime/python.exe', '-B', '-X', 'utf8',
                        SOURCE / 'Examples/check_ring_silhouette.py'], env=env, check=True)
        # Exercise Tcl/Tk from the private runtime and open both generated results.
        verify_window = """
import sys
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
from danio import Window

def fail(title, message, **options):
    raise RuntimeError(f'{title}: {message}')

messagebox.showerror = fail
root = tk.Tk()
root.withdraw()
app = Window(root)
folders = sorted(Path(sys.argv[1]).glob('*/Trajectory.csv'))
assert len(folders) == 2
for trajectory in folders:
    assert app.load(trajectory.parent)
    root.update_idletasks()
    assert app.rect_view and len(app.data) == 170
    assert app.tabs.tab(app.turn_tab, 'text') == 'Turns'
app.clear()
root.destroy()
print('Private runtime: English window and both saved results verified.', flush=True)
"""
        subprocess.run([stage/'Runtime/python.exe', '-B', '-X', 'utf8', '-c', verify_window,
                        stage/'verification/Results'], env=env, check=True)

        csc = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        exe = APP_NAME + '.exe'
        compiler = [csc, '/nologo', '/target:winexe', '/platform:x64', '/codepage:65001',
                    '/reference:System.Windows.Forms.dll']
        launcher = SOURCE / 'Components/launcher.cs'
        subprocess.run([*compiler, '/define:PRIVATE_RUNTIME', '/out:' + str(stage / exe), launcher], check=True)
        spec = Path(__file__).with_name('danio.iss')
        subprocess.run([args.iscc.resolve(), '/Q', '/DStage=' + str(stage), '/DAppSource=' + str(SOURCE),
                        '/DProductVersion=' + VERSION, spec], check=True)
        subprocess.run([*compiler, '/out:' + str(stage / 'workspace.exe'), launcher], check=True)
        installer = f'{APP_NAME}-{VERSION}-EN-Setup.exe'
        for built, name in [(stage / 'workspace.exe', exe), (stage / installer, installer)]:
            # Create the released file in its final directory so it inherits that directory's ACL.
            pending = SOURCE / ('.release-' + uuid4().hex)
            try:
                shutil.copyfile(built, pending)
                subprocess.run(['icacls', str(pending), '/reset'], check=True, stdout=subprocess.DEVNULL)
                pending.replace(SOURCE / name)
            finally:
                pending.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
