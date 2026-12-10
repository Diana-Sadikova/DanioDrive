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

"""Направление по кольцу для шагов между соседними кадрами плавания."""
import numpy as np

from swims import measure_swims
from turns import swim_turns


LABELS = ((1, 'По часовой стрелке'), (-1, 'Против часовой стрелки'), (0, 'Не определено'))


def classify_directions(data, pauses, center, width, *, include_turns=False):
    times = data[:, 0]
    labels = np.full(len(times)-1, -2, dtype=np.int8)
    turns = []
    swims, _ = measure_swims(data, pauses, times[0], times[-1])
    for swim in swims:
        first, last = times.searchsorted([swim.start, swim.end])
        ts = times[first:last+1]
        positions = data[first:last+1, 2:4]-center
        angle = np.unwrap(np.arctan2(positions[:, 1], positions[:, 0]))
        padded = np.pad(angle, 1, mode='edge')
        smooth = np.median(np.lib.stride_tricks.sliding_window_view(padded, 3), axis=1)
        # Reference pixel thresholds were checked on 864-pixel-wide frames.
        arc = smooth * np.median(np.linalg.norm(positions, axis=1)) * (864/width)
        mid = (ts[:-1]+ts[1:])/2
        change = np.interp(mid+.12, ts, arc) - np.interp(mid-.12, ts, arc)
        direction = np.where(abs(change)>=4, np.sign(change), 0).astype(np.int8)
        edges = np.r_[0, np.flatnonzero(np.diff(direction))+1, len(direction)]
        for lo, hi in zip(edges, edges[1:]):
            if abs(arc[hi]-arc[lo]) < 16 or ts[hi]-ts[lo] < .12:
                direction[lo:hi] = 0
        labels[first:last] = direction
        if include_turns:
            turns.extend(swim_turns(first, ts, positions, arc, direction, 864/width))
    return (labels, turns) if include_turns else labels


def direction_totals(data, labels, a, b):
    times = data[:, 0]
    duration = np.maximum(0, np.minimum(b, times[1:])-np.maximum(a, times[:-1]))
    distance = data[1:, 5] * duration / np.diff(times)
    return [(name, duration[labels==code].sum(), distance[labels==code].sum()) for code,name in LABELS]
