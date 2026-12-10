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

'Eight sectors relative to the ring center in the first frame.'
import math

import numpy as np


NAMES = ('Top', 'Top right', 'Right', 'Bottom right',
         'Bottom', 'Bottom left', 'Left', 'Top left')


def sector_spans(data, center):
    'Split step time according to the angular fraction on each side of a crossed boundary.'
    cx, cy = center
    angle = (np.degrees(np.arctan2(data[:, 2]-cx, cy-data[:, 3])) + 22.5) / 45
    valid = (data[1:, 1] > 0) & (data[1:, 1] == data[:-1, 1])
    spans = []
    for i in np.flatnonzero(valid):
        start, end = data[i:i+2, 0]
        x = angle[i]
        delta = (angle[i+1]-x+4) % 8 - 4
        lo, hi = sorted((x, x+delta))
        cuts = sorted((edge-x)/delta for edge in range(math.floor(lo)+1, math.ceil(hi)))
        prev = 0
        for fraction in [*cuts, 1]:
            sector = math.floor(x + delta*(prev+fraction)/2) % 8
            spans.append((start+(end-start)*prev, start+(end-start)*fraction, sector))
            prev = fraction
    return np.asarray(spans, dtype=float).reshape(-1, 3)


def sector_times(spans, start, end):
    weights = np.maximum(0, np.minimum(spans[:, 1], end)-np.maximum(spans[:, 0], start))
    return np.bincount(spans[:, 2].astype(int), weights, minlength=8)


def sector_entries(spans, min_residence=.12):
    """Count a crossing after sustained residence in the new sector."""
    if len(spans)==0:return np.empty((0,2))
    gaps=np.abs(spans[1:,0]-spans[:-1,1])>1e-8
    changes=(spans[1:,2]!=spans[:-1,2]) | gaps
    ends=np.r_[0,np.flatnonzero(changes)+1,len(spans)]
    previous=None
    entries=[]
    for lo,hi in zip(ends,ends[1:]):
        if lo and gaps[lo-1]:previous=None
        start,sector=spans[lo,[0,2]]
        if spans[hi-1,1]-start<min_residence:continue
        if previous is not None and sector!=previous:entries.append((start,sector))
        previous=sector
    return np.asarray(entries,dtype=float).reshape(-1,2)
