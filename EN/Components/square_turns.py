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

'Candidate changes in heading from the planar trajectory in a square arena.'
import csv
from dataclasses import dataclass

import cv2
import numpy as np

from result_language import english, result_path
from rectangle import UNIT_CORNERS


SQUARE_BASELINE = 'Square arena turns.csv'
KINDS = ('Turn', 'Reversal')
ARM_S = .25
MIN_ARM = .012  # доля стороны выпрямленного квадрата
LOCAL_DEG = 20
TURN_DEG = 45
REVERSAL_DEG = 150
FIELDS = ('Frame (1-based)', 'Time, s', 'Heading change, °', 'Side', 'Type')


@dataclass(frozen=True)
class SquareTurn:
    frame: int
    time: float
    angle: float
    side: str
    kind: str


def signed_angle(first, second):
    cross = first[..., 0]*second[..., 1] - first[..., 1]*second[..., 0]
    return np.degrees(np.arctan2(cross, (first*second).sum(axis=-1)))


def segment_turns(times, points, offset):
    def interpolate(at):
        return np.column_stack([np.interp(at, times, axis) for axis in points.T])

    # A short symmetric average suppresses single-frame centroid jitter.
    def smooth(at):
        return (interpolate(at-.04) + 2*interpolate(at) + interpolate(at+.04))/4

    centers = smooth(times)
    before = centers-smooth(times-ARM_S)
    after = smooth(times+ARM_S)-centers
    local = signed_angle(before, after)
    full = (times-times[0] >= ARM_S) & (times[-1]-times >= ARM_S)
    moving = (np.linalg.norm(before, axis=1) >= MIN_ARM) & (np.linalg.norm(after, axis=1) >= MIN_ARM)
    active = full & moving & (abs(local) >= LOCAL_DEG)
    edges = np.flatnonzero(np.diff(np.r_[False, active, False]))
    for begin, end in edges.reshape(-1, 2):
        # A direct reversal can fluctuate between +180 and -180 degrees.
        # Split consecutive opposite bends only at an unambiguous sign change.
        a, b = local[begin:end-1], local[begin+1:end]
        splits = np.flatnonzero((a*b < 0) & (abs(a-b) < 180)) + begin + 1
        bounds = [begin, *splits, end]
        for lo, stop in zip(bounds, bounds[1:]):
            hi = stop-1
            rotation = signed_angle(before[lo], after[hi])
            angle = float(abs(rotation))
            if angle < TURN_DEG - 1e-6:
                continue
            strength = abs(local[lo:stop])
            peaks = np.flatnonzero(strength >= strength.max()-.01) + lo
            apex = int(peaks[np.argmin(abs(times[peaks]-(times[peaks[0]]+times[peaks[-1]])/2))])
            if angle >= 170:
                # Near a U-turn the two course vectors alone cannot tell left from right.
                direction = before[lo]/np.linalg.norm(before[lo])
                lateral = (centers[hi]-centers[lo]) @ np.array([-direction[1], direction[0]])
                side = 'Undetermined' if abs(lateral) < .008 else ('Right' if lateral > 0 else 'Left')
            else:
                side = 'Right' if rotation > 0 else 'Left'
            yield SquareTurn(offset+apex, times[apex], angle, side,
                             KINDS[int(angle >= REVERSAL_DEG - 1e-6)])


def square_turns(track, arena):
    if not len(track):
        return []
    # Users may click the corners in either order. Preserve handedness on screen.
    target = UNIT_CORNERS if cv2.contourArea(arena.corners, oriented=True) > 0 else UNIT_CORNERS[[0, 3, 2, 1]]
    matrix = cv2.getPerspectiveTransform(arena.corners, target)
    valid = (track[:, 1] > 0) & np.isfinite(track[:, 2:4]).all(axis=1)
    connected = (valid[1:] & valid[:-1] & (np.diff(track[:, 1]) == 0)
                 & (np.diff(track[:, 0]) <= ARM_S+1e-6) & (np.diff(track[:, 0]) > 0))
    starts = np.flatnonzero(valid & ~np.r_[False, connected])
    ends = np.flatnonzero(valid & ~np.r_[connected, False])
    events = []
    for lo, hi in zip(starts, ends):
        times = track[lo:hi+1, 0]
        if times[-1]-times[0] < 2*ARM_S:
            continue
        xy = np.ascontiguousarray(track[lo:hi+1, 2:4], dtype=float)
        points = cv2.perspectiveTransform(xy[:, None, :], matrix)[:, 0, :]
        events.extend(segment_turns(times, points, lo))
    return events


def save_square_baseline(folder, events):
    with (folder/SQUARE_BASELINE).open('w', encoding='utf-8-sig', newline='') as stream:
        out = csv.writer(stream, delimiter=';')
        out.writerow(FIELDS)
        for e in events:
            out.writerow((e.frame+1, f'{e.time:.6f}', f'{e.angle:.6f}', e.side, e.kind))


def load_square_baseline(folder, times):
    events = []
    with result_path(folder, SQUARE_BASELINE).open(encoding='utf-8-sig', newline='') as stream:
        rows = csv.DictReader(stream, delimiter=';')
        rows.fieldnames = [english(name) for name in (rows.fieldnames or ())]
        if tuple(rows.fieldnames) != FIELDS:
            raise ValueError('Cannot read the header of the square-arena turn table.')
        for r in rows:
            i, stamp, angle = int(r[FIELDS[0]])-1, float(r[FIELDS[1]]), float(r[FIELDS[2]])
            side, kind = english(r[FIELDS[3]]), english(r[FIELDS[4]])
            if (not 0 <= i < len(times) or not abs(times[i]-stamp) <= 1e-6
                    or events and i <= events[-1].frame or not TURN_DEG-1e-5 <= angle <= 180
                    or kind not in KINDS or side not in ('Left', 'Right', 'Undetermined')):
                raise ValueError('The square-arena turn table is damaged or does not match the trajectory.')
            events.append(SquareTurn(i, times[i], angle, side, kind))
    return events
