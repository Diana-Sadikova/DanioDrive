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

"""Access edited pixels by decoded image ordinal, including AVI with misleading indexes."""
from collections import OrderedDict

import cv2

from tracking import opened


class OrderedFrames:
    def __init__(self,path,size):
        self.path = path
        self.cap = opened(path)
        self.next_index = 0
        self.cache = OrderedDict()
        self.limit = max(2,min(64,48*1024*1024//(size[0]*size[1]*3)))

    def read(self,index):
        if index in self.cache:
            return self.cache[index]
        if index < self.next_index:
            self.cap.release()
            self.cap = opened(self.path)
            self.next_index = 0
            self.cache.clear()
        while self.next_index <= index:
            if not self.cap.grab():
                return None
            ordinal = self.next_index
            self.next_index += 1
            if ordinal > index-self.limit:
                ok,image = self.cap.retrieve()
                if not ok:
                    return None
                self.cache[ordinal] = image
                if len(self.cache)>self.limit:
                    self.cache.popitem(last=False)
        return self.cache[index]

    def release(self):
        self.cap.release()
        self.cache.clear()


def inspect_source(path,preview_path,size,count,selected):
    """Compare real decoded images to saved review frames; ignore the source's frame-count header."""
    import numpy as np
    cap = opened(path)
    preview = None
    try:
        actual_size = tuple(int(cap.get(prop)) for prop in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT))
        if actual_size != size:
            raise ValueError('Размер исходного изображения отличается от результата.')
        preview = opened(preview_path)
        probes = {0,selected,count//2,count-1}
        ordinal = 0
        while cap.grab():
            if ordinal >= count:
                raise ValueError('В исходном файле больше изображений, чем строк траектории.')
            if ordinal in probes:
                ok,frame = cap.retrieve()
                preview.set(cv2.CAP_PROP_POS_FRAMES,ordinal)
                ok_review,reference = preview.read()
                if not ok or not ok_review:
                    raise ValueError(f'Не удалось сверить кадр {ordinal+1}.')
                # Exclude the clock; tolerate the MJPEG encoding and sparse overlay lines.
                crop = min(32,size[1]//4)
                images = [cv2.resize(im[crop:],(96,64),interpolation=cv2.INTER_AREA) for im in (frame,reference)]
                delta = cv2.absdiff(*images).max(axis=2)
                if np.mean(delta>24)>.12 or np.median(delta)>9:
                    raise ValueError('Содержимое исходного видео отличается от проверочного ролика.')
            ordinal += 1
        if ordinal != count:
            raise ValueError(f'Декодировано {ordinal} изображений, в траектории {count} строк.')
    finally:
        cap.release()
        if preview is not None:
            preview.release()
