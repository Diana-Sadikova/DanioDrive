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

'Single-zebrafish tracking in annular and square arenas.'
import csv
import json
import math
import os
from pathlib import Path
from windows_paths import io_path
import shutil
from uuid import uuid4
from datetime import datetime

import cv2
import numpy as np
from rectangle import ArenaRegistration, Rectangle, RectangleTracker, zone_spans, write_zones, write_transitions
from release import APP_NAME, VERSION
from turn_review import PATCH_VIDEO, patch_size, patch_at, save_baseline
from directions import classify_directions
from pauses import find_pauses
from square_turns import square_turns, save_square_baseline
from ring_silhouette import RingSilhouette, supported_short_run

cv2.setNumThreads(2)
def opened(path):
    cap=cv2.VideoCapture(str(io_path(path)))
    if not cap.isOpened():
        cap.release()
        raise ValueError('Cannot open video: '+str(path))
    return cap

def reduced(frame):
    h,w=frame.shape[:2]
    return cv2.resize(frame,(432,round(h*432/w)),interpolation=cv2.INTER_AREA)

def ring(frame):
    gray=cv2.cvtColor(reduced(frame),cv2.COLOR_BGR2GRAY)
    h,w=gray.shape
    candidates=cv2.HoughCircles(cv2.GaussianBlur(gray,(5,5),1),cv2.HOUGH_GRADIENT,1,8,param1=65,param2=20,minRadius=int(h*.29),maxRadius=int(h*.46))
    if candidates is None:raise ValueError('Cannot detect the inner circle. Check the first frame.')
    a=np.arange(0,2*np.pi,.035)
    scores=[]
    for x,y,r in candidates[0]:
        inside=gray[np.clip(np.rint(y+(r-3)*np.sin(a)).astype(int),0,h-1),np.clip(np.rint(x+(r-3)*np.cos(a)).astype(int),0,w-1)]
        outside=gray[np.clip(np.rint(y+(r+3)*np.sin(a)).astype(int),0,h-1),np.clip(np.rint(x+(r+3)*np.cos(a)).astype(int),0,w-1)]
        diff=inside.astype(float)-outside
        scores.append(np.mean(np.clip(diff,-15,45)))
    best=int(np.argmax(scores))
    if scores[best]<4:raise ValueError('The inner-wall contour has low contrast.')
    cx,cy,r0=candidates[0,best]
    # Refine the outer edge of the central insert across many radial profiles.
    direction=np.linspace(0,2*np.pi,120,endpoint=False)
    ux,uy=np.cos(direction),np.sin(direction)
    offsets=np.arange(-14,15,2)
    xs,ys,rs=np.meshgrid(cx+offsets,cy+offsets,r0+offsets,indexing='ij')
    X,Y,R=[v.reshape(-1,1) for v in (xs,ys,rs)]
    def sample(radius):
        ix=np.clip(np.rint(X+radius*ux).astype(int),0,w-1)
        iy=np.clip(np.rint(Y+radius*uy).astype(int),0,h-1)
        return gray[iy,ix].astype(float)
    score=np.mean(np.clip(sample(R-2)-sample(R+2),-12,40),axis=1)
    j=int(np.argmax(score))
    return float(X[j,0]),float(Y[j,0]),float(R[j,0])

def features(frame):
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY).astype('float32')
    b,g,r=cv2.split(frame.astype('float32'))
    color=(g+r)*.5-b
    return gray-cv2.GaussianBlur(gray,(0,0),5),color-cv2.GaussianBlur(color,(0,0),7)

def track_array(rows):
    return np.array([[float(r['time_s']), int(r['segment'] or 0),
                      float(r['x_px'] or 'nan'), float(r['y_px'] or 'nan'),
                      float(r['dt_s'] or 0), float(r['step_px'] or 0)] for r in rows])

