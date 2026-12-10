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

'Synthetic trajectories, the second contour and reopening a manual annotation.'
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Components'))
from rectangle import Rectangle
from square_turns import KINDS, SQUARE_BASELINE, load_square_baseline, save_square_baseline, square_turns
from turn_review import Review, YES
from waterline import Waterline, from_drag


def main():
    points = np.float32([[0,0],[1000,0],[1000,1000],[0,1000]])
    times = np.arange(0,3,.025)
    for corners in (points, points[::-1].copy()):
        arena = Rectangle.create(corners,1001,1001)
        for degrees, kind, side in [(0,None,None),(30,None,None),(60,'Turn','Right'),
                                    (-90,'Turn','Left'),(150,'Reversal','Right'),
                                    (180,'Reversal','Undetermined')]:
            angle=np.deg2rad(degrees)
            leg=np.maximum(0,times-1.5)
            data=np.column_stack((times,np.ones(len(times)),
                                  500+150*(np.minimum(times-1.5,0)+leg*np.cos(angle)),
                                  500+150*leg*np.sin(angle)))
            events=square_turns(data,arena)
            if kind is None:
                assert not events
                continue
            event,=events
            assert (event.kind,event.side)==(kind,side) and abs(event.angle-abs(degrees)) < .01
            gap=data.copy()
            gap[abs(times-1.5)<.06,1]=0
            assert not square_turns(gap,arena)
            gap=data.copy()
            gap[times>=1.5,0]+=.5
            assert not square_turns(gap,arena)
    with TemporaryDirectory() as tmp:
        folder=Path(tmp)
        save_square_baseline(folder,events)
        baseline=(folder/SQUARE_BASELINE).read_bytes()
        def reopen():
            return Review(folder,times,load_square_baseline(folder,times),{},square=True)
        review=reopen()
        review.record(f'a{event.frame+1}',event.frame-1,'Left',YES,KINDS[0])
        review.record('m10',9,'Right',YES,KINDS[1])
        review=reopen()
        manual, corrected=review.rows()
        assert (manual.kind,corrected.kind,corrected.frame)==('Reversal','Turn',event.frame-1)
        assert review.rows(True)[0].kind=='Reversal' and (folder/SQUARE_BASELINE).read_bytes()==baseline
        path=folder/'Report.csv'
        review.export(path,times[0],times[-1])
        with path.open(encoding='utf-8-sig') as f:
            rows=list(csv.reader(f,delimiter=';'))
        assert ['After manual review','1','1'] in rows and rows[-2][-1]==''
    for shape in ('polygon','ellipse'):
        line=Waterline(shape,from_drag(shape,(75,75),(25,25)),6)
        assert Waterline.restore(line.metadata())==line
        mask=line.search_mask(100,100,100,100)
        assert mask[50,80] and not mask[50,85]
        assert cv2.pointPolygonTest(line.points(),(80,50),True)<0
    print('Verified angles, both sides, reversal with unclear side, gaps, both contours and the manual report.')


if __name__=='__main__':
    main()
