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

'Batch processing for annular-arena recordings.'
import csv
from dataclasses import dataclass
from hashlib import sha256
from itertools import count
import json
import math
import msvcrt
from pathlib import Path
from windows_paths import io_path
import time

import cv2
import numpy as np
from PIL import Image

from directions import classify_directions, direction_totals
from laps import measure_laps
from pauses import find_pauses, observed_time
from ring_controls import initial_circle, tracking_circle
from sectors import NAMES, sector_spans, sector_times
from swims import measure_swims, fastest_windows
from tracking import analyse, opened, track_array
from release import VERSION
from waterline import Waterline


VIDEO_TYPES = {'.avi', '.wmv', '.mp4', '.mkv', '.mov'}
RESULT_FILES = ('Trajectory.csv', 'Geometry.json', 'Tracking preview.avi')


def token(value):
    return sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()[:16]


def signature(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def has_result(folder):
    return all((folder / name).is_file() for name in RESULT_FILES)


@dataclass
class Video:
    path: Path
    stamp: list | None = None
    size: tuple = (0, 0)
    weight: float = 1
    thumbnail: Image.Image | None = None
    circle: tuple | None = None
    fallback: bool = False
    reviewed: bool = False
    error: str = ''
    result: str = ''
    metrics: dict | None = None
    contour2: Waterline | None = None
    ring_silhouette: bool = False

    @property
    def pending(self):
        return self.thumbnail is not None and self.metrics is None

    def settings(self):
        return dict(stamp=self.stamp, circle=self.circle, fallback=self.fallback,
                    reviewed=self.reviewed, result=self.result, metrics=self.metrics,
                    contour_2=self.contour2.metadata() if self.contour2 else None, ring_silhouette=self.ring_silhouette)


def prepare(path, saved, directory):
    video = Video(path, stamp=signature(path))
    cap = opened(path)
    try:
        ok, frame = cap.read()
        if not ok:
            raise ValueError('Cannot read the first frame.')
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    finally:
        cap.release()
    h, w = frame.shape[:2]
    video.size = (w, h)
    video.weight = max(1, frames if math.isfinite(frames) else 1) * (.65 + .35 * w * h / (864 * 480))
    if saved.get('stamp') == video.stamp and saved.get('circle'):
        video.circle = tuple(saved['circle'])
        video.contour2 = Waterline.restore(saved.get('contour_2'))
        video.ring_silhouette = saved.get('ring_silhouette',False)
        video.reviewed = saved['reviewed']
        video.fallback = saved['fallback']
        name = saved.get('result')
        if name and Path(name).name == name and has_result(directory / name):
            video.result, video.metrics = name, saved.get('metrics')
    else:
        video.circle, video.fallback = initial_circle(frame)
    scale = min(184 / w, 112 / h, 1)
    small = cv2.resize(frame, (max(1, round(w * scale)), max(1, round(h * scale))),
                       interpolation=cv2.INTER_AREA)
    video.thumbnail = Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    return video


def metrics_for(folder, width):
    with (folder / RESULT_FILES[0]).open(encoding='utf-8-sig', newline='') as stream:
        data = track_array(csv.DictReader(stream, delimiter=';'))
    geo = json.loads((folder / RESULT_FILES[1]).read_text('utf-8'))
    center = (geo['center_x_px'], geo['center_y_px'])
    start, end = data[0, 0], data[-1, 0]
    observed = observed_time(data, start, end)
    path = data[:, 5].sum()
    pauses = find_pauses(data, width)
    quiet = sum(p.end - p.start for p in pauses)
    swims, transition = measure_swims(data, pauses, start, end)
    moving = sum(s.duration for s in swims)
    swim_path = sum(s.path for s in swims)
    labels, turns = classify_directions(data, pauses, center, width, include_turns=True)
    arcs = measure_laps(data, swims, center, width)
    measured = {
        'Duration, s': end - start, 'Observed time, s': observed,
        'Observed time, %': 100 * observed / (end - start), 'Distance, px': path,
        'Mean speed, px/s': path / observed if observed else None,
        'Time at rest, s': quiet, 'Rest, % of observed time': 100 * quiet / observed if observed else None,
        'Visible pause episodes': len(pauses), 'Observed pause onsets': sum(p.left == 'State change' for p in pauses),
        'Swimming time, s': moving, 'Transition time, s': transition, 'Swimming distance, px': swim_path,
        'Swimming speed, px/s': swim_path / moving if moving else None,
        'Visible swimming bouts': len(swims), 'Reversal candidates': len(turns),
        'Clockwise laps': sum(a.full and a.sign == 1 for a in arcs),
        'Counterclockwise laps': sum(a.full and a.sign == -1 for a in arcs)}
    for side in ('Right', 'Left', 'Undetermined'):
        measured['Trajectory-based side — ' + side.lower()] = sum(t.side == side for t in turns)
    for label, seconds, _ in direction_totals(data, labels, start, end):
        measured[label + ', s'] = seconds
    peaks = {p.window: p.speed for p in fastest_windows(data, swims)}
    for length in (.5, 1, 2):
        measured[f'Peak speed over {length:g} s, px/s'] = peaks.get(length)
    exposure = sector_times(sector_spans(data, center), start, end)
    for name, seconds in zip(NAMES, exposure):
        measured[f'Sector {name.lower()}, s'] = seconds
    return {key: (float(v) if isinstance(v, np.floating) else v) for key, v in measured.items()}


def process(video, directory, progress, cancelled):
    started = time.monotonic()
    new_result = False
    if signature(video.path) != video.stamp:
        raise ValueError('The source video has changed. Reopen the batch folder.')
    settings = [video.path.name, video.stamp, video.circle]
    if video.contour2:
        settings.append(video.contour2.metadata())
    if video.ring_silhouette:
        settings.append('ring_silhouette')
    identity = token(settings)
    stem = f'{video.path.stem[:48]} — {identity}'
    for revision in count(1):
        folder = directory / (stem if revision == 1 else f'{stem} ({revision})')
        if has_result(folder):
            break
        if not folder.exists():
            adjusted = tracking_circle(video.circle, video.size[0])
            folder = analyse(video.path, directory, adjusted, progress, cancelled, result_name=folder.name,
                             contour2=video.contour2,ring_silhouette=video.ring_silhouette)
            new_result = True
            break
    if signature(video.path) != video.stamp:
        raise ValueError('The video changed during processing. Reopen the batch folder.')
    if cancelled():
        raise InterruptedError()
    progress('Summary', 99)
    metrics = metrics_for(folder, video.size[0])
    metrics['Processing time, s'] = time.monotonic() - started if new_result else None
    return folder.name, metrics


class Series:
    def __init__(self, source, output):
        self.paths = sorted((p for p in source.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_TYPES),
                            key=lambda p: p.name.casefold())
        if not self.paths:
            raise ValueError('No WMV, AVI, MP4, MKV or MOV videos were found in this folder.')
        self.directory = io_path(output) / 'Batches' / f'{source.name[:45]} — {VERSION} — {token(str(source.resolve()).casefold())}'
        self.directory.mkdir(parents=True, exist_ok=True)
        # Windows releases this lock automatically if the program exits unexpectedly.
        self.lock = (self.directory / '.lock').open('a+b')
        self.lock.seek(0)
        try:
            msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as err:
            self.lock.close()
            raise ValueError('This batch is already open in another window.') from err
        self.state_path = self.directory / 'Batch settings.json'
        try:
            self.saved = json.loads(self.state_path.read_text('utf-8')) if self.state_path.exists() else {}
        except Exception:
            self.lock.close()
            raise

    def remember(self, video):
        self.saved[video.path.name] = video.settings()
        tmp = self.state_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.saved, ensure_ascii=False), encoding='utf-8')
        tmp.replace(self.state_path)

    def summary(self, videos):
        path = self.directory / 'Summary.csv'
        columns = ['Video', 'Status', 'Result folder', 'Center X, px', 'Center Y, px', 'Radius, px']
        metrics = next((v.metrics for v in videos if v.metrics is not None), {})
        tmp = path.with_suffix('.tmp')
        with tmp.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream, delimiter=';')
            writer.writerow(columns + list(metrics))
            for v in videos:
                status = 'Complete' if v.metrics is not None else v.error or 'Queued for processing'
                values = [v.path.name, status, v.result, *(v.circle or ('', '', ''))]
                values.extend((v.metrics or {}).get(k, '') for k in metrics)
                writer.writerow([f'{x:.6f}'.rstrip('0').rstrip('.')
                                 if isinstance(x, float) else x for x in values])
        tmp.replace(path)
        return path
