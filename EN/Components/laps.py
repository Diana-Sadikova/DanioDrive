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

'Complete laps and partial arcs within visible swimming bouts.'
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Arc:
    start: float
    end: float
    sign: int
    degrees: float
    full: bool


def directed_runs(angle, threshold):
    low=high=start=extreme=0
    sign=0
    for j in range(1,len(angle)):
        if not sign:
            if angle[j]<angle[low]:low=j
            if angle[j]>angle[high]:high=j
            if angle[high]-angle[low]>=threshold:
                sign=1 if low<high else -1
                start,extreme=(low,high) if sign==1 else (high,low)
        elif sign*(angle[j]-angle[extreme])>=0:
            extreme=j
        elif sign*(angle[extreme]-angle[j])>=threshold:
            yield start,extreme,sign
            start,extreme,sign=extreme,j,-sign
    if sign:yield start,extreme,sign


def measure_laps(data, swims, center, width, threshold=16):
    times=data[:,0]
    result=[]
    for swim in swims:
        first=max(0,times.searchsorted(swim.start,'right')-1)
        last=times.searchsorted(swim.end)
        ts=times[first:last+1]
        pos=data[first:last+1,2:4]-center
        radius=np.median(np.linalg.norm(pos,axis=1))
        if radius<=0:continue
        phase=np.unwrap(np.arctan2(pos[:,1],pos[:,0]))
        # Retain fractional frame times when the selected interval cuts a step.
        t=np.r_[swim.start,ts[(ts>swim.start)&(ts<swim.end)],swim.end]
        phase=np.interp(t,ts,phase)
        for lo,hi,sign in directed_runs(phase,threshold*width/(864*radius)):
            span=sign*(phase[lo:hi+1]-phase[lo])
            start=t[lo]
            revolutions=span[-1]/(2*np.pi)
            full=int(np.floor(revolutions+1e-12))
            for k in range(1,full+1):
                target=min(k*2*np.pi,span[-1])
                j=np.flatnonzero(span>=target)[0]
                fraction=(target-span[j-1])/(span[j]-span[j-1])
                end=t[lo+j-1]+fraction*(t[lo+j]-t[lo+j-1])
                result.append(Arc(start,end,sign,360.,True))
                start=end
            degrees=(revolutions-full)*360
            if degrees>1e-7:
                result.append(Arc(start,t[hi],sign,degrees,False))
    return result
