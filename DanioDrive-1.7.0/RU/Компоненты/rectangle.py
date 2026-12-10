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

"""Four-corner arena geometry, foreground tracking and time spent in its zones."""
import csv
from dataclasses import dataclass

import cv2
import numpy as np
from waterline import Waterline


ZONE_NAMES = ('Центр', 'У стенок', 'В углах')
UNIT_CORNERS = np.float32([(0, 0), (1, 0), (1, 1), (0, 1)])


@dataclass
class Rectangle:
    corners: np.ndarray
    band_percent: float
    polarity: str
    fixed_camera: bool = False
    search_margin_px: float = 0
    dark_silhouette: bool = False

    @classmethod
    def create(cls, corners, width, height, band_percent=20, polarity='dark', *,
               fixed_camera=False, search_margin_px=0, dark_silhouette=False):
        points = np.asarray(corners, dtype=np.float32)
        if points.shape != (4, 2) or not np.isfinite(points).all():
            raise ValueError('Отметьте четыре угла арены по порядку вдоль её границы.')
        if (np.any(points < 0) or np.any(points > [width-1, height-1])
                or not cv2.isContourConvex(points) or cv2.contourArea(points) < 64
                or np.min(np.linalg.norm(points - np.roll(points, 1, axis=0), axis=1)) < 4):
            raise ValueError('Углы должны образовывать выпуклый четырёхугольник внутри кадра. Разметьте углы по периметру.')
        if not 0 < band_percent < 50:
            raise ValueError('Ширина полосы должна быть больше 0 и меньше 50 процентов.')
        if polarity not in ('dark', 'light'):
            raise ValueError('Выберите контраст рыбы относительно фона.')
        if not isinstance(dark_silhouette, bool) or (dark_silhouette and polarity != 'dark'):
            raise ValueError('Для поиска тёмного силуэта выберите «Темнее фона».')
        if not isinstance(fixed_camera, bool):
            raise ValueError('Неверный режим камеры.')
        if not np.isfinite(search_margin_px) or search_margin_px < 0:
            raise ValueError('Введите конечный неотрицательный запас поиска в пикселях.')
        return cls(points, float(band_percent), polarity, fixed_camera, float(search_margin_px), dark_silhouette)

    def metadata(self):
        return dict(arena='rectangle', corners_px=self.corners.tolist(),
                    band_percent=self.band_percent, polarity=self.polarity,
                    fixed_camera=self.fixed_camera, search_margin_px=self.search_margin_px,
                    dark_silhouette=self.dark_silhouette)

    def contour_mask(self, source_size, w, h):
        corners = self.corners * ([w, h] / np.asarray(source_size))
        mask = np.zeros((h, w), dtype=np.uint8)
        cv2.fillConvexPoly(mask, np.rint(corners).astype(np.int32), 255)
        return mask

    def padded_search_mask(self, width, height, small_width, small_height):
        outline = Waterline('polygon', tuple(self.corners.flat), self.search_margin_px)
        return outline.search_mask(width, height, small_width, small_height)

    def boundaries(self):
        band = self.band_percent / 100
        lines = []
        for edge in (band, 1-band):
            lines.extend([[(edge, 0), (edge, 1)], [(0, edge), (1, edge)]])
        inverse = cv2.getPerspectiveTransform(UNIT_CORNERS, self.corners)
        return cv2.perspectiveTransform(np.float32(lines), inverse)


