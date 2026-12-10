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

"""Create a deterministic square-arena video and check the saved tracking outputs."""
import argparse
import csv
import json
from pathlib import Path
import sys

import cv2
import numpy as np

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Компоненты'))
from pauses import find_pauses
from rectangle import Rectangle, zone_spans, zone_times, zone_transitions
from tracking import analyse, track_array


CORNERS = [(20, 20), (299, 20), (299, 299), (20, 299)]
KEYFRAMES = [0, 18, 35, 65, 100, 135, 169]
X = [44, 110, 160, 160, 250, 279, 280]
Y = [44, 50, 160, 160, 160, 220, 277]
FPS = 20


def generate(path, light):
    floor, body = (46, 219) if light else (210, 44)
    background = np.full((320, 320, 3), 128, np.uint8)
    cv2.fillConvexPoly(background, np.int32(CORNERS), (floor,) * 3)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), FPS, (320, 320))
    if not writer.isOpened():
        raise RuntimeError(f'Не удалось создать {path}')
    truth = []
    try:
        for frame in range(KEYFRAMES[-1] + 1):
            x = round(np.interp(frame, KEYFRAMES, X))
            y = round(np.interp(frame, KEYFRAMES, Y))
            image = background.copy()
            visible = not 111 <= frame < 122
            if visible:
                cv2.fillConvexPoly(image, np.int32([(x-6,y), (x-13,y-3), (x-13,y+3)]), (body,)*3)
                cv2.ellipse(image, (x,y), (7,3), 0, 0, 360, (body,)*3, -1)
            writer.write(image)
            truth.append((x,y,visible))
    finally:
        writer.release()
    return np.asarray(truth)


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream, delimiter=';'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Папка для примера и результата проверки')
    parser.add_argument('--light', action='store_true', help='Светлая рыба на тёмном фоне')
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    video = args.directory / ('Квадрат — светлая модель.avi' if args.light else 'Квадрат — тёмная модель.avi')
    truth = generate(video, args.light)
    arena = Rectangle.create(CORNERS, 320, 320, 20, 'light' if args.light else 'dark')
    result = analyse(video, args.directory / 'Результаты', arena)
    rows = read_csv(result / 'Траектория.csv')
    data = track_array(rows)
    tracked = data[:,1] > 0
    visible = truth[:,2].astype(bool)
    assert len(data) == len(truth)
    assert np.all(tracked == visible), (tracked.sum(), visible.sum())
    error = np.linalg.norm(data[tracked,2:4] - truth[tracked,:2], axis=1)
    assert error.max() < 3, error.max()
    assert find_pauses(data, 320), 'Остановка не распознана'
    zones = read_csv(result / 'Зоны арены.csv')
    seconds = [float(row['Время, с'].replace(',', '.')) for row in zones]
    assert np.isclose(sum(seconds), data[:,4].sum()) and min(seconds) > 0
    crossings = read_csv(result / 'Переходы между зонами.csv')
    assert [(row['Из зоны'], row['В зону']) for row in crossings] == [
        ('В углах','У стенок'), ('У стенок','Центр'), ('Центр','У стенок'), ('У стенок','В углах')
    ]
    # Entry after a gap is a first sighting. A real crossing on an interval boundary
    # belongs to the interval beginning at that boundary.
    track = np.array([[0,1,35,35], [1,1,160,35], [2,0,0,0], [3,2,160,160], [4,2,160,160]])
    spans = zone_spans(track, arena)
    times = zone_times(spans,0,4)
    edges = zone_transitions(spans,0,4)
    assert np.isclose(times.sum(),2) and edges.shape==(1,3)
    assert tuple(edges[0,1:])==(2,1)
    cut=edges[0,0]
    assert not len(zone_transitions(spans,0,cut)) and len(zone_transitions(spans,cut,4))==1
    meta=json.loads((result/'Геометрия.json').read_text(encoding='utf-8'))
    print(f"{meta['program']} {meta['version']} | {len(data)} кадров, {tracked.sum()} с меткой, "
          f"максимальная ошибка {error.max():.2f} пикс. | {len(crossings)} переходов")
    print(result)


if __name__ == '__main__':
    main()
