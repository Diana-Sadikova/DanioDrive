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

'Original candidates, observer decisions and annular reversal reports.'
import csv
import os
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from windows_paths import io_path
import sqlite3
from tempfile import NamedTemporaryFile

from result_language import FILES, ORIGINAL, english, original_format, result_path
from turns import Turn
from square_turns import KINDS, SQUARE_BASELINE, SquareTurn

BASELINE = 'Automatic reversals.csv'
DATABASE = 'Manual reversal review.sqlite3'
PATCH_VIDEO = 'Unmarked patches.avi'
SIDES = ('Left', 'Right', 'Undetermined')
YES, NO, UNSURE = 'Confirmed', 'Rejected', 'Uncertain event'
AUTO = 'Trajectory-based'
REPORT_LINK = 'Result folder for resuming review'


def result_identity(folder):
    digest = sha256()
    for name in ('Trajectory.csv', 'Geometry.json', BASELINE, SQUARE_BASELINE):
        path = result_path(folder, name)
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def linked_result(report):
    """A report can be saved beside its result, on another drive or on its own."""
    if report.name in ('Trajectory.csv', BASELINE, SQUARE_BASELINE, FILES['Trajectory.csv'], FILES[BASELINE], FILES[SQUARE_BASELINE]):
        return report.parent, None, None
    with report.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, delimiter=';')
        first = next(reader, [])
        bounds = next(reader, [])
    if len(first) == 3 and english(first[0]) == REPORT_LINK:
        if len(bounds) != 3 or english(bounds[0]) != 'Interval, s':
            raise ValueError('No interval boundaries found in the report.')
        return (report.parent/first[1]).resolve(), first[2], (float(bounds[1]), float(bounds[2]))
    return report.parent, None, None


def uncertain(turn):
    return turn.transition_s > .5000001


