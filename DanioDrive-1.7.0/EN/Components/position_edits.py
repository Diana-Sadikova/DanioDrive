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

"""Frame-space manual positions. The original track and its metrics are read-only."""
import csv
import hashlib
import msvcrt
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from windows_paths import shell_path
from result_language import original_format, result_path

EXPORT = 'Corrected trajectory.csv'
FIELDS = ('frame', 'time_s', 'x_frame_px', 'y_frame_px', 'position_source',
          'auto_x_frame_px', 'auto_y_frame_px', 'trajectory_sha256', 'source_sha256', 'source_path')


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pixel_at(box, size, x, y):
    """Map a click inside the displayed image to the center of its source pixel."""
    left, top, width, height = box
    if not (left <= x < left + width and top <= y < top + height):
        return None
    return (min(size[0]-1, int((x-left+.5)*size[0]/width)),
            min(size[1]-1, int((y-top+.5)*size[1]/height)))


def screen_at(box, size, point):
    left, top, width, height = box
    return left + (point[0]+.5)*width/size[0], top + (point[1]+.5)*height/size[1]


class Positions:
    def __init__(self, folder, rows, size):
        self.folder = folder
        self.path = result_path(folder,EXPORT)
        self.trajectory = result_path(folder,'Trajectory.csv')
        if original_format(folder):
            self.manual, self.automatic, self.missing = 'вручную', 'автоматически', 'пропуск'
        else:
            self.manual, self.automatic, self.missing = 'manual', 'automatic', 'missing'
        self.rows = rows
        self.size = size
        self.identity = checksum(self.trajectory)
        self.edits, self.source_hash, self.source_hint = self._read()

    def auto(self, index):
        row = self.rows[index]
        if row['x_frame_px'] and row['y_frame_px']:
            return float(row['x_frame_px']), float(row['y_frame_px'])
        return None

    def _read(self):
        if not self.path.exists():
            return {}, '', ''
        edits = {}
        with self.path.open(encoding='utf-8-sig', newline='') as stream:
            reader = csv.DictReader(stream, delimiter=';')
            if tuple(reader.fieldnames or ()) != FIELDS:
                raise ValueError('Unrecognized corrected trajectory format.')
            count = 0
            for index, row in enumerate(reader):
                count += 1
                if index >= len(self.rows):
                    raise ValueError('The corrected trajectory contains extra frames.')
                original = self.rows[index]
                if index == 0:
                    if row['trajectory_sha256'] != self.identity:
                        raise ValueError('These edits belong to a different automatic trajectory.')
                    source_hash, source_hint = row['source_sha256'], row['source_path']
                auto = (original['x_frame_px'], original['y_frame_px'])
                if (row['frame'], row['time_s'], row['auto_x_frame_px'], row['auto_y_frame_px']) != (
                        original['frame'], original['time_s'], *auto):
                    raise ValueError(f'Automatic data do not match at frame {index+1}.')
                if row['position_source'] == self.manual:
                    point = int(row['x_frame_px']), int(row['y_frame_px'])
                    if not self.valid(point):
                        raise ValueError(f'The point is outside frame {index+1}.')
                    edits[index] = point
                elif (row['position_source'] != (self.automatic if auto[0] else self.missing)
                      or (row['x_frame_px'], row['y_frame_px']) != auto):
                    raise ValueError(f'Invalid record at frame {index+1}.')
            if count != len(self.rows) or not count:
                raise ValueError('The corrected trajectory is incomplete.')
        return edits, source_hash, source_hint

    def valid(self, point):
        return 0 <= point[0] < self.size[0] and 0 <= point[1] < self.size[1]

    def save(self, index, point, source, source_hash):
        if not 0 <= index < len(self.rows) or (point is not None and not self.valid(point)):
            raise ValueError('The point or frame number is outside this recording.')
        # Competing windows merge independent frames and reject a stale edit of the same frame.
        lock_path = self.folder/'.position-edits.lock'
        with lock_path.open('a+b') as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                if checksum(self.trajectory) != self.identity:
                    raise ValueError('The automatic trajectory has changed. Reopen the result.')
                current, existing_hash, hint = self._read()
                if existing_hash and existing_hash != source_hash:
                    raise ValueError('Another window is editing positions using a different source video.')
                if current.get(index) != self.edits.get(index) and current.get(index) != point:
                    self.edits, self.source_hash, self.source_hint = current, existing_hash, hint
                    raise ValueError('This frame was edited in another window. Check the new position before clicking again.')
                if point is None:
                    current.pop(index, None)
                else:
                    current[index] = point
                try:
                    hint = os.path.relpath(shell_path(source), shell_path(self.folder))
                except ValueError:
                    hint = shell_path(source)
                self._write(current, source_hash, hint)
                self.edits, self.source_hash, self.source_hint = current, source_hash, hint
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

    def _write(self, edits, source_hash, hint):
        name = None
        try:
            with NamedTemporaryFile(mode='w', dir=self.folder, encoding='utf-8-sig',
                                    newline='', delete=False, suffix='.tmp') as stream:
                name = Path(stream.name)
                writer = csv.writer(stream, delimiter=';')
                writer.writerow(FIELDS)
                for index, row in enumerate(self.rows):
                    auto = row['x_frame_px'], row['y_frame_px']
                    status = self.manual if index in edits else (self.automatic if auto[0] else self.missing)
                    binding = (self.identity, source_hash, hint) if index == 0 else ('', '', '')
                    writer.writerow([row['frame'], row['time_s'], *edits.get(index, auto), status, *auto, *binding])
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if name is not None:
                name.unlink(missing_ok=True)
