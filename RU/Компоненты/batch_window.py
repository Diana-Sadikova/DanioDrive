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

"""Обзор первых кадров, правка отдельных контуров и очередь обработки."""
import os
from windows_paths import shell_path
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
from PIL import Image, ImageDraw, ImageTk

from batch import Series, Video, prepare, process, signature
from processing_time import ProcessingTime, duration
from ring_controls import RingControls, first_frame, pixel_circle
from waterline import Waterline
from waterline_window import WaterlineWindow


def overlay(image, original_size, geometry, color, contour2=None):
    picture = image.copy()
    sx, sy = picture.width / original_size[0], picture.height / original_size[1]
    x, y, r = geometry
    ImageDraw.Draw(picture).ellipse(((x-r)*sx, (y-r)*sy, (x+r)*sx, (y+r)*sy),
                                    outline=color, width=2)
    if contour2:
        x,y,rx,ry=contour2.coords
        ImageDraw.Draw(picture).ellipse(((x-rx)*sx,(y-ry)*sy,(x+rx)*sx,(y+ry)*sy),outline='#ffaa35',width=2)
    return picture


class BatchWindow(tk.Toplevel):
    def __init__(self, parent, source, output):
        self.series = Series(source, output)
        super().__init__(parent)
        self.title(f'Серия видео — {source.name}')
        self.geometry('1000x720')
        self.minsize(750, 560)
        self.transient(parent)
        self.grab_set()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.videos = [Video(path) for path in self.series.paths]
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.phase = 'prepare'
        self.closing = False
        self.after_close = None
        self.index = None
        self.current_frame = None
        self.last_refresh = 0
        self.clock = self.item_clock = None
        self.total_work = self.finished_work = self.item_work = 0
        self.note = tk.StringVar(self, 'Подготовка первых кадров…')
        self.timing = tk.StringVar(self)
        self.editor_note = tk.StringVar(self)
        self.fields = [tk.StringVar(self) for _ in range(3)]

        self.overview = ttk.Frame(self, padding=10)
        self.overview.pack(fill='both', expand=True)
        ttk.Label(self.overview, text=f'Кольцевая дорожка · {source.name}', font=('Segoe UI', 14, 'bold')).pack(anchor='w')
        commands = ttk.Frame(self.overview)
        commands.pack(fill='x', pady=6)
        self.run_btn = ttk.Button(commands, text='Обработать все', command=self.start)
        self.edit_btn = ttk.Button(commands, text='Редактировать', command=self.edit_next)
        self.stop_btn = ttk.Button(commands, text='Остановить', command=self.cancel_run)
        self.folder_btn = ttk.Button(commands, text='Папка серии', command=lambda: os.startfile(shell_path(self.series.directory)))
        for widget in (self.run_btn, self.edit_btn, self.stop_btn, self.folder_btn):
            widget.pack(side='left', padx=(0, 6))
        ttk.Label(self.overview, textvariable=self.note, wraplength=720).pack(anchor='w')
        self.progress = ttk.Progressbar(self.overview, maximum=100)
        self.progress.pack(fill='x', pady=4)
        ttk.Label(self.overview, textvariable=self.timing, justify='left').pack(anchor='w')

        panel = ttk.Frame(self.overview)
        panel.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(panel, highlightthickness=0)
        scrollbar = ttk.Scrollbar(panel, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y')
        self.canvas.pack(fill='both', expand=True, side='left')
        self.grid_body = ttk.Frame(self.canvas)
        self.grid_window = self.canvas.create_window(0, 0, window=self.grid_body, anchor='nw')
        self.grid_body.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.cards = []
        self.columns = 0
        self.canvas.bind('<Configure>', self.layout)
        self.bind('<MouseWheel>', self.scroll)
        for i, video in enumerate(self.videos):
            card = ttk.Frame(self.grid_body, padding=4, relief='groove')
            title = ttk.Label(card, text=video.path.name, wraplength=182)
            picture = tk.Canvas(card, width=184, height=112, highlightthickness=0, bg='#202a29')
            status = ttk.Label(card, text='Ожидает', wraplength=182)
            for widget in (title, picture, status):
                widget.pack(anchor='w')
            for widget in (card, title, picture, status):
                widget.bind('<Button-1>', lambda e, idx=i: self.edit(idx))
            self.cards.append((card, picture, status))

        self.editor = ttk.Frame(self, padding=12)
        self.editor_title = ttk.Label(self.editor, font=('Segoe UI', 13, 'bold'))
        self.editor_title.pack(anchor='w')
        RingControls(self.editor, self.fields, self.editor_shape, self.draw_editor,
                     self.editor_note.set).pack(fill='x', pady=4)
        self.ring_silhouette=tk.BooleanVar(self,value=False)
        ttk.Checkbutton(self.editor,text='Искать тёмный силуэт рыбы',variable=self.ring_silhouette).pack(anchor='w')
        self.large = tk.Canvas(self.editor, highlightthickness=0, bg='#202a29')
        self.large.pack(fill='both', expand=True)
        self.large.bind('<Configure>', lambda e: self.draw_editor())
        ttk.Label(self.editor, textvariable=self.editor_note).pack(anchor='w', pady=3)
        nav = ttk.Frame(self.editor)
        nav.pack(fill='x')
        ttk.Button(nav,text='Контур 2…',command=self.edit_contour).pack(side='left',padx=4)
        self.prev_btn = ttk.Button(nav, text='Назад', command=lambda: self.advance(-1))
        self.next_btn = ttk.Button(nav, text='Далее', command=lambda: self.advance(1))
        for widget in (self.prev_btn, self.next_btn, ttk.Button(nav, text='К обзору', command=self.back)):
            widget.pack(side='left', padx=(0, 6))

        self.controls()
        self.poll_id = self.after(50, self.poll)
        threading.Thread(target=self.scan, daemon=True).start()

    def layout(self, event):
        self.canvas.itemconfigure(self.grid_window, width=event.width)
        columns = max(1, event.width // 204)
        if columns != self.columns:
            for i, (card, _, _) in enumerate(self.cards):
                card.grid(row=i // columns, column=i % columns, sticky='new', padx=3, pady=3)
            self.columns = columns

    def scroll(self, event):
        if self.index is None and event.delta:
            self.canvas.yview_scroll(-int(event.delta / 120) or (-1 if event.delta > 0 else 1), 'units')

    def scan(self):
        for i, path in enumerate(self.series.paths):
            if self.cancel.is_set():
                break
            try:
                item = prepare(path, self.series.saved.get(path.name, {}), self.series.directory)
            except Exception as err:
                item = Video(path, error=str(err))
            self.events.put(('preview', (i, item)))
        self.events.put(('scan_done', ()))

    def show_card(self, i):
        v = self.videos[i]
        _, canvas, label = self.cards[i]
        if v.thumbnail is not None:
            color = '#f3b742' if v.fallback and not v.reviewed else '#46ed68'
            photo = ImageTk.PhotoImage(overlay(v.thumbnail, v.size, v.circle, color, v.contour2), master=self)
            canvas.delete('all')
            canvas.create_image(92, 56, image=photo)
            canvas.photo = photo
        if v.error:
            text = v.error
        elif v.metrics is not None:
            text = f"Готово · наблюдение {v.metrics['Наблюдение, %']:.1f}%"
            elapsed = v.metrics.get('Время обработки, с')
            if elapsed is not None:
                text += f' · обработка {duration(elapsed)}'
        elif v.fallback and not v.reviewed:
            text = 'Контур приблизительный'
        else:
            text = 'Контур найден' if not v.reviewed else 'Просмотрено'
        if v.reviewed:
            text = '✓ ' + text
        label.configure(text=text)

    def controls(self):
        ready = self.phase == 'ready'
        waiting = sum(v.pending for v in self.videos)
        done = sum(v.metrics is not None for v in self.videos)
        self.run_btn.configure(text=f'{"Продолжить" if done else "Обработать все"} ({waiting})',
                               state='normal' if ready and waiting else 'disabled')
        self.edit_btn.configure(state='normal' if ready and any(v.thumbnail for v in self.videos) else 'disabled')
        self.stop_btn.configure(state='normal' if self.phase == 'run' and not self.cancel.is_set() else 'disabled')

    def edit_next(self):
        candidates = [i for i, v in enumerate(self.videos) if v.thumbnail is not None]
        if candidates:
            self.edit(next((i for i in candidates if not self.videos[i].reviewed), candidates[0]))

    def edit(self, i):
        v = self.videos[i]
        if self.phase != 'ready' or v.thumbnail is None:
            return
        try:
            if signature(v.path) != v.stamp:
                raise ValueError('Видео изменилось. Откройте папку серии заново.')
            frame = first_frame(v.path)
            self.current_frame = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        except (OSError, ValueError, cv2.error) as err:
            messagebox.showerror('Редактор контура', str(err), parent=self)
            return
        self.index = i
        self.edit_outer = v.contour2
        self.ring_silhouette.set(v.ring_silhouette)
        for var, value in zip(self.fields, v.circle):
            var.set(f'{value:g}' if float(value).is_integer() else str(value))
        self.editor_title.configure(text=f'{i+1} из {len(self.videos)} · {v.path.name}')
        self.editor_note.set('Контур приблизительный. Проверьте положение.' if v.fallback and not v.reviewed else '')
        self.overview.pack_forget()
        self.editor.pack(fill='both', expand=True)
        self.prev_btn.configure(state='normal' if self.neighbor(-1) is not None else 'disabled')
        self.next_btn.configure(text='Далее' if self.neighbor(1) is not None else 'Завершить просмотр')
        self.draw_editor()

    def editor_shape(self):
        if self.index is not None:
            w, h = self.videos[self.index].size
            return h, w

    def edit_contour(self):
        try:
            x,y,r=pixel_circle(self.fields,self.editor_shape())
        except ValueError as err:
            self.editor_note.set(str(err))
            return
        def apply(value):
            self.edit_outer=value
            self.draw_editor()
        dlg=WaterlineWindow(self,self.current_frame,'ellipse',self.edit_outer,apply,
                            Waterline('ellipse',(x,y,r,r),0).points())
        self.wait_window(dlg)
        self.grab_set()

    def draw_editor(self):
        if self.index is None:
            return
        try:
            geometry = pixel_circle(self.fields, self.editor_shape())
        except ValueError as err:
            self.editor_note.set(str(err))
            return
        w, h = self.large.winfo_width(), self.large.winfo_height()
        if min(w, h) < 2:
            return
        image = self.current_frame.copy()
        image.thumbnail((w, h))
        photo = ImageTk.PhotoImage(overlay(image, self.current_frame.size, geometry, '#46ed68', self.edit_outer), master=self)
        self.large.delete('all')
        self.large.create_image(w/2, h/2, image=photo)
        self.large.photo = photo

    def save_editor(self):
        v = self.videos[self.index]
        try:
            geometry = pixel_circle(self.fields, self.editor_shape())
            if geometry != v.circle or self.edit_outer != v.contour2 or self.ring_silhouette.get()!=v.ring_silhouette:
                v.circle, v.result, v.metrics = geometry, '', None
                v.contour2 = self.edit_outer
                v.ring_silhouette = self.ring_silhouette.get()
            v.reviewed = True
            self.series.remember(v)
        except (ValueError, OSError) as err:
            self.editor_note.set(str(err))
            return False
        self.show_card(self.index)
        return True

    def neighbor(self, step):
        end = len(self.videos) if step > 0 else -1
        return next((i for i in range(self.index + step, end, step)
                     if self.videos[i].thumbnail is not None), None)

    def advance(self, step):
        if self.save_editor():
            nxt = self.neighbor(step)
            if nxt is None:
                self.overview_again()
            else:
                self.edit(nxt)

    def back(self):
        if self.save_editor():
            self.overview_again()

    def overview_again(self):
        self.index = self.current_frame = None
        self.editor.pack_forget()
        self.overview.pack(fill='both', expand=True)
        self.ready_status()
        self.controls()

    def ready_status(self):
        done = sum(v.metrics is not None for v in self.videos)
        errors = sum(bool(v.error) for v in self.videos)
        self.note.set(f'Видео {len(self.videos)} · Готово {done} · С ошибкой {errors}. '
                      'Щёлкните по миниатюре для правки.')

    def start(self):
        jobs = [(i, v) for i, v in enumerate(self.videos) if v.pending]
        if self.phase != 'ready' or not jobs:
            return
        self.phase = 'run'
        self.cancel.clear()
        self.total_work = sum(v.weight for _, v in jobs)
        self.finished_work = self.item_work = 0
        self.clock = ProcessingTime()
        self.progress['value'] = 0
        self.controls()
        def worker():
            for sequence, (i, video) in enumerate(jobs, 1):
                if self.cancel.is_set():
                    break
                self.events.put(('begin', (i, sequence, len(jobs))))
                try:
                    result, metrics = process(video, self.series.directory,
                                              lambda msg, pct: self.events.put(('progress', (msg, pct))),
                                              self.cancel.is_set)
                except InterruptedError:
                    break
                except Exception as err:
                    self.events.put(('failure', (i, str(err))))
                else:
                    self.events.put(('success', (i, result, metrics)))
            self.events.put(('finished', ()))
        threading.Thread(target=worker, daemon=True).start()

    def cancel_run(self):
        self.cancel.set()
        self.note.set('Останавливаю обработку…')
        self.controls()

    def finish(self):
        self.phase = 'ready'
        elapsed = duration(time.monotonic() - self.clock.started)
        self.timing.set(('Остановлено' if self.cancel.is_set() else 'Завершено') + f' · Затрачено {elapsed}')
        self.clock = self.item_clock = None
        self.ready_status()
        self.controls()
        self.write_summary()

    def write_summary(self):
        try:
            self.series.summary(self.videos)
        except OSError as err:
            self.note.set(f'Не удалось записать Сводка.csv. Закройте таблицу и откройте серию повторно. {err}')

    def poll(self):
        try:
            for _ in range(20):
                kind, args = self.events.get_nowait()
                if kind == 'preview':
                    i, video = args
                    self.videos[i] = video
                    self.show_card(i)
                    self.progress['value'] = 100 * (i + 1) / len(self.videos)
                    self.note.set(f'Подготовка миниатюр · {i+1} из {len(self.videos)}')
                elif kind == 'scan_done':
                    self.phase = 'ready'
                    self.progress['value'] = 0
                    self.ready_status()
                    self.controls()
                    if not self.closing and (any(v.metrics is not None for v in self.videos)
                                             or (self.series.directory / 'Сводка.csv').exists()):
                        self.write_summary()
                elif kind == 'begin':
                    i, seq, total = args
                    self.item_label = f'{seq} из {total} · {self.videos[i].path.name}'
                    self.item_work = self.videos[i].weight
                    self.item_clock = ProcessingTime()
                    self.note.set(self.item_label)
                elif kind == 'progress':
                    message, percent = args
                    self.item_clock.update(percent / 100)
                    self.clock.update((self.finished_work + self.item_work * percent / 100) / self.total_work)
                    self.progress['value'] = self.clock.fraction * 100
                    if not self.cancel.is_set():
                        self.note.set(f'{self.item_label} · {message} {percent:.0f}%')
                elif kind in ('success', 'failure'):
                    i = args[0]
                    v = self.videos[i]
                    if kind == 'success':
                        v.result, v.metrics, v.error = args[1], args[2], ''
                        try:
                            self.series.remember(v)
                        except OSError as err:
                            self.cancel_run()
                            messagebox.showerror('Сохранение серии', str(err), parent=self)
                        self.finished_work += self.item_work
                    else:
                        v.error = args[1]
                        self.total_work = max(self.finished_work, self.total_work - self.item_work)
                    if self.total_work:
                        self.clock.update(self.finished_work / self.total_work)
                    self.progress['value'] = self.clock.fraction * 100
                    self.show_card(i)
                elif kind == 'finished':
                    self.finish()
        except queue.Empty:
            pass
        if self.closing and self.phase == 'ready':
            self.destroy_window()
            return
        if self.clock and self.item_clock and time.monotonic() - self.last_refresh >= .3:
            self.timing.set(f'Текущее видео · {self.item_clock.text()}\nВся очередь · {self.clock.text()}')
            self.last_refresh = time.monotonic()
        self.poll_id = self.after(60, self.poll)

    def close(self, after_close=None):
        if self.index is not None and not self.save_editor():
            return
        self.after_close = after_close
        if self.phase != 'ready':
            self.closing = True
            self.cancel_run()
        else:
            if (self.series.directory / 'Сводка.csv').exists():
                self.write_summary()
            self.destroy_window()

    def destroy_window(self):
        self.after_cancel(self.poll_id)
        self.series.lock.close()
        self.destroy()
        if self.after_close:
            self.after_close()