def patch_size(width, height):
    return min(2 * (max(6, round(13 * width / 864)) + 8), width // 2 * 2, height // 2 * 2)


def patch_at(image, x, y, size):
    h, w = image.shape[:2]
    left = max(0, min(w - size, round(x) - size // 2))
    top = max(0, min(h - size, round(y) - size // 2))
    return image[top:top + size, left:left + size]


def save_baseline(folder, turns):
    with (folder / BASELINE).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream, delimiter=';')
        writer.writerow(('Frame (1-based)', 'Time, s', 'Incoming direction (1 = clockwise)',
                         'Sector (1-based)', 'Side', 'Transition, s', 'Counted automatically'))
        for t in turns:
            writer.writerow((t.frame+1, f'{t.time:.6f}', t.incoming, t.sector+1, t.side,
                             f'{t.transition_s:.6f}', 'No' if uncertain(t) else 'Yes'))


def load_baseline(folder, times):
    turns = []
    with result_path(folder, BASELINE).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, delimiter=';')
        header = next(reader, [])
        if len(header) != 7 or english(header[0]) != 'Frame (1-based)':
            raise ValueError('Cannot read the automatic reversal table header.')
        for frame, stamp, incoming, sector, side, gap, included in reader:
            side, included = english(side), english(included)
            index = int(frame) - 1
            if not 0 <= index < len(times) or abs(times[index] - float(stamp)) > .000001:
                raise ValueError('Automatic reversal frames do not match the trajectory.')
            t = Turn(index, times[index], int(incoming), int(sector)-1, side, float(gap))
            if (turns and turns[-1].frame >= index or t.incoming not in (-1, 1)
                    or not 0 <= t.sector < 8 or side not in SIDES
                    or included != ('No' if uncertain(t) else 'Yes')):
                raise ValueError('The automatic reversal table is damaged.')
            turns.append(t)
    return turns


@dataclass(frozen=True)
class Row:
    key: str
    frame: int
    side: str
    status: str
    included: bool
    pending: bool
    reason: str
    auto: Turn | SquareTurn | None
    kind: str = 'Reversal'


def summary(rows):
    sides = [r.side for r in rows if r.included]
    return (len(sides), sides.count(SIDES[0]), sides.count(SIDES[1]), sides.count(SIDES[2]),
            sum(not r.included and r.status != NO for r in rows))


class Review:
    def __init__(self, folder, times, turns, legacy, *, square=False):
        self.folder, self.times = io_path(folder), times
        self.square = square
        self.turns = {f'a{t.frame+1}': t for t in turns}
        self.legacy = legacy
        self.identity = result_identity(folder)
        self.original_language = original_format(folder)
        self.path = result_path(folder, DATABASE)
        self.revision = 0
        self.edits = {}
        self.refresh()

    def read(self, db):
        identity, revision = db.execute('SELECT identity, revision FROM meta').fetchone()
        if identity != self.identity:
            raise ValueError('The manual annotations belong to a different trajectory or geometry.')
        fields = 'id, frame, side, status, kind' if self.square else 'id, frame, side, status'
        return revision, {key: (frame-1, *map(english, decision)) for key, frame, *decision in
                          db.execute('SELECT '+fields+' FROM marks')}

    def refresh(self):
        if self.path.is_file():
            with closing(sqlite3.connect(self.path)) as db:
                db.execute('BEGIN')
                self.revision, self.edits = self.read(db)

    def rows(self, automatic=False):
        rows = []
        for key, t in self.turns.items():
            side, source = t.side, AUTO
            if not automatic and not self.square:
                before = 'Clockwise' if t.incoming == 1 else 'Counterclockwise'
                side, source = self.legacy.get((f'{t.time:.3f}', before), (side, source))
            legacy_check = any(word in source.lower() for word in ('manual', 'review', 'operator', 'observ', 'ручн', 'просмотр', 'оператор', 'наблюд')) and side in SIDES[:2]
            doubtful = not self.square and uncertain(t) and not legacy_check
            status = UNSURE if doubtful else source
            reason = 'Transition exceeds 0.50 s' if doubtful else ('Unclear side' if side == SIDES[2] else '')
            frame = t.frame
            kind = t.kind if self.square else 'Reversal'
            included = not doubtful
            pending = bool(reason)
            if not automatic and key in self.edits:
                frame, side, status, *manual_kind = self.edits[key]
                if manual_kind:
                    kind = manual_kind[0]
                included, pending = status == YES, status == UNSURE
                reason = 'Observer left the event unresolved' if pending else ''
            rows.append(Row(key, frame, side, status, included, pending, reason, t, kind))
        if not automatic:
            for key, (frame, side, status, *kind) in self.edits.items():
                if key.startswith('m'):
                    rows.append(Row(key, frame, side, status, status == YES, False, '', None, kind[0] if kind else 'Reversal'))
        return sorted(rows, key=lambda row: (row.frame, row.key))

    def change(self, updates):
        # Frame numbers on disk use the same one-based convention as the trajectory.
        for key, value in updates.items():
            if value is None:
                continue
            frame, side, status, *kind = value
            if (self.square and (len(kind) != 1 or kind[0] not in KINDS)) or (not self.square and kind):
                raise ValueError('Select a maneuver type.')
            if not 0 <= frame < len(self.times) or side not in SIDES or status not in (YES, NO, UNSURE):
                raise ValueError('Check the frame, side and decision.')
            if key not in self.turns and (key != f'm{frame+1}' or status != YES):
                raise ValueError('Invalid manual annotation reference.')
        proposed = self.edits | updates
        occupied = {}
        for key in self.turns.keys() | proposed.keys():
            decision = proposed.get(key)
            if decision is None:
                if key not in self.turns:
                    continue
                frame = self.turns[key].frame
            else:
                frame, _, status = decision[:3]
                if status == NO:
                    continue
            if frame in occupied:
                raise ValueError('An entry already exists at this frame. Edit the existing entry first.')
            occupied[frame] = key
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS meta (identity TEXT, revision INTEGER)')
            extra = ', kind TEXT NOT NULL' if self.square else ''
            db.execute('CREATE TABLE IF NOT EXISTS marks (id TEXT PRIMARY KEY, frame INTEGER, side TEXT, status TEXT'+extra+')')
            db.execute('INSERT INTO meta SELECT ?,0 WHERE NOT EXISTS (SELECT 1 FROM meta)', (self.identity,))
            current, _ = self.read(db)
            if current != self.revision:
                raise ValueError('Annotations changed in another window. The data have been refreshed. Repeat the action.')
            for key, value in updates.items():
                if value is None:
                    db.execute('DELETE FROM marks WHERE id=?', (key,))
                else:
                    frame, *decision = value
                    if self.original_language:
                        decision = [ORIGINAL.get(value, value) for value in decision]
                    values = (key, int(frame)+1, *decision)
                    slots = ','.join('?' for _ in values)
                    db.execute('INSERT OR REPLACE INTO marks VALUES ('+slots+')', values)
            db.execute('UPDATE meta SET revision=revision+1')
        self.refresh()

    def record(self, key, frame, side, status, *kind):
        if key not in self.turns and f'a{frame+1}' in self.turns:
            raise ValueError('This frame already has a program candidate. Select it in the list and confirm.')
        self.change({key: (frame, side, status, *kind)})

    def export(self, path, start, end, only_auto=False):
        def selected(rows):
            return [r for r in rows if start <= self.times[r.frame] <= end]
        versions = [('Automatic', selected(self.rows(True)))]
        if not only_auto:
            versions.append(('After manual review', selected(self.rows())))
        dest = io_path(path)
        if dest.suffix.casefold() != '.csv':
            raise ValueError('Choose a report filename with the .csv extension.')
        if dest.parent.resolve() == self.folder.resolve() and dest.name.casefold() in {
                BASELINE.casefold(), SQUARE_BASELINE.casefold(), 'trajectory.csv', 'reviewed reversals.csv',
                'arena zones.csv', 'zone transitions.csv', *(name.casefold() for name in FILES.values())}:
            raise ValueError('Choose a report name different from the original table.')
        tmp = None
        try:
            with NamedTemporaryFile('w', dir=dest.parent, delete=False, newline='', encoding='utf-8-sig') as f:
                tmp = Path(f.name)
                out = csv.writer(f, delimiter=';')
                try:
                    link = os.path.relpath(self.folder.resolve(), dest.parent.resolve())
                except ValueError:  # Different Windows volumes.
                    link = str(self.folder.resolve())
                out.writerow((REPORT_LINK, link, self.identity))
                out.writerow(('Interval, s', f'{start:.6f}', f'{end:.6f}'))
                out.writerow(('Result', 'Counted', 'Left', 'Right', 'Side undetermined', 'Uncertain events excluded'))
                for title, events in versions:
                    out.writerow((title, *summary(events)))
                if self.square:
                    out.writerow(('Result', 'Turns excluding reversals', 'Reversals'))
                    for title, events in versions:
                        out.writerow((title, *(sum(r.included and r.kind == k for r in events) for k in KINDS)))
                out.writerow(())
                out.writerow(('Method', 'Frame (1-based)', 'Time, s', 'Side', 'Status', 'Included',
                              'Original candidate frame (1-based)', 'Reason for review',
                              *(('Type', 'Original heading change, °') if self.square else ())))
                for title, events in versions:
                    for r in events:
                        out.writerow((title, r.frame+1, f'{self.times[r.frame]:.6f}', r.side, r.status,
                                      'Yes' if r.included else 'No', r.auto.frame+1 if r.auto else '', r.reason,
                                      *((r.kind, f'{r.auto.angle:.3f}' if r.auto else '') if self.square else ())))
            os.replace(tmp, dest)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
