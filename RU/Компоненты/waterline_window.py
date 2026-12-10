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

"""Рисование и точная настройка второго контура."""
import tkinter as tk
from tkinter import ttk
from functools import partial
import numpy as np
from PIL import ImageTk
from ring_controls import step_button
from waterline import Waterline, from_drag


class WaterlineWindow(tk.Toplevel):
    def __init__(self, parent, image, shape, current, apply, reference=None):
        super().__init__(parent)
        self.title('Контур 2')
        self.transient(parent)
        self.image, self.shape, self.apply = image, shape, apply
        self.reference = reference
        self.origin = self.box = None
        self.geometry('820x670')
        ttk.Label(self, text='Протяните контур мышью по диагонали. Стрелки меняют координату на 1 пиксель исходного кадра. Удерживайте кнопку для нескольких шагов.', wraplength=720).pack(anchor='w', padx=8)
        self.canvas = tk.Canvas(self, bg='#202826', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda e: self.paint())
        self.canvas.bind('<ButtonPress-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        row = ttk.Frame(self)
        row.pack(pady=4)
        labels = ('Центр X','Центр Y','Радиус X','Радиус Y') if shape == 'ellipse' else ('X1','Y1','X2','Y2','X3','Y3','X4','Y4')
        self.fields = []
        for i, label in enumerate(labels):
            group = ttk.Frame(row)
            group.grid(row=i//4, column=i%4, padx=4, pady=1)
            ttk.Label(group, text=label).grid(row=0, column=0, columnspan=3)
            value = tk.StringVar(value=f'{current.coords[i]:.15g}' if current else '')
            self.fields.append(value)
            if shape == 'ellipse' and i >= 2:
                lower, higher = '−', '+'
            else:
                lower, higher = ('↑', '↓') if i%2 else ('←', '→')
            step_button(group, lower, partial(self.adjust, i, -1)).grid(row=1, column=0)
            entry = ttk.Entry(group, textvariable=value, width=7)
            entry.grid(row=1,column=1)
            entry.bind('<KeyRelease>', lambda e: self.overlay())
            step_button(group, higher, partial(self.adjust, i, 1)).grid(row=1, column=2)
        actions = ttk.Frame(self)
        actions.pack(pady=3)
        ttk.Label(actions, text='Запас поиска за линией, пикс.').pack(side='left')
        self.margin = tk.StringVar(value=f'{current.margin:g}' if current else '8')
        ttk.Entry(actions, textvariable=self.margin, width=5).pack(side='left', padx=4)
        for label, action in [('Применить', self.save), ('Убрать контур', lambda:self.finish(None)), ('Отмена', self.destroy)]:
            ttk.Button(actions, text=label, command=action).pack(side='left', padx=4)
        self.note = tk.StringVar()
        ttk.Label(self, textvariable=self.note).pack(anchor='w', padx=8)
        self.grab_set()

    def adjust(self, index, step):
        try:
            coords = [float(field.get().replace(',', '.')) for field in self.fields]
        except ValueError:
            self.note.set('Сначала нарисуйте контур или введите числовые координаты.')
            return
        coords[index] += step
        try:
            Waterline(self.shape, tuple(coords), 0)
        except ValueError as err:
            self.note.set(str(err))
            return
        self.fields[index].set(f'{coords[index]:.15g}')
        self.note.set('')
        self.overlay()

    def value(self):
        try:
            coords = tuple(float(v.get().replace(',', '.')) for v in self.fields)
            margin = float(self.margin.get().replace(',', '.'))
        except ValueError:
            raise ValueError('Нарисуйте контур или заполните все координаты и запас.') from None
        return Waterline(self.shape, coords, margin)

    def paint(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(w, h)<2:
            return
        image = self.image.copy()
        image.thumbnail((w,h))
        left, top = (w-image.width)//2, (h-image.height)//2
        self.box = (left, top, image.width/self.image.width, image.height/self.image.height)
        self.photo = ImageTk.PhotoImage(image)
        self.canvas.delete('all')
        self.canvas.create_image(left,top,image=self.photo,anchor='nw')
        if self.reference is not None:
            self.outline(self.reference, '#57e665', 'reference')
        self.overlay()

    def outline(self, points, color, tag):
        x,y,sx,sy = self.box
        points = np.vstack((points, points[0])) * (sx,sy) + (x,y)
        self.canvas.create_line(*points.ravel(), fill=color, width=2, tags=tag)

    def overlay(self):
        if self.box:
            self.canvas.delete('outer')
            try:
                contour = self.value()
            except ValueError:
                return
            self.outline(contour.points(), '#ffae38', 'outer')

    def point(self, event):
        x,y,sx,sy = self.box
        return tuple(np.clip(np.rint([(event.x-x)/sx,(event.y-y)/sy]),(0,0),np.array(self.image.size)-1))

    def press(self, event):
        if self.box:
            self.origin = self.point(event)

    def drag(self, event):
        if self.origin is not None:
            for field, value in zip(self.fields, from_drag(self.shape,self.origin,self.point(event))):
                field.set(f'{value:g}')
            self.overlay()

    def release(self, event):
        self.drag(event)
        self.origin = None

    def save(self):
        try:
            value = self.value()
            value.search_mask(*self.image.size, *self.image.size)
        except ValueError as err:
            self.note.set(str(err))
            return
        self.finish(value)

    def finish(self, value):
        self.apply(value)
        self.destroy()
