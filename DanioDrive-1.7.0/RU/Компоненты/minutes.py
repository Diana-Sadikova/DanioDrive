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

"""Поведение по минутам исходной записи и их долям в выбранном интервале."""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Minute:
    start: float
    end: float
    observed: float
    path: float
    quiet: float
    starts: int
    turns: int | None

    def values(self):
        def fmt(value):
            return '—' if value is None else f'{value:.3f}'.replace('.',',')
        obs=self.observed
        return (fmt(self.start),fmt(self.end),fmt(obs),fmt(self.path),
                fmt(self.path/obs if obs else None),fmt(self.quiet),
                fmt(100*self.quiet/obs if obs else None),self.starts,
                fmt(60*self.starts/obs if obs else None),
                '—' if self.turns is None else self.turns)


COLUMNS=('Начало, с','Конец, с','Видна, с','Путь, пикс.','Скорость, пикс./с',
         'Покой, с','Покой, %','Начала остановок','Начал/мин наблюдения','Развороты¹')


def by_minute(data, pauses, turns, start, end):
    times=data[:,0]
    bounds=np.r_[start,np.arange((int(start//60)+1)*60,end,60),end]
    connected=(data[1:,1]>0)&(data[1:,1]==data[:-1,1])
    def totals(steps):
        cumulative=np.r_[0.,np.cumsum(np.where(connected,steps,0.))]
        return np.diff(np.interp(bounds,times,cumulative))
    observed=totals(np.diff(times))
    paths=totals(data[1:,5])
    result=[]
    for i,(a,b) in enumerate(zip(bounds,bounds[1:])):
        def contains(t):
            return a<=t<b or (t==b and b==times[-1])
        quiet=sum(max(0.,min(b,p.end)-max(a,p.start)) for p in pauses)
        starts=sum(contains(p.start) for p in pauses if p.left=='Смена состояния')
        count=None if turns is None else sum(contains(e.time) for e in turns)
        result.append(Minute(a,b,observed[i],paths[i],quiet,starts,count))
    return result
