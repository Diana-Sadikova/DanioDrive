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

"""Остановки по стабилизированным координатам и исходному времени кадров."""
from dataclasses import dataclass
from itertools import groupby

import numpy as np


@dataclass(frozen=True)
class Pause:
    start: float
    end: float
    left: str
    right: str


def runs(mask):
    edges = np.diff(np.r_[False, mask, False].astype(int))
    return zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))


def median_positions(t, xy, radius):
    starts = t.searchsorted(t - radius)
    ends = t.searchsorted(t + radius, side='right')
    return np.array([np.median(xy[i:j], axis=0) for i, j in zip(starts, ends)])


def still_frames(t, xy):
    quiet = np.zeros(len(t), dtype=bool)
    smooth = median_positions(t, xy, .16)
    centers = (np.clip(t, t[0]+2, t[-1]-2) if t[-1]-t[0] >= 4
               else np.full_like(t, (t[0]+t[-1])/2))
    for i, (lo, hi, near, far) in enumerate(zip(
            t.searchsorted(centers-2.001), t.searchsorted(centers+2.001, side='right'),
            t.searchsorted(t-.5), t.searchsorted(t+.5, side='right'))):
        region = smooth[lo:hi]
        if t[hi-1]-t[lo] < .95 or np.linalg.norm(np.ptp(region, axis=0)) > 18:
            continue
        edge = max(1, len(region)//4)
        drift = np.median(region[-edge:], axis=0) - np.median(region[:edge], axis=0)
        quiet[i] = np.linalg.norm(drift) <= 8 and np.linalg.norm(np.ptp(smooth[near:far], axis=0)) <= 18
    for lo, hi in runs(quiet):
        if t[hi-1]-t[lo] < .5:
            quiet[lo:hi] = False

    # Detect a short stationary core, then follow its edges around the same position.
    smooth = median_positions(t, xy, .12)
    i = 0
    while i < len(t):
        end = t.searchsorted(t[i]+1, side='right')
        core = smooth[i:end]
        if t[end-1]-t[i] < .9 or np.linalg.norm(np.ptp(core, axis=0)) > np.hypot(4, 2)+1e-8:
            i += 1
            continue
        anchor = np.median(core, axis=0)
        lo, hi = i, end
        while lo and np.linalg.norm(smooth[lo-1]-anchor) <= 4:
            lo -= 1
        while hi < len(t) and np.linalg.norm(smooth[hi]-anchor) <= 4:
            hi += 1
        quiet[lo:hi] = True
        i = hi
    spans = list(runs(quiet))
    for (_, end), (start, _) in zip(spans, spans[1:]):
        if t[start]-t[end-1] <= .8 and np.linalg.norm(np.ptp(smooth[end-1:start+1], axis=0)) <= 8:
            quiet[end:start] = True
    return quiet


def find_pauses(data, frame_width):
    events = []
    for segment, indices in groupby(range(len(data)), key=lambda i: data[i, 1]):
        if not segment:
            continue
        ids = list(indices)
        t = data[ids, 0]
        # Reference thresholds were checked at a frame width of 864 pixels.
        quiet = still_frames(t, data[ids, 2:4] * (864/frame_width))
        for lo, hi in runs(quiet):
            left = 'Смена состояния' if lo else ('Граница записи' if ids[0] == 0 else 'Разрыв')
            right = 'Смена состояния' if hi < len(ids) else ('Граница записи' if ids[-1] == len(data)-1 else 'Разрыв')
            events.append(Pause(t[lo], t[hi-1], left, right))
    return events


def selected_pauses(events, a, b):
    return [Pause(max(e.start, a), min(e.end, b),
                  e.left if e.start >= a else 'Граница интервала',
                  e.right if e.end <= b else 'Граница интервала')
            for e in events if e.start < b and e.end > a]


def observed_time(data, a, b):
    valid = (data[1:, 1] > 0) & (data[1:, 1] == data[:-1, 1])
    durations = np.minimum(data[1:, 0], b) - np.maximum(data[:-1, 0], a)
    return np.maximum(durations[valid], 0).sum()
