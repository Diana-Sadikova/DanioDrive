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

"""Проверка сохранения исходных результатов и повторного открытия ручных отметок."""
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Компоненты'))
from turn_review import BASELINE, DATABASE, NO, SIDES, UNSURE, YES, Review, linked_result, load_baseline, save_baseline, summary
from turns import Turn


def check(folder):
    times = np.arange(100) / 25
    turns = [Turn(10, times[10], 1, 3, SIDES[2], .4),
             Turn(35, times[35], -1, 2, SIDES[0], .76)]
    save_baseline(folder, turns)
    initial = (folder / BASELINE).read_bytes()
    def reopen():
        return Review(folder, times, load_baseline(folder, times), {})
    review = reopen()
    assert summary(review.rows()) == (1,0,0,1,1)
    assert len([r for r in review.rows() if r.pending]) == 2
    assert not (folder / DATABASE).exists()
    concurrent = reopen()
    review.record('a11', 10, SIDES[1], YES)
    review.record('a36', 36, SIDES[0], YES)
    for frame in (40,43,50):
        review.record(f'm{frame+1}', frame, SIDES[2], YES)
    assert summary(reopen().rows()) == (5,1,1,3,0)
    try:
        concurrent.record('a36', 35, SIDES[2], NO)
    except ValueError:
        pass
    else:
        raise AssertionError('Устаревшее окно затёрло изменения')
    review = reopen()
    review.record('a36', 35, SIDES[0], UNSURE)
    review.change({'m44':None,'a11':(10,SIDES[2],NO)})
    assert summary(reopen().rows()) == (2,0,0,2,1)
    review.change({'a11':None})
    assert summary(reopen().rows()) == (3,0,0,3,1)
    for auto in (True,False):
        export_folder = folder/'отчёты'
        export_folder.mkdir(exist_ok=True)
        path = export_folder/'отчёт.csv'
        review.export(path, times[10], times[50], auto)
        assert linked_result(path) == (folder.resolve(), review.identity, (times[10],times[50]))
        with path.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.reader(f,delimiter=';'))
        assert ['Автоматически','1','0','0','1','1'] in rows
        assert (['С ручной проверкой','3','0','0','3','1'] in rows) != auto
    assert (folder / BASELINE).read_bytes() == initial
    assert summary(reopen().rows(True)) == (1,0,0,1,1)
    print('Проверены обе причины неопределённости, несколько отметок, сохранение и повторное открытие.')


if __name__ == '__main__':
    with TemporaryDirectory() as directory:
        check(Path(directory))
