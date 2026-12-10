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

"""Localise a dark, elongated body within the aligned ring search mask."""
import cv2
import numpy as np


class RingSilhouette:
    def __init__(self, mask):
        self.mask = mask
        self.span = np.sqrt(np.count_nonzero(mask))
        radius = max(3, round(.035 * self.span))
        diameter = 2 * radius + 1
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (diameter, diameter))
        self.opening = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self.edge_distance = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3)
        self.previous = None

    def locate(self, frame, reference, dx, dy):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (3, 5), .8, sigmaY=1.3)
        dark = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, self.kernel)
        values = dark[::3, ::3][self.mask[::3, ::3]]
        if not len(values):
            self.previous = None
            return None, False
        threshold = max(7, .27 * np.percentile(values, 99))
        residual = reference - gray
        broad_change = cv2.GaussianBlur(residual, (0, 0), max(3, .04 * self.span))
        change = np.maximum(residual - broad_change, 0)
        # A stationary fish can still have a dark silhouette. The second mask
        # separates moving bodies from dark wall edges that touch them.
        foreground = (dark >= threshold) & self.mask
        moving = self.mask & (dark >= .60 * threshold) & (change >= max(5, threshold * .7))
        h, w = self.mask.shape
        options = []
        for group, binary in enumerate((foreground, moving)):
            for score, (x, y) in self.components(binary, dark, change):
                if 0 <= x+dx < w and 0 <= y+dy < h:
                    options.append((score, (x, y), group))
        if not options:
            self.previous = None
            return None, False
        best, point, group = max(options, key=lambda item: item[0])
        self.previous = point
        agreement = any(other != group and score >= .35*best and
                        np.hypot(point[0]-x, point[1]-y) <= .04*self.span
                        for score, (x, y), other in options)
        return point, agreement

    def components(self, foreground, dark, temporal):
        binary = foreground.astype(np.uint8)
        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, self.opening)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
        for idx in range(1, count):
            x, y, w, h, area = stats[idx]
            if not max(8, .00035 * self.span**2) <= area <= .035 * self.span**2:
                continue
            roi = np.s_[y:y+h, x:x+w]
            region = labels[roi] == idx
            yy, xx = np.nonzero(region)
            covariance = np.cov(xx, yy, ddof=0)
            minor, major = np.sqrt(np.maximum(np.linalg.eigvalsh(covariance), .01))
            if major < 2 * minor or not .05 * self.span <= 4 * major <= .5 * self.span:
                continue
            padded = np.pad(region.astype(np.uint8), 1)
            distance_map = cv2.distanceTransform(padded, cv2.DIST_L2, 3)[1:-1, 1:-1]
            thickness = distance_map[yy, xx]
            yy += y
            xx += x
            if np.median(self.edge_distance[yy, xx]) < 2:
                continue
            strength = dark[yy, xx].astype(float)
            weights = strength * thickness**2
            point = (np.average(xx, weights=weights), np.average(yy, weights=weights))
            score = np.sqrt(area) * (np.mean(strength) + 2 * np.mean(temporal[yy, xx]))
            if self.previous is not None:
                distance = np.hypot(point[0] - self.previous[0], point[1] - self.previous[1])
                score *= 1 + np.exp(-.5 * (distance / (.1 * self.span))**2)
            yield score, point


def supported_short_run(times, agreement):
    """Keep only uninterrupted agreement within one already jump-limited run."""
    keep = np.zeros(len(times), dtype=bool)
    edges = np.diff(np.r_[False, agreement, False].astype(np.int8))
    for lo, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        if end-lo >= 3 and times[end-1]-times[lo] >= .10 - 1e-9:
            keep[lo:end] = True
    return keep
