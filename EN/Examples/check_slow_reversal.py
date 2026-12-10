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

'Test reversal tolerance and the boundaries of a continuous swimming bout.'
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Components'))
from directions import classify_directions
from pauses import Pause
from turns import swim_turns


def candidate(gap, incoming, outgoing):
    times = np.array([0, .2, .2 + gap, .4 + gap])
    arc = incoming * np.array([0., 18., 20., 0.])
    pos = np.column_stack((100 * np.cos(arc / 100), 100 * np.sin(arc / 100)))
    return swim_turns(10, times, pos, arc, np.array([incoming, 0, outgoing]), 1.)


if __name__ == '__main__':
    for sign in (-1, 1):
        for gap in (.2, .5, 1.004, 1.05):
            turn, = candidate(gap, sign, -sign)
            assert turn.frame == 12 and turn.incoming == sign
        assert not candidate(1.051, sign, -sign)
        assert not candidate(.7, sign, sign)

    # The same genuine reversal must not join swims across lost coordinates or a stop.
    t = np.arange(81) * .05
    angle = -abs(t - 2)
    xy = np.column_stack((100 * np.cos(angle), 100 * np.sin(angle)))
    track = np.column_stack((t, np.ones(len(t)), xy, np.r_[0, np.diff(t)],
                             np.r_[0, np.linalg.norm(np.diff(xy, axis=0), axis=1)]))
    def count(data, stops):
        return len(classify_directions(data, stops, (0., 0.), 864, include_turns=True)[1])
    assert count(track, []) == 1
    assert count(track, [Pause(1.9, 2.1, 'State change', 'State change')]) == 0
    track[40, 1:4] = [0, np.nan, np.nan]
    track[41:, 1] = 2
    assert count(track, []) == 0
    print('Verified both directions, tolerance limits, a pause and loss of tracking.')
