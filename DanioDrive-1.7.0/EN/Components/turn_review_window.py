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

'Frame-by-frame event review for an annular recording.'
from collections import OrderedDict
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import cv2
import numpy as np
from PIL import Image, ImageTk

from tracking import opened
from result_language import result_path
from turn_review import PATCH_VIDEO, SIDES, YES, NO, UNSURE, patch_at
from square_turns import KINDS


class ReviewWindow(tk.Toplevel):
    def __init__(self, app, frame, key=None):
        super().__init__(app.root)
        self.app, self.review = app, app.review
        self.times = self.review.times
        self.cap = self.patches = self.original = None
        self.cache = OrderedDict()
        self.next_raw = 0
        self.raw_path = None
        self.timer = None
        self.key = key
        self.frame = frame
        self.title(('Turn review · ' if self.review.square else 'Reversal review · ') + app.folder.name)
        self.transient(app.root)
        self.geometry('910x730')
        self.minsize(760, 635)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.speed = tk.StringVar(value='1×')
        self.hide = tk.BooleanVar(value=False)
        self.side = tk.StringVar(value=SIDES[2])
        self.kind = tk.StringVar(value=KINDS[0])
        self.position = tk.DoubleVar(value=frame)
        self.stamp = tk.StringVar()
        self.status = tk.StringVar()
        self.message = tk.StringVar()
        body = ttk.Frame(self, padding=9)
        body.pack(fill='both', expand=True)
        ttk.Label(body, textvariable=self.status, wraplength=740).pack(anchor='w')
        self.canvas = tk.Canvas(body, background='#172522', height=190, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda _: self.paint())
        self.image = None
        nav = ttk.Frame(body)
        nav.pack(fill='x', pady=3)
        def button(bar, label, action):
            widget = ttk.Button(bar, text=label, command=action)
            widget.pack(side='left', padx=(0, 4))
            return widget
        button(nav, '← Frame', lambda: self.step(-1))
        self.play_btn = button(nav, 'Play', self.play)
        button(nav, 'Frame →', lambda: self.step(1))
        ttk.Combobox(nav, width=5, state='readonly', values=('1×','0.5×','0.25×'), textvariable=self.speed).pack(side='left')
        self.hide_btn = ttk.Checkbutton(nav, text='Hide marker', variable=self.hide, command=self.toggle_raw)
        self.hide_btn.pack(side='left', padx=5)
        ttk.Label(nav, textvariable=self.stamp).pack(side='right')
        self.slider = ttk.Scale(body, variable=self.position, command=self.seek)
        self.slider.pack(fill='x', pady=(0,4))
        self.table = ttk.Treeview(body, columns=('frame','time','side','state'), show='headings', height=4, selectmode='browse')
        for col, label, width in zip(self.table['columns'], ('Frame','Time','Side','Entries in this clip'), (65,110,120,340)):
            self.table.heading(col, text=label)
            self.table.column(col, width=width, anchor='center')
        self.table.pack(fill='x')
        self.table.bind('<<TreeviewSelect>>', self.select)
        edit = ttk.Frame(body)
        edit.pack(fill='x', pady=4)
        ttk.Label(edit, text='Side').pack(side='left')
        ttk.Combobox(edit, width=14, values=SIDES, textvariable=self.side, state='readonly').pack(side='left', padx=4)
        self.confirm = button(edit, 'Confirm at this frame', self.confirm_here)
        button(edit, 'Add at this frame' if self.review.square else 'Add reversal at this frame', self.add)
        if self.review.square:
            ttk.Label(edit, text='Type').pack(side='left')
            ttk.Combobox(edit, width=9, values=KINDS, textvariable=self.kind, state='readonly').pack(side='left')
            ttk.Label(body, text='Choose the first frame with a visible bend. Use the following frames to confirm the new heading.').pack(anchor='w')
        decisions = ttk.Frame(body)
        decisions.pack(fill='x', pady=2)
        self.reject = button(decisions, 'Reject selected', lambda: self.decide(NO))
        self.defer = button(decisions, 'Leave uncertain', lambda: self.decide(UNSURE))
        self.undo = button(decisions, 'Undo manual edit', self.restore)
        button(decisions, 'No maneuvers in clip' if self.review.square else 'No reversals in clip', self.none_in_clip)
        bottom = ttk.Frame(body)
        bottom.pack(fill='x', pady=4)
        button(bottom, 'Next uncertain event', self.next_pending)
        button(bottom, 'Close', self.close)
        ttk.Label(body, textvariable=self.message, wraplength=740).pack(anchor='w')
        self.bind('<Left>', lambda e: self.step(-1))
        self.bind('<Right>', lambda e: self.step(1))
        self.bind('<Escape>', lambda e: self.close())
        try:
            self.cap = opened(result_path(app.folder, 'Tracking preview.avi'))
            path = result_path(app.folder, PATCH_VIDEO)
            if path.is_file():
                self.patches = opened(path)
            self.open_clip(frame, key)
        except Exception:
            self.close()
            raise
        self.grab_set()

    def open_clip(self, frame, key):
        self.stop()
        self.anchor = frame
        t = self.times[frame]
        self.lo = int(self.times.searchsorted(t-2))
        self.hi = int(self.times.searchsorted(t+2, 'right')-1)
        self.slider.configure(from_=self.lo, to=self.hi)
        self.key = key
        self.display(frame)
        self.refresh()

    def refresh(self):
        self.visible = {r.key:r for r in self.review.rows() if self.lo <= r.frame <= self.hi}
        self.table.delete(*self.table.get_children())
        for r in self.visible.values():
            self.table.insert('', 'end', iid=r.key, values=(r.frame+1, f'{self.times[r.frame]:.3f} s',
                              r.side, r.reason or (r.status if r.auto else 'Added manually')))
        if self.key in self.visible:
            self.table.selection_set(self.key)
            self.table.see(self.key)
            self.side.set(self.visible[self.key].side)
            self.kind.set(self.visible[self.key].kind)
        else:
            self.key = None
            self.side.set(SIDES[2])
            self.kind.set(KINDS[0])
        self.configure_actions()

    def configure_actions(self):
        row = self.visible.get(self.key)
        for widget, enabled in ((self.confirm, row is not None), (self.reject, row and row.auto),
                                (self.defer, row and row.auto), (self.undo, self.key in self.review.edits)):
            widget.configure(state='normal' if enabled else 'disabled')
        label = f'Selected entry at frame {row.frame+1}.' if row else 'Choose a frame for the new annotation.'
        self.status.set(f'Clip {self.times[self.lo]:.3f}–{self.times[self.hi]:.3f} s. {label}')

    def select(self, _):
        ids = self.table.selection()
        if not ids or ids[0] == self.key:
            return
        self.key = ids[0]
        r = self.visible[self.key]
        self.side.set(r.side)
        self.kind.set(r.kind)
        self.stop()
        self.display(r.frame)
        self.configure_actions()

    def paint(self):
        if self.image is None:
            return
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(w,h) < 2:
            return
        img = self.image.copy()
        img.thumbnail((w,h))
        self.picture = ImageTk.PhotoImage(img)
        self.canvas.delete('all')
        self.canvas.create_image(w//2,h//2,image=self.picture)

    @staticmethod
    def read_index(cap, index):
        if round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != index:
            cap.set(cv2.CAP_PROP_POS_FRAMES,index)
        ok, frame = cap.read()
        if not ok:
            raise ValueError('Cannot read the selected frame.')
        return frame

    def read_original(self, index, annotated):
        if index in self.cache:
            return self.cache[index]
        # Older variable-rate AVI containers may seek by packet time instead of picture
        # number. Decode by ordinal, as did the tracker.
        if index < self.next_raw:
            self.original.release()
            self.original = opened(self.raw_path)
            self.next_raw = 0
        while self.next_raw < index:
            if not self.original.grab():
                raise ValueError('The selected frame is missing from the source video.')
            self.next_raw += 1
        ok, frame = self.original.read()
        self.next_raw += 1
        if not ok or frame.shape != annotated.shape:
            raise ValueError('The frame size or count does not match this result.')
        def thumb(pic):
            return cv2.resize(pic[30:], (48,32), interpolation=cv2.INTER_AREA).astype(float)
        if np.mean(abs(thumb(frame)-thumb(annotated))) > 6:
            raise ValueError('The image differs from the tracking preview. Select the source video used for this analysis.')
        self.cache[index] = frame
        while len(self.cache) > 8:
            self.cache.popitem(last=False)
        return frame

    def toggle_raw(self):
        self.stop()
        if self.hide.get() and self.patches is None and self.original is None:
            file = filedialog.askopenfilename(parent=self, title='Select the original video used for this analysis',
                       filetypes=[('Video','*.avi *.mkv *.mp4 *.wmv *.mov'), ('All files','*.*')])
            if not file:
                self.hide.set(False)
                return
            try:
                self.raw_path = Path(file)
                if self.raw_path.resolve() == result_path(self.app.folder, 'Tracking preview.avi').resolve():
                    raise ValueError('Select the video without the tracking marker.')
                self.original = opened(self.raw_path)
                self.next_raw = 0
            except Exception as exc:
                self.hide.set(False)
                self.message.set(str(exc))
                return
        self.display(self.frame)

    def display(self, index):
        self.frame_ok = False
        try:
            frame = self.read_index(self.cap, index)
            if self.hide.get():
                if self.patches is None:
                    frame = self.read_original(index, frame)
                elif self.app.data[index,1]:
                    patch = self.read_index(self.patches,index)
                    xy = self.app.data[index,2:4] + self.app.wall_shifts[index]
                    patch_at(frame,*xy,patch.shape[0])[:] = patch
        except (ValueError, cv2.error) as exc:
            self.stop()
            self.message.set(str(exc))
            if self.hide.get():
                self.hide.set(False)
                if self.original is not None:
                    self.original.release()
                    self.original = None
                    self.cache.clear()
                self.display(index)
            return
        self.frame, self.frame_ok = index, True
        self.position.set(index)
        self.image = Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
        self.paint()
        t = self.times[index]
        self.stamp.set(f'{int(t)//60}:{t%60:06.3f} · frame {index+1}')

    def seek(self, value):
        self.stop()
        self.display(round(float(value)))

    def step(self, delta):
        self.stop()
        self.display(max(self.lo, min(self.hi, self.frame+delta)))
        return 'break'

    def stop(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        self.play_btn.configure(text='Play')

    def play(self):
        if self.timer is not None:
            self.stop()
            return
        if self.frame >= self.hi:
            self.display(self.lo)
        self.play_btn.configure(text='Pause')
        def advance():
            self.timer = None
            if self.frame < self.hi:
                self.display(self.frame+1)
            if self.frame >= self.hi or not self.frame_ok:
                self.stop()
                return
            schedule()
        def schedule():
            speed = float(self.speed.get().rstrip('×').replace(',','.'))
            delay = (self.times[self.frame+1]-self.times[self.frame])*1000/speed
            self.timer = self.after(max(1, round(delay)), advance)
        if self.frame < self.hi:
            schedule()

    def apply(self, action, selected):
        self.stop()
        if not self.frame_ok:
            return
        try:
            action()
            self.key = selected
            self.message.set('Decision saved in the result folder.')
        except Exception as exc:
            self.message.set(str(exc))
            self.review.refresh()
        self.refresh()
        self.app.update_turns()

    def add(self):
        key = f'm{self.frame+1}'
        self.apply(lambda: self.review.record(key, *self.decision()), key)

    def decision(self):
        return (self.frame, self.side.get(), YES, *((self.kind.get(),) if self.review.square else ()))

    def confirm_here(self):
        if self.key is None:
            return
        key = self.key
        if key.startswith('m') and self.visible[key].frame != self.frame:
            target = f'm{self.frame+1}'
            if any(r.frame == self.frame for r in self.review.rows()):
                self.message.set('An entry already exists at this frame.')
                return
            self.apply(lambda: self.review.change({key:None, target:self.decision()}), target)
        else:
            self.apply(lambda: self.review.record(key, *self.decision()), key)

    def decide(self, status):
        r = self.visible[self.key]
        self.apply(lambda: self.review.record(r.key, r.auto.frame, r.auto.side, status,
                                              *((r.auto.kind,) if self.review.square else ())), r.key)

    def restore(self):
        key = self.key
        self.apply(lambda: self.review.change({key:None}), key)

    def none_in_clip(self):
        if any(r.auto is None for r in self.visible.values()):
            self.message.set('This clip contains manual annotations. Select them and undo the edits before rejecting the entire clip.')
            return
        changes = {r.key:(r.auto.frame,r.auto.side,NO,*((r.auto.kind,) if self.review.square else ())) for r in self.visible.values()}
        if not changes:
            self.message.set('No candidates to reject in this interval.')
            return
        if messagebox.askyesno('No reversals in clip',
                    f'Mark all displayed candidates ({len(changes)}) as rejected?', parent=self):
            self.apply(lambda: self.review.change(changes), self.key)

    def next_pending(self):
        candidates = self.app.pending_turns()
        if not candidates:
            self.message.set('No more uncertain events in the selected interval.')
            return
        r = next((r for r in candidates if r.frame > self.anchor), candidates[0])
        self.open_clip(r.frame, r.key)

    def close(self):
        self.stop()
        for cap in (self.cap, self.patches, self.original):
            if cap is not None:
                cap.release()
        self.destroy()
