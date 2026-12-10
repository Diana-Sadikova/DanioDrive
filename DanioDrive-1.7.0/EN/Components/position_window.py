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

"""Review and edit one source frame at a time in original-image coordinates."""
from pathlib import Path
from tkinter import filedialog

import cv2

from result_language import result_path
from position_edits import checksum
from position_frames import OrderedFrames, inspect_source
from windows_paths import io_path, shell_path


def source_for(app, inputs):
    pos = app.positions
    original_name = Path(app.position_source_name).name
    candidates = [app.position_original]
    if pos.source_hint:
        candidates.append(pos.folder/pos.source_hint)
    if original_name:
        candidates.extend(parent/original_name for parent in (pos.folder, inputs, pos.folder.parent))
    for path in dict.fromkeys(io_path(value) for value in candidates if value):
        if path.is_file():
            try:
                return validated_source(app,path)
            except (ValueError,OSError,cv2.error):
                continue
    selected = filedialog.askopenfilename(parent=app.root, title=f'Select the source recording {original_name}',
                initialdir=shell_path(inputs), filetypes=[('Video','*.avi *.wmv *.mp4 *.mkv *.mov'),('All files','*.*')])
    if selected:
        return validated_source(app,io_path(selected))
    return None


def validated_source(app,path):
    pos = app.positions
    if path in (result_path(pos.folder,'Tracking preview.avi'),result_path(pos.folder,'Unmarked patches.avi')):
        raise ValueError('Select the original video to edit positions on a clean frame.')
    stat = path.stat()
    key = (path,stat.st_size,stat.st_mtime_ns,pos.identity)
    if app.position_session and app.position_session[0] == key:
        return path,app.position_session[1],app.position_session[2]
    signature = checksum(path)
    if pos.source_hash and pos.source_hash != signature:
        raise ValueError('The saved edits belong to a different source video.')
    if not pos.source_hash:
        inspect_source(path,result_path(pos.folder,'Tracking preview.avi'),pos.size,len(pos.rows),app.frame)
    frames = OrderedFrames(path,pos.size)
    if app.position_session:
        app.position_session[2].release()
    app.position_session = key,signature,frames
    app.position_original = path
    return path, signature, frames


def draw_manual(canvas,x,y):
    for color,width in (('#312230',5),('#ff81e3',2)):
        canvas.create_line(x-9,y,x+9,y,fill=color,width=width,tags='manual')
        canvas.create_line(x,y-9,x,y+9,fill=color,width=width,tags='manual')
