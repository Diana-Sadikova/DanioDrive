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

"""Настройка окружности в пикселях исходного кадра."""
import math
import tkinter as tk
from tkinter import ttk

from tracking import opened, reduced, ring


def first_frame(path):
    cap = opened(path)
    try:
        ok, frame = cap.read()
        if not ok:
            raise ValueError('Первый кадр не читается.')
        return frame
    finally:
        cap.release()


def initial_circle(frame):
    try:
        geometry = ring(frame)
        fallback = False
    except ValueError:
        h, w = reduced(frame).shape[:2]
        geometry = (w / 2, h / 2, h * .38)
        fallback = True
    scale = frame.shape[1] / 432
    return tuple(round(float(v * scale), 1) for v in geometry), fallback


def pixel_circle(fields, shape):
    try:
        x, y, r = (float(v.get().replace(',', '.')) for v in fields)
    except ValueError:
        raise ValueError('Введите числа для центра и радиуса.') from None
    h, w = shape
    if not (0 <= x < w and 0 <= y < h and 4 < r <= max(w, h) / 2):
        raise ValueError('Проверьте центр и радиус в пикселях кадра.')
    return x, y, r


def tracking_circle(pixels, width):
    return tuple(v * 432 / width for v in pixels)


def step_button(parent, symbol, command):
    return tk.Button(parent, text=symbol, width=2, repeatdelay=400, repeatinterval=75, command=command)


class RingControls(ttk.Frame):
    def __init__(self, parent, fields, shape, preview, note):
        super().__init__(parent)
        self.fields, self.shape, self.preview, self.note = fields, shape, preview, note
        ttk.Label(self, text='Контур 1, пикс.').pack(side='left')
        for index, (label, less, more) in enumerate((
                ('Центр X', '←', '→'), ('Центр Y', '↑', '↓'), ('Радиус', '−', '+'))):
            ttk.Label(self, text=label).pack(side='left', padx=(8, 2))
            self.arrow(less, index, -1)
            entry = ttk.Entry(self, textvariable=fields[index], width=7)
            entry.pack(side='left')
            entry.bind('<Return>', lambda event: preview())
            self.arrow(more, index, 1)
        ttk.Button(self, text='Показать контур', command=preview).pack(side='left', padx=5)

    def arrow(self, symbol, index, step):
        step_button(self, symbol, lambda: self.adjust(index, step)).pack(side='left')

    def adjust(self, index, step):
        shape = self.shape()
        if shape is None:
            return
        variable = self.fields[index]
        try:
            value = float(variable.get().replace(',', '.'))
            if not math.isfinite(value):
                raise ValueError
        except ValueError:
            self.note('Введите число в изменяемом поле.')
            return
        h, w = shape
        low, high = ((0, w - 1), (0, h - 1), (5, max(w, h) / 2))[index]
        adjusted = max(low, min(high, value + step))
        if (adjusted - value) * step > 0:
            variable.set(f'{adjusted:.15g}')
            self.note('Проверьте зелёный контур внутренней стенки перед обработкой.')
            self.preview()