class ArenaRegistration:
    """Use widely separated reference landmarks to compensate modest camera movement."""
    def __init__(self, first, corners, *, fixed_camera=False):
        if fixed_camera:
            self.fixed = True
            return
        self.reference = cv2.cvtColor(first, cv2.COLOR_BGR2GRAY)
        mask = np.zeros_like(self.reference)
        cv2.fillConvexPoly(mask, np.rint(corners).astype(np.int32), 255)
        self.extent = np.ptp(corners, axis=0)
        kernel = np.ones((17, 17), np.uint8)
        expanded = cv2.dilate(mask, kernel)
        rim = cv2.subtract(expanded, cv2.erode(mask, kernel))
        self.points = cv2.goodFeaturesToTrack(self.reference, 120, .01, 5, mask=rim)
        if self.points is None or not self.distributed(self.points):
            self.points = cv2.goodFeaturesToTrack(self.reference, 120, .01, 5, mask=expanded)
        self.fixed = self.points is None or not self.distributed(self.points)

    def distributed(self, points):
        points = points.reshape(-1, 2)
        return (len(points) >= 4 and np.all(np.ptp(points, axis=0) > self.extent * .36)
                and cv2.contourArea(cv2.convexHull(points)) > .09 * np.prod(self.extent))

    def align(self, frame):
        identity = np.eye(2, 3, dtype=np.float32)
        if self.fixed:
            return frame, identity
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        current, found, error = cv2.calcOpticalFlowPyrLK(self.reference, gray, self.points, None)
        if current is None:return None
        valid = found.ravel().astype(bool) & (error.ravel() < 28)
        ref = self.points[valid]
        if not self.distributed(ref):return None
        transform, inliers = cv2.estimateAffinePartial2D(ref, current[valid], ransacReprojThreshold=1.6)
        if transform is None or not self.distributed(ref[inliers.ravel().astype(bool)]):return None
        if not .85 < np.linalg.norm(transform[0, :2]) < 1.18:return None
        h,w = gray.shape
        aligned = cv2.warpAffine(frame, transform, (w,h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                 borderMode=cv2.BORDER_REPLICATE)
        return aligned, transform


class RectangleTracker:
    def __init__(self, arena, samples, source_size, search_mask=None):
        h, w = samples[0].shape[:2]
        corners = arena.corners * ([w, h] / np.asarray(source_size))
        self.corners = corners.astype(np.float32)
        self.mask = arena.contour_mask(source_size, w, h) if search_mask is None else search_mask
        self.custom_mask = search_mask is not None
        self.inside = self.mask.astype(bool)
        self.dark = arena.polarity == 'dark'
        gray = [cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) for frame in samples]
        self.background = np.percentile(gray, 95 if self.dark else 5, axis=0).astype(np.float32)
        self.area = np.count_nonzero(self.mask)
        self.previous = None

    def locate(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        diff = self.background - gray if self.dark else gray - self.background
        sample = diff[::3, ::3][self.inside[::3, ::3]]
        if not len(sample):
            sample = diff[self.inside]
        offset = np.median(sample)
        threshold = max(9, 4 * np.median(np.abs(sample - offset)),
                        .24 * (np.percentile(sample, 99.8) - offset))
        contrast = cv2.GaussianBlur(diff - offset, (3, 3), 0)
        foreground = ((contrast > threshold) & self.inside).astype(np.uint8)
        foreground = cv2.morphologyEx(foreground, cv2.MORPH_OPEN,
                                      cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3)))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(foreground, connectivity=8)
        best, best_score = None, 0
        for i in range(1, count):
            x, y, w, h, size = stats[i]
            if not max(4, self.area * .00006) <= size <= self.area * .25:
                continue
            component = labels[y:y+h, x:x+w] == i
            local_contrast = contrast[y:y+h, x:x+w]
            # A wall reflection can be larger than the fish but has a weaker core.
            # Weight the high-contrast interior for both the position and the choice of blob.
            padded = np.pad(component.astype(np.uint8),1)
            depth = cv2.distanceTransform(padded,cv2.DIST_L2,3)[1:-1,1:-1]
            core_contrast = np.percentile(local_contrast[component], 90)
            weights = depth * np.maximum(local_contrast - .6 * core_contrast, 0)**2
            moments = cv2.moments(weights)
            if moments['m00']<=0:continue
            center = np.array([x+moments['m10']/moments['m00'], y+moments['m01']/moments['m00']])
            if self.custom_mask:
                px, py = np.rint(center).astype(int)
                if not self.inside[py, px]:
                    continue
            elif cv2.pointPolygonTest(self.corners, tuple(center), False) < 0:
                continue
            score = np.sqrt(size) * core_contrast**2
            if self.previous is not None:
                score /= 1 + np.linalg.norm(center - self.previous) / 25
            if score > best_score:
                best, best_score = center, score
        self.previous = best
        return best


def zone_spans(data, arena):
    """Split connected image-space steps at the four projected zone boundaries."""
    transform = cv2.getPerspectiveTransform(arena.corners, UNIT_CORNERS)
    points = np.column_stack((data[:, 2:4], np.ones(len(data)))) @ transform.T
    band = arena.band_percent / 100
    boundaries = [points[:, axis] - edge * points[:, 2]
                  for axis in (0, 1) for edge in (band, 1-band)]
    observed = (data[1:, 1] > 0) & (data[1:, 1] == data[:-1, 1])
    spans = []
    for i in np.flatnonzero(observed):
        fractions = [0., 1.]
        for side in boundaries:
            before, after = side[i:i+2]
            if before * after < 0:
                fractions.append(before / (before - after))
        fractions = sorted(set(fractions))
        start, end = data[i:i+2, 0]
        for left, right in zip(fractions, fractions[1:]):
            point = points[i] + (points[i+1] - points[i]) * ((left+right)/2)
            uv = point[:2] / point[2]
            # Boundary points belong to the peripheral band, including a stop on its edge.
            zone = np.count_nonzero((uv <= band + 1e-9) | (uv >= 1-band-1e-9))
            spans.append((start + (end-start)*left, start + (end-start)*right, zone))
    return np.asarray(spans, dtype=float).reshape(-1, 3)


def zone_times(spans, start, end):
    overlap = np.maximum(0, np.minimum(spans[:, 1], end) - np.maximum(spans[:, 0], start))
    return np.bincount(spans[:, 2].astype(int), weights=overlap, minlength=3)


def zone_transitions(spans, start, end):
    """Observed crossings on [start, end), excluding the first sighting after a gap."""
    previous, current = spans[:-1], spans[1:]
    joined = np.isclose(previous[:, 1], current[:, 0], rtol=0, atol=1e-9)
    changed = previous[:, 2] != current[:, 2]
    inside = (current[:, 0] >= start) & (current[:, 0] < end)
    return np.column_stack((current[:, 0], previous[:, 2], current[:, 2]))[joined & changed & inside]


def write_transitions(path, spans, start, end):
    with open(path, 'w', encoding='utf-8-sig', newline='') as file:
        writer = csv.writer(file, delimiter=';')
        writer.writerow(('Время от начала записи, с', 'Из зоны', 'В зону'))
        for time_s, before, after in zone_transitions(spans, start, end):
            writer.writerow((f'{time_s:.6f}'.replace('.', ','), ZONE_NAMES[int(before)], ZONE_NAMES[int(after)]))


def write_zones(path, spans, start, end, percent):
    totals = zone_times(spans, start, end)
    observed = totals.sum()
    def fmt(value):
        return f'{value:.6f}'.replace('.', ',')
    with open(path, 'w', encoding='utf-8-sig', newline='') as file:
        writer = csv.writer(file, delimiter=';')
        writer.writerow(('Зона', 'Время, с', 'Доля времени наблюдения, %', 'Наблюдение, с',
                         'Начало, с', 'Конец, с', 'Ширина полосы, % стороны'))
        for name, seconds in zip(ZONE_NAMES, totals):
            writer.writerow((name, fmt(seconds), fmt(100*seconds/observed) if observed else '',
                             fmt(observed), fmt(start), fmt(end), fmt(percent)))