def recording_times(path, stamps, check):
    times = np.asarray(stamps)
    if np.isfinite(times).all() and np.all(np.diff(times) > 0):
        return times - times[0]
    error = 'Cannot verify consecutive frame timestamps.'
    if path.suffix.lower() != '.avi':
        raise ValueError(error)
    # Some H.264 AVIs have unordered presentation timestamps but a valid AVI
    # packet clock. Use DTS only for one picture per packet without reordering.
    import av
    packet_times = []
    with av.open(str(path)) as source:
        stream = source.streams.video[0]
        for packet in source.demux(stream):
            check()
            frames = packet.decode()
            if not packet.size and not frames:
                continue
            if (packet.dts is None or len(frames) != 1 or frames[0].pict_type not in (1, 2)
                    or stream.codec_context.has_b_frames):
                raise ValueError(error)
            packet_times.append(float(packet.dts * stream.time_base))
    times = np.asarray(packet_times)
    if len(times) != len(stamps) or not np.all(np.diff(times) > 0):
        raise ValueError(error)
    return times - times[0]

def ring_backgrounds(path, times, early, align, check, report, *, silhouette=False):
    # Choose actual frames by elapsed time. Container frame counts can include
    # empty time slots, especially in variable-rate AVI recordings.
    targets = np.linspace(times[0], times[-1], min(len(times), 60))
    right = np.searchsorted(times, targets).clip(0, len(times)-1)
    left = np.maximum(right-1, 0)
    indices = np.unique(np.where(targets-times[left] <= times[right]-targets, left, right))
    groups = np.array_split(indices, max(1, len(indices)//10))
    selected = {index: group for group, indices_ in enumerate(groups) for index in indices_}
    samples = [[] for group in groups]
    cap = opened(path)
    try:
        for index in range(len(times)):
            check()
            if not cap.grab():
                raise ValueError('Decoding failed while building the background.')
            if index in selected:
                ok, frame = cap.retrieve()
                if not ok:
                    raise ValueError('Decoding failed while building the background.')
                result = align(frame)
                if result is not None:
                    samples[selected[index]].append(result[0])
                report('Building background', 8+10*(index+1)/len(times))
    finally:
        cap.release()
    # A single picture in a local background can erase the fish in that picture.
    backgrounds = []
    for group in [early, *samples]:
        if group is not early and len(group) < 3:
            continue
        appearance = features(np.median(group, axis=0).astype('uint8'))
        if silhouette:
            gray = [cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY) for frame in group]
            reference = np.percentile(gray,80,axis=0).astype(np.float32)
            appearance = (*appearance, reference)
        backgrounds.append(appearance)
    return backgrounds

def analyse(path,root,circle,report=lambda msg,pct:None,cancel=lambda:False,*,result_name=None,contour2=None,
            ring_silhouette=False):
    path, root = io_path(path), io_path(root)
    root.mkdir(parents=True,exist_ok=True)
    tmp=root/('.danio-'+uuid4().hex)
    tmp.mkdir()
    cap=writer=patch_writer=None
    def check():
        if cancel():raise InterruptedError('Processing cancelled.')
    try:
        rectangular = isinstance(circle, Rectangle)
        if ring_silhouette and rectangular:
            raise ValueError('For a square arena, set the silhouette option in the square arena settings.')
        use_silhouette = circle.dark_silhouette if rectangular else ring_silhouette
        cap=opened(path)
        fps=cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps<=0:raise ValueError('Frame rate unavailable.')
        expected=max(1,int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
        ok,first=cap.read()
        if not ok:raise ValueError('Cannot read the first frame.')
        H,W=first.shape[:2];small=reduced(first);h,w=small.shape[:2]
        extra_mask = extra_points = None
        if contour2 is not None:
            if contour2.shape != ('polygon' if rectangular else 'ellipse'):
                raise ValueError('The shape of Contour 2 does not match the selected arena.')
            if rectangular and circle.search_margin_px:
                raise ValueError('With Contour 2 enabled, set the margin in the Contour 2 window.')
            extra_mask = contour2.search_mask(W,H,w,h)
            extra_points = contour2.points()
        elif rectangular and circle.search_margin_px:
            extra_mask = circle.padded_search_mask(W,H,w,h)
        if rectangular:
            registration=ArenaRegistration(small,(circle.corners*[w/W,h/H]).astype(np.float32),
                                           fixed_camera=circle.fixed_camera)
            frame_scale=np.array([W/w,H/h])
            overlay=np.vstack((circle.corners,circle.boundaries().reshape(-1,2)))/frame_scale
            transforms=[]
        ref=cv2.cvtColor(small,cv2.COLOR_BGR2GRAY).astype('float32')
        hann=cv2.createHanningWindow((w,h),cv2.CV_32F)
        def align(frame):
            f=reduced(frame)
            g=cv2.cvtColor(f,cv2.COLOR_BGR2GRAY).astype('float32')
            (dx,dy),response=cv2.phaseCorrelate(ref.copy(),g,hann)
            if response<.06 or abs(dx)>w*.12 or abs(dy)>h*.12:return None
            return cv2.warpAffine(f,np.float32([[1,0,-dx],[0,1,-dy]]),(w,h),borderMode=cv2.BORDER_REPLICATE),dx,dy
        long=[small];early=[small];n=1
        stamps=[cap.get(cv2.CAP_PROP_POS_MSEC)/1000]
        stride=max(1,round(expected/60))
        while cap.grab():
            check()
            stamps.append(cap.get(cv2.CAP_PROP_POS_MSEC)/1000)
            take_long=rectangular and not use_silhouette and n%stride==0 and len(long)<100
            take_early=(not rectangular or use_silhouette) and n<fps*7 and n%4==0
            if take_long or take_early:
                ok,f=cap.retrieve()
                if not ok:raise ValueError('Decoding failed while building the background.')
                aligned=registration.align(reduced(f)) if rectangular else align(f)
                if aligned:
                    if take_long:long.append(aligned[0])
                    if take_early:early.append(aligned[0])
            if n%96==0:report('Reading frames',min(8,8*n/expected))
            n+=1
        cap.release()
        if n<3:raise ValueError('Tracking requires at least three frames.')
        times=recording_times(path,stamps,check)
        if not rectangular:
            x,y,r=circle
            yy,xx=np.ogrid[:h,:w];rr=((xx-x)**2+(yy-y)**2)/r**2
            mask=(rr>.92)&((rr<2.25) if extra_mask is None else (extra_mask>0));sub=mask[::4,::4]
            if not sub.any():raise ValueError('There is no search area between the contours. Check their placement.')
            background_align = align
        elif use_silhouette:
            mask = (circle.contour_mask((W,H),w,h) if extra_mask is None else extra_mask).astype(bool)
            if not mask.any():
                raise ValueError('The outline contains no search area in the working frame.')
            background_align = lambda frame: registration.align(reduced(frame))
        else:
            tracker=RectangleTracker(circle,long,(W,H),extra_mask)
        if not rectangular or use_silhouette:
            backgrounds=ring_backgrounds(path,times,early,background_align,check,report,silhouette=use_silhouette)
            stride_bg = 4 if mask[::4,::4].any() else 1
            sub = mask[::stride_bg,::stride_bg]
            refs = [b[0][::stride_bg,::stride_bg][sub] for b in backgrounds]
            def nearest_background(v):
                sample = v[::stride_bg,::stride_bg][sub]
                return int(np.argmin([np.mean(abs(sample-b)) for b in refs]))
            silhouette=RingSilhouette(mask) if use_silhouette else None
            if use_silhouette:
                agreement=np.zeros(n,dtype=bool)
        cap=opened(path);records=[]
        for i in range(n):
            check();ok,f=cap.read()
            if not ok:raise ValueError('Reading stopped on the second pass at frame '+str(i+1))
            ti=times[i]
            if rectangular:
                aligned=registration.align(reduced(f))
                transform=aligned[1] if aligned is not None else None
                transforms.append(transform)
                point=None
                if aligned is not None:
                    im=aligned[0]
                    if use_silhouette:
                        k=nearest_background(features(im)[0])
                        point,agreement[i]=silhouette.locate(im,backgrounds[k][2],0,0)
                    else:
                        point=tracker.locate(im)
                if point is None:
                    if use_silhouette:
                        silhouette.previous=None
                    else:
                        tracker.previous=None
                    records.append((0,0,0,0,False))
                else:
                    camera_point=transform[:,:2]@point+transform[:,2]
                    in_frame=np.all(camera_point>=0) and np.all(camera_point<[w,h])
                    records.append((*point*frame_scale,*camera_point*frame_scale,in_frame))
                if i%32==0:report('Tracking fish',18+62*i/n)
                continue
            if i%32==0:report('Tracking fish',18+62*i/n)
            aligned=align(f)
            if aligned:
                im,dx,dy=aligned;v,c=features(im)
                k=nearest_background(v)
                if silhouette is not None:
                    point,agreement[i]=silhouette.locate(im,backgrounds[k][2],dx,dy)
                    if point is None:
                        records.append((0,0,0,0,False))
                    else:
                        px,py=point
                        records.append((px*W/w,py*H/h,(px+dx)*W/w,(py+dy)*H/h,True))
                    continue
                bv,bc=backgrounds[k]
                signal=np.maximum(bv-v,0)+1.5*np.maximum(c-bc,0)
                if ti-times[0]<15:signal+=1.5*np.maximum(c,0)
                signal=cv2.GaussianBlur(signal,(0,0),2.1)*mask
                _,score,_,(px,py)=cv2.minMaxLoc(signal)
                signal[max(0,py-10):py+11,max(0,px-10):px+11]=0
                good=score>=6 and (score-float(signal.max())>=1.5 or score>=15)
                records.append((px*W/w,py*H/h,(px+dx)*W/w,(py+dy)*H/h,good))
            else:
                if silhouette is not None:
                    silhouette.previous=None
                records.append((0,0,0,0,False))
        cap.release()
        a=np.array(records);valid=a[:,4].astype(bool)
        jumps=np.r_[False,np.linalg.norm(np.diff(a[:,:2],axis=0),axis=1)>60*W/864]
        starts=np.flatnonzero(valid & (np.r_[True,~valid[:-1]]|jumps))
        ends=np.flatnonzero(valid & (np.r_[~valid[1:],True]|np.r_[jumps[1:],False]))
        for lo,hi in zip(starts,ends):
            if times[hi]-times[lo]<.5:
                span=slice(lo,hi+1)
                valid[span]=supported_short_run(times[span],agreement[span]) if use_silhouette else False
        segments=np.cumsum(valid & (np.r_[True,~valid[:-1]]|jumps))*valid
        cap=opened(path)
        review_fps=(n-1)/times[-1]
        writer=cv2.VideoWriter(str(tmp/'Tracking preview.avi'),cv2.VideoWriter_fourcc(*'MJPG'),review_fps,(W,H))
        if not writer.isOpened():raise ValueError('Cannot create the tracking preview.')
        size = patch_size(W, H)
        empty_patch = np.zeros((size, size, 3), np.uint8)
        patch_writer = cv2.VideoWriter(str(tmp/PATCH_VIDEO), cv2.VideoWriter_fourcc(*'MJPG'),
                                       review_fps, (size, size))
        if not patch_writer.isOpened():
            raise ValueError('Cannot save unmarked frames for review.')
        with (tmp/'Trajectory.csv').open('w',encoding='utf-8-sig',newline='') as file:
            out=csv.writer(file,delimiter=';')
            out.writerow(['frame','time_s','segment','x_px','y_px','x_frame_px','y_frame_px','dt_s','step_px',
                          *(['Contour 2 — tracked position'] if contour2 else [])])
            for i in range(n):
                check();ok,f=cap.read()
                if not ok:raise ValueError('Cannot save all source frames.')
                connected=i>0 and segments[i] and segments[i]==segments[i-1]
                delta=times[i]-times[i-1] if connected else 0
                step=np.linalg.norm(a[i,:2]-a[i-1,:2]) if connected else 0
                location = []
                if contour2:
                    status = ''
                    if valid[i]:
                        d = cv2.pointPolygonTest(extra_points,tuple(a[i,:2]),True)
                        status = 'Outside contour' if d < -0.5 else ('Inside' if d > 0.5 else 'On contour')
                    location.append(status)
                out.writerow([i+1,f'{times[i]:.6f}',segments[i] or '',*[f'{v:.3f}' if valid[i] else '' for v in a[i,:4]],f'{delta:.6f}' if connected else '',f'{step:.5f}' if connected else '',*location])
                patch_writer.write(patch_at(f, *np.round(a[i,2:4],3), size) if valid[i] else empty_patch)
                if rectangular and transforms[i] is not None:
                    matrix=transforms[i]
                    lines=np.rint((overlay@matrix[:,:2].T+matrix[:,2])*frame_scale).astype(np.int32)
                    cv2.polylines(f,[lines[:4]],True,(90,200,100),1,cv2.LINE_AA)
                    for p,q in lines[4:].reshape(-1,2,2):cv2.line(f,p,q,(215,170,65),1,cv2.LINE_AA)
                if contour2 and (not rectangular or transforms[i] is not None):
                    if rectangular:
                        line = ((extra_points/frame_scale) @ matrix[:,:2].T+matrix[:,2])*frame_scale
                    elif records[i][4] or np.any(a[i,:4]):
                        shift = a[i,2:4]-a[i,:2]
                        line = extra_points+shift
                        cv2.circle(f, tuple(np.rint([x*W/w+shift[0],y*H/h+shift[1]]).astype(int)),
                                   round(r*W/w),(80,235,75),1,cv2.LINE_AA)
                    else:
                        line = None
                    if line is not None:
                        cv2.polylines(f,[np.rint(line).astype(np.int32)],True,(40,170,255),2,cv2.LINE_AA)
                if valid[i]:cv2.circle(f,tuple(np.rint(a[i,2:4]).astype(int)),max(6,round(13*W/864)),(65,235,70),2,cv2.LINE_AA)
                cv2.rectangle(f,(0,0),(245,29),(28,28,28),-1)
                cv2.putText(f,f'{int(times[i])//60}:{times[i]%60:06.3f}'+('' if valid[i] else '   GAP'),(7,21),0,.63,(255,255,255),1,cv2.LINE_AA)
                writer.write(f)
                if i%32==0:report('Saving video and coordinates',80+18*i/n)
        writer.release();writer=None;cap.release();cap=opened(tmp/'Tracking preview.avi')
        if int(cap.get(cv2.CAP_PROP_FRAME_COUNT))!=n or not cap.set(cv2.CAP_PROP_POS_FRAMES,n-1) or not cap.read()[0]:raise ValueError('The tracking preview is incomplete.')
        cap.release();check()
        if patch_writer is not None:
            patch_writer.release();patch_writer=None
            cap=opened(tmp/PATCH_VIDEO)
            if int(cap.get(cv2.CAP_PROP_FRAME_COUNT))!=n or not cap.set(cv2.CAP_PROP_POS_FRAMES,n-1) or not cap.read()[0]:
                raise ValueError('The unmarked review video is incomplete.')
            cap.release()
        if rectangular:
            geometry=circle.metadata()
            # Use the same precision as the saved track for reopening and interval exports.
            track=np.column_stack((np.round(times,6),segments,np.round(a[:,:2],3)))
            spans=zone_spans(track,circle)
            write_zones(tmp/'Arena zones.csv',spans,track[0,0],track[-1,0],circle.band_percent)
            write_transitions(tmp/'Zone transitions.csv',spans,track[0,0],track[-1,0])
            save_square_baseline(tmp, square_turns(track, circle))
        else:
            geometry={'ring_silhouette':ring_silhouette,'center_x_px': float(x*W/w), 'center_y_px': float(y*H/h),
                      'radius_px': float(r*W/w)}
            with (tmp/'Trajectory.csv').open(encoding='utf-8-sig', newline='') as stream:
                saved_track = track_array(csv.DictReader(stream, delimiter=';'))
            _, turns = classify_directions(saved_track, find_pauses(saved_track, W),
                                           (geometry['center_x_px'], geometry['center_y_px']), W, include_turns=True)
            save_baseline(tmp, turns)
        geometry.update(program=APP_NAME, version=VERSION, source_file=path.name,
                        arena='rectangle' if rectangular else 'ring', frame_width=W, frame_height=H)
        if contour2:
            geometry['contour_2'] = contour2.metadata()
        (tmp/'Geometry.json').write_text(json.dumps(geometry,ensure_ascii=False,indent=2),encoding='utf-8')
        dest=root/(result_name or (path.stem+' '+datetime.now().strftime('%Y-%m-%d %H-%M-%S-%f')))
        tmp.rename(dest);return dest
    finally:
        if cap:cap.release()
        if writer:writer.release()
        if patch_writer:patch_writer.release()
        if tmp.exists() and tmp.resolve().parent==root.resolve() and tmp.name.startswith('.danio-'):
            shutil.rmtree(tmp)
