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

'Contour 2 in first-frame coordinates.'
from dataclasses import dataclass
import cv2
import numpy as np


@dataclass(frozen=True)
class Waterline:
    shape: str
    coords: tuple
    margin: float

    def __post_init__(self):
        values = np.asarray(self.coords, dtype=float)
        if not np.isfinite(values).all() or not np.isfinite(self.margin) or self.margin < 0:
            raise ValueError('Enter finite coordinates and a nonnegative margin in pixels.')
        if self.shape == 'ellipse':
            if values.shape != (4,) or min(values[2:]) < 2:
                raise ValueError('Ellipse radii must be at least two pixels.')
        elif self.shape == 'polygon' and values.shape == (8,):
            poly = values.astype('float32').reshape(4, 2)
            if not cv2.isContourConvex(poly) or cv2.contourArea(poly) < 16:
                raise ValueError('The four corners of Contour 2 must follow the perimeter of a convex polygon.')
        else:
            raise ValueError('Unknown shape for Contour 2.')

    def points(self):
        if self.shape == 'polygon':
            return np.float32(self.coords).reshape(4, 2)
        x, y, rx, ry = self.coords
        a = np.arange(360)*np.pi/180
        return np.column_stack((x+rx*np.cos(a), y+ry*np.sin(a))).astype('float32')

    def metadata(self):
        return dict(shape=self.shape, coords_px=list(self.coords), search_margin_px=self.margin)

    @classmethod
    def restore(cls, meta):
        return cls(meta['shape'], tuple(meta['coords_px']), meta['search_margin_px']) if meta else None

    def search_mask(self, width, height, small_width, small_height):
        # Pad in original image pixels before scaling; a contour can extend off screen.
        mask = np.zeros((height, width), np.uint8)
        cv2.fillConvexPoly(mask, np.rint(self.points()).astype('int32'), 255)
        if not mask.any():
            raise ValueError('Contour 2 falls outside the frame.')
        if self.margin > 0:
            distance = cv2.distanceTransform(255-mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
            mask = np.uint8(distance <= self.margin)*255
        return cv2.resize(mask, (small_width, small_height), interpolation=cv2.INTER_NEAREST_EXACT)


def from_drag(shape, start, end):
    x0, x1 = sorted((start[0], end[0]))
    y0, y1 = sorted((start[1], end[1]))
    if shape == 'ellipse':
        return ((x0+x1)/2, (y0+y1)/2, (x1-x0)/2, (y1-y0)/2)
    return (x0, y0, x1, y0, x1, y1, x0, y1)
