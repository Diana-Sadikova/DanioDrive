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

"""Устойчивая смена направления в пределах одного видимого заплыва."""
from dataclasses import dataclass
import cv2
import numpy as np


# Seconds allowed between confident, opposite directions within one observed swim.
MAX_TURN_TRANSITION_S = 1.05


@dataclass(frozen=True)
class Turn:
    frame: int
    time: float
    incoming: int
    sector: int
    side: str
    transition_s: float = 0.0


def crossing(branch, level):
    steps = np.flatnonzero((branch[:-1, 0] >= level) & (branch[1:, 0] < level))
    if len(steps):
        i = steps[0]
        a,b = branch[i:i+2]
        return a[1] + (b[1]-a[1])*(level-a[0])/(b[0]-a[0])


def turn_side(ts, pos, index, incoming, scale):
    lo, hi = ts.searchsorted(ts[index]-1), ts.searchsorted(ts[index]+1, 'right')
    if hi-lo < 9:return 'Не определена'
    radial = pos[index]
    radius = np.linalg.norm(radial)
    if radius == 0:return 'Не определена'
    tangent = incoming*np.array([-radial[1],radial[0]])/radius
    right = np.array([-tangent[1],tangent[0]])
    proj = (pos[lo:hi]-radial) @ np.stack([tangent,right],axis=1) * scale
    near = np.flatnonzero(abs(ts[lo:hi]-ts[index])<=.25)
    signs = []
    for sigma in (.8,1.6):
        size = 2*round(4*sigma)+1
        smooth = cv2.GaussianBlur(proj,(1,size),sigmaX=0,sigmaY=sigma,borderType=cv2.BORDER_REPLICATE)
        apex = near[np.argmax(smooth[near,0])]
        differences = []
        for depth in (6,10,14,18,22):
            level = smooth[apex,0]-depth
            entry = crossing(smooth[apex::-1],level)
            exit_y = crossing(smooth[apex:],level)
            if entry is not None and exit_y is not None:differences.append(exit_y-entry)
        if len(differences)<3:return 'Не определена'
        offsets=np.array(differences)
        median=np.median(offsets)
        if abs(median)<6 or np.min(np.sign(median)*offsets)<2:return 'Не определена'
        signs.append(np.sign(median))
    if signs[0]!=signs[1]:return 'Не определена'
    return 'Вправо' if signs[0]>0 else 'Влево'


def swim_turns(first, ts, pos, arc, direction, scale):
    result=[]
    edges=np.r_[0,np.flatnonzero(np.diff(direction))+1,len(direction)]
    previous=None
    for lo,hi in zip(edges,edges[1:]):
        sign=direction[lo]
        if not sign:continue
        if previous is not None:
            end,old=previous
            if old != sign and ts[lo] <= ts[end] + MAX_TURN_TRANSITION_S:
                apex=end+int(np.argmax(old*arc[end:lo+1]))
                x,y=pos[apex]
                sector=int(np.floor((np.degrees(np.arctan2(x,-y))+22.5)/45))%8
                result.append(Turn(first+apex,ts[apex],old,sector,turn_side(ts,pos,apex,old,scale),
                                   float(ts[lo]-ts[end])))
        previous=hi,sign
    return result
