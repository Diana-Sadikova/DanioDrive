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

'Distances from stabilized fish positions to arena wall contours.'
from result_language import result_path
import cv2
import numpy as np
import json

from tracking import opened, ring


def fit_wall(gray, center, radii):
    from scipy.ndimage import gaussian_filter1d, median_filter
    from scipy.optimize import least_squares
    angles=np.deg2rad(np.arange(360))
    unit=np.column_stack((np.cos(angles),np.sin(angles)))
    xs=center[0]+unit[:,0,None]*radii
    ys=center[1]+unit[:,1,None]*radii
    profiles=cv2.remap(gray,xs.astype('f'),ys.astype('f'),cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    grad=np.gradient(gaussian_filter1d(profiles.astype(float),1.2,axis=1),axis=1)
    strength=abs(median_filter(grad,size=(9,1),mode='wrap'))
    peak=strength.argmax(axis=1)
    pts=center+unit*radii[peak,None]
    h,w=gray.shape
    valid=((pts[:,0]>8)&(pts[:,0]<w-8)&(pts[:,1]>8)&(pts[:,1]<h-8)&
           (strength[np.arange(len(unit)),peak]>1)&(peak>0)&(peak<len(radii)-1))
    if valid.sum()<75 or np.count_nonzero(valid.reshape(8,-1).sum(axis=1)>=5)<5:return None
    points=pts[valid]
    def residual(model):
        x,y,rx,ry=model
        return (np.hypot((points[:,0]-x)/rx,(points[:,1]-y)/ry)-1)*(rx+ry)/2
    radius=radii.mean()
    model=least_squares(residual,[*center,radius,radius],loss='soft_l1',f_scale=1.1).x
    if (np.median(abs(residual(model)))>radius*.022 or
        np.linalg.norm(model[:2]-center)>.15*radius or
        np.any(abs(model[2:]/radius-1)>.13)):return None
    return model


def distances(points,model):
    x,y=(points-model[:,:2]).T
    a,b=model[:,2:].T
    theta=np.arctan2(a*y,b*x)
    for _ in range(5):
        c,s=np.cos(theta),np.sin(theta)
        f=(b*b-a*a)*s*c+a*x*s-b*y*c
        df=(b*b-a*a)*(c*c-s*s)+a*x*c+b*y*s
        theta-=np.divide(f,df,out=np.zeros_like(f),where=abs(df)>1e-8)
    return np.hypot(x-a*np.cos(theta),y-b*np.sin(theta))


def fit_tick_ends(gray, center, radius):
    """Fit the outer limit of the dark ticks indicated on the fourth recording."""
    from scipy.ndimage import gaussian_filter1d
    from scipy.optimize import least_squares
    angle=np.arange(1440)*np.pi/720
    unit=np.column_stack((np.cos(angle),np.sin(angle)))
    radii=radius*np.linspace(1.10,1.37,55)
    x=center[0]+unit[:,0,None]*radii
    y=center[1]+unit[:,1,None]*radii
    image=cv2.remap(gray,x.astype('f'),y.astype('f'),cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    # Within each 10-degree sector, ticks are darker than the gaps between them.
    strips=image.reshape(36,40,-1)
    light,dark=np.percentile(strips,[70,10],axis=1)
    contrast=gaussian_filter1d(light-dark,1.7,axis=1)
    points=[]
    for i,profile in enumerate(contrast):
        mid=40*i+20
        if not (4<x[mid,-1]<gray.shape[1]-4 and 4<y[mid,-1]<gray.shape[0]-4):continue
        base=np.median(profile[-8:])
        signal=np.median(profile[4:15])-base
        if signal<12:continue
        limit=base+.24*signal
        crossings=np.flatnonzero((profile[:-1]>=limit)&(profile[1:]<limit))
        for j in crossings:
            if j<14 or j>46 or np.any(profile[j+1:j+5]>limit):continue
            fraction=(profile[j]-limit)/(profile[j]-profile[j+1])
            points.append(center+unit[mid]*(radii[j]+fraction*(radii[j+1]-radii[j])))
            break
    if len(points)<15:return None
    pts=np.array(points)
    quadrants=(pts>center).astype(int)
    if len(np.unique(quadrants,axis=0))<4:return None
    def residual(model):
        cx,cy,a,b=model
        return (np.hypot((pts[:,0]-cx)/a,(pts[:,1]-cy)/b)-1)*(a+b)/2
    model=least_squares(residual,[*center,radius*1.24,radius*1.24],loss='soft_l1',f_scale=radius*.008).x
    if (np.median(abs(residual(model)))>radius*.022 or np.linalg.norm(model[:2]-center)>radius*.1
            or np.any((model[2:]<radius*1.12)|(model[2:]>radius*1.36))):return None
    return model


def measure_walls(path,data,shifts,center,*,check_outer=False):
    geometry_file=result_path(path.parent, 'Geometry.json')
    geometry=json.loads(geometry_file.read_text(encoding='utf-8')) if geometry_file.is_file() else {}
    if geometry.get('contour_2'):
        outer=np.asarray(geometry['contour_2']['coords_px'],dtype=float)
        inner_distance=abs(np.linalg.norm(data[:,2:4]-center,axis=1)-geometry['radius_px'])
        outer_distance=distances(data[:,2:4],np.broadcast_to(outer,(len(data),4)))
        outside=np.linalg.norm((data[:,2:4]-outer[:2])/outer[2:],axis=1)>1
        signed=np.where(outside,outer_distance,-outer_distance)
        cap=opened(path)
        try:
            ok,preview=cap.read()
            if not ok:preview=None
        finally:cap.release()
        diff=inner_distance-outer_distance
        return (diff,preview,signed) if check_outer else (diff,preview)
    times=data[:,0]
    targets=np.r_[np.arange(0,min(15,times[-1]),.25),np.arange(15,times[-1],3),times[-1]]
    ids=np.unique(times.searchsorted(targets))
    valid=np.flatnonzero(np.isfinite(shifts).all(axis=1))
    if not len(valid):raise ValueError('No observed coordinates.')
    shift=np.column_stack([np.interp(times,times[valid],shifts[valid,k]) for k in range(2)])
    samples=np.full((len(ids),2,4),np.nan)
    marks_file=result_path(path.parent, 'Outer wall marks.json')
    marks=None
    if marks_file.is_file():
        marks=np.asarray(json.loads(marks_file.read_text(encoding='utf-8-sig'))['points'],dtype=float)
        if marks.shape!=(2,2) or not np.isfinite(marks).all():raise ValueError('Check the coordinates of the two wall marks.')
    correction=np.zeros(4)
    cap=opened(path)
    try:
        for j,i in enumerate(ids):
            cap.set(cv2.CAP_PROP_POS_FRAMES,int(i))
            ok,frame=cap.read()
            if not ok:
                if j==0:raise ValueError('Cannot read the first frame of the tracking preview.')
                continue
            if j==0:
                first=frame.copy()
                radius=ring(frame)[2]*frame.shape[1]/432
            gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
            frame_center=center+shift[i]
            inner=fit_wall(gray,frame_center,np.arange(round(.955*radius),round(1.085*radius)+1))
            outer=fit_tick_ends(gray,frame_center,radius)
            if j==0 and marks is not None:
                from scipy.optimize import minimize
                if outer is None:raise ValueError('Cannot align the first-frame contour to the marks.')
                def constraints(delta):
                    cx,cy,a,b=outer+delta
                    return ((marks[:,0]-cx)/a)**2+((marks[:,1]-cy)/b)**2-1
                fitted=minimize(lambda delta: np.dot(delta,delta),correction,method='SLSQP',
                                constraints={'type':'eq','fun':constraints},options={'ftol':1e-12})
                if not fitted.success or np.max(abs(fitted.x))>.08*radius:
                    raise ValueError('The marks are inconsistent with the boundary detected from the tick marks.')
                correction=fitted.x
            if outer is not None:outer=outer+correction
            for k,model in enumerate((inner,outer)):
                if model is not None:
                    model[:2]-=shift[i]
                    samples[j,k]=model
    finally:cap.release()
    good=np.isfinite(samples).all(axis=(1,2))
    if not good.any():raise ValueError('Both walls could not be detected reliably in the reference frames.')
    distance=[]
    for k in range(2):
        model=np.column_stack([np.interp(times,times[ids],samples[:,k,col]) for col in range(4)])
        distance.append(distances(data[:,2:4],model))
    if check_outer:
        outside=np.linalg.norm((data[:,2:4]-model[:,:2])/model[:,2:],axis=1)>1
        signed_outer=np.where(outside,distance[1],-distance[1])
    diff=distance[0]-distance[1]
    preview=None
    if good[0]:
        preview=first
        for model,color in zip(samples[0],((80,235,95),(40,170,255))):
            cv2.ellipse(preview,tuple(np.rint(model[:2]+shift[0]).astype(int)),tuple(np.rint(model[2:]).astype(int)),0,0,360,color,2,cv2.LINE_AA)
    return (diff,preview,signed_outer) if check_outer else (diff,preview)


def wall_times(data,diff,swims):
    times=data[:,0]
    inner=known=0.
    for swim in swims:
        first=max(0,times.searchsorted(swim.start,'right')-1)
        last=times.searchsorted(swim.end)
        t0,t1=times[first:last],times[first+1:last+1]
        d0,d1=diff[first:last],diff[first+1:last+1]
        lo=np.maximum(swim.start,t0)
        hi=np.minimum(swim.end,t1)
        valid=np.isfinite(d0)&np.isfinite(d1)
        slope=(d1[valid]-d0[valid])/(t1[valid]-t0[valid])
        left=d0[valid]+slope*(lo[valid]-t0[valid])
        right=d0[valid]+slope*(hi[valid]-t0[valid])
        dt=(hi-lo)[valid]
        fraction=(left<=0).astype(float)
        cross=(left<=0)!=(right<=0)
        fraction[cross]=np.minimum(left[cross],right[cross])/-abs(right[cross]-left[cross])
        inner+=np.dot(dt,fraction)
        known+=dt.sum()
    total=sum(s.duration for s in swims)
    return inner,max(0,known-inner),max(0,total-known)
