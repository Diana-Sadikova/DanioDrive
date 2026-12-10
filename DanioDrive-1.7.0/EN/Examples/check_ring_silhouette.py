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

"""Check position, exclusion by the ring mask, and a stationary dark fish."""
import sys
from pathlib import Path

import cv2
import numpy as np

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Components'))
from ring_silhouette import RingSilhouette, supported_short_run


def main():
    y, x = np.ogrid[:256, :320]
    radius = np.hypot(x - 160, y - 128)
    mask = (radius > 37) & (radius < 113)
    tracker = RingSilhouette(mask)
    empty = np.full((256, 320, 3), 160, np.uint8)
    cv2.ellipse(empty, (160, 128), (20, 5), 0, 0, 360, (20, 20, 20), -1)
    cv2.ellipse(empty, (22, 20), (15, 3), 30, 0, 360, (20, 20, 20), -1)
    reference = cv2.cvtColor(empty, cv2.COLOR_BGR2GRAY).astype(np.float32)
    assert tracker.locate(empty, reference, 0, 0)==(None,False)
    for angle in (0, 25, 50, 90):
        body = empty.copy()
        cv2.ellipse(body, (220, 130), (18, 4), angle, 0, 360, (68, 68, 68), -1)
        for background in (reference, cv2.cvtColor(body, cv2.COLOR_BGR2GRAY).astype(np.float32)):
            point,_ = tracker.locate(body, background, 0, 0)
            assert np.linalg.norm(np.asarray(point) - (220, 130)) < 1
    assert tracker.locate(body, reference, 500, 0)==(None,False)
    times = np.arange(8)/30
    agreement = [True, True, False, True, True, True, True, False]
    np.testing.assert_array_equal(supported_short_run(times, agreement),
                                  [False, False, False, True, True, True, True, False])
    print('Ring silhouette: dark body, stationary body, empty arena and excluded objects verified.')


if __name__ == '__main__':
    main()
