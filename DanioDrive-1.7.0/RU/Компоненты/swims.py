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

"""Фрагменты плавания внутри непрерывных участков наблюдения."""
from dataclasses import dataclass

import numpy as np

from pauses import runs


@dataclass(frozen=True)
class Swim:
    start: float
    end: float
    path: float
    left: str
    right: str

    @property
    def duration(self):
        return self.end - self.start


def measure_swims(data, pauses, start, end):
    times, segments = data[:, 0], data[:, 1]
    quiet = np.zeros(len(data), dtype=bool)
    for pause in pauses:
        quiet[times.searchsorted(pause.start):times.searchsorted(pause.end, side='right')] = True
    connected = (segments[1:] > 0) & (segments[1:] == segments[:-1])
    moving = connected & ~quiet[:-1] & ~quiet[1:]
    cumulative = np.r_[0., np.cumsum(np.where(connected, data[1:, 5], 0.))]

    def boundary(i, neighbor):
        if not 0 <= neighbor < len(data):
            return 'Граница записи'
        if segments[i] != segments[neighbor]:
            return 'Разрыв'
        return 'Остановка'

    swims = []
    for first, last in runs(moving):
        lo, hi = max(start, times[first]), min(end, times[last])
        if hi <= lo:
            continue
        left = 'Граница интервала' if lo > times[first] else boundary(first, first-1)
        right = 'Граница интервала' if hi < times[last] else boundary(last, last+1)
        p, q = np.interp([lo, hi], times, cumulative)
        swims.append(Swim(lo, hi, q-p, left, right))
    # Between unlike states the time of transition within the frame step is unknown.
    transitions = connected & (quiet[:-1] != quiet[1:])
    overlap = np.maximum(0, np.minimum(end, times[1:]) - np.maximum(start, times[:-1]))
    return swims, overlap[transitions].sum()


@dataclass(frozen=True)
class SpeedPeak:
    start: float
    window: float
    path: float

    @property
    def speed(self):
        return self.path / self.window


def fastest_windows(data, swims, windows=(.5, 1., 2.)):
    """Maximum distance over each fixed duration inside a single visible swim."""
    times = data[:, 0]
    distance = np.cumsum(data[:, 5])
    peaks = []
    for window in windows:
        best = None
        for swim in swims:
            latest = swim.end - window
            if latest < swim.start:
                continue
            frames = times[times.searchsorted(swim.start):times.searchsorted(swim.end, 'right')]
            # Distance varies linearly until either window edge reaches a frame.
            starts = np.unique(np.clip(np.r_[swim.start, frames, frames-window, latest], swim.start, latest))
            paths = np.interp(starts+window, times, distance) - np.interp(starts, times, distance)
            i = paths.argmax()
            if best is None or paths[i] > best.path:
                best = SpeedPeak(starts[i], window, paths[i])
        if best is not None:
            peaks.append(best)
    return peaks
