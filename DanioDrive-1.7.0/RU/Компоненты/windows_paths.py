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

"""Windows filesystem paths for local drives and UNC shares."""
import os
from pathlib import Path


def io_path(path):
    """Use the extended-length namespace for filesystem and video I/O."""
    path = Path(path)
    if os.name != "nt":
        return path
    full = os.path.abspath(path)
    if full.startswith(("\\\\?\\", "\\\\.\\")):
        return Path(full)
    if full.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + full[2:])
    return Path("\\\\?\\" + full)


def shell_path(path):
    """Give Explorer and Windows file dialogs an ordinary display path."""
    if os.name != "nt" or path is None:
        return path
    text = os.fspath(path)
    if text[:8].upper() == "\\\\?\\UNC\\":
        return "\\\\" + text[8:]
    return text.removeprefix("\\\\?\\")


def choose_save_file(**options):
    from tkinter import filedialog
    options["initialdir"] = shell_path(options.get("initialdir"))
    filename = filedialog.asksaveasfilename(**options)
    return str(io_path(filename)) if filename else ""
