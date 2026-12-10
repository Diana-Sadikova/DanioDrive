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

'Frame-level intervention annotations and comparisons of adjacent intervals.'
from result_language import result_path
import csv
import math
import sqlite3
import tkinter as tk
from contextlib import closing
from tkinter import ttk, messagebox
from windows_paths import choose_save_file

from minutes import by_minute


def compare(data, pauses, turns, event, events, seconds):
    times=data[:,0]
    _,name,first,last,blocked=event
    start,end=times[first-1],times[last-1]
    exclusions=sorted((times[i-1],times[j-1]) for _,_,i,j,flag in events if flag and i<j)
    results=[]
    for label,a,b in [('Before',max(times[0],start-seconds),start),('After',end,min(times[-1],end+seconds))]:
        cursor=a
        pieces=[]
        for lo,hi in exclusions:
            if hi<=cursor or lo>=b:continue
            if cursor<lo:pieces.append((cursor,lo))
            cursor=max(cursor,min(b,hi))
        if cursor<b:pieces.append((cursor,b))
        bins=[r for lo,hi in pieces for r in by_minute(data,pauses,turns,lo,hi)]
        obs=sum(r.observed for r in bins)
        path=sum(r.path for r in bins)
        quiet=sum(r.quiet for r in bins)
        results.append((label,a,b,obs,max(0,b-a-obs),path,path/obs if obs else None,quiet,
                        100*quiet/obs if obs else None,sum(r.turns for r in bins) if turns is not None and obs else None))
    return results


class EventPanel(ttk.Frame):
    def __init__(self, tabs, app):
        super().__init__(tabs,padding=8)
        self.app=app
        self.folder=None
        self.rows=[]
        self.name=tk.StringVar(value='Hand in frame')
        self.first=tk.StringVar()
        self.last=tk.StringVar()
        self.blocked=tk.BooleanVar(value=True)
        self.window=tk.StringVar(value='10')
        self.note=tk.StringVar()
        ttk.Label(self,text='Enter the first event frame and the first frame after it. For a point event, enter the same frame twice.').pack(anchor='w')
        form=ttk.Frame(self);form.pack(fill='x',pady=4)
        for title,var,width in [('Event',self.name,22),('From frame',self.first,7),('To frame',self.last,7)]:
            ttk.Label(form,text=title).pack(side='left')
            ttk.Entry(form,textvariable=var,width=width).pack(side='left',padx=4)
        ttk.Checkbutton(form,text='Track obstructed',variable=self.blocked).pack(side='left')
        ttk.Button(form,text='Add',command=self.add).pack(side='left',padx=4)
        table_frame=ttk.Frame(self);table_frame.pack(fill='x')
        self.table=ttk.Treeview(table_frame,columns=('name','start','end','time','flag'),show='headings',height=4,selectmode='browse')
        for col,label in zip(self.table['columns'],('Event','Start, s','End, s','Duration, s','Obstruction')):
            self.table.heading(col,text=label);self.table.column(col,width=110,anchor='center')
        scroll=ttk.Scrollbar(table_frame,command=self.table.yview)
        scroll.pack(side='right',fill='y')
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill='x')
        self.table.bind('<<TreeviewSelect>>',lambda e:self.refresh_stats())
        self.table.bind('<Double-1>',lambda e:self.jump())
        bar=ttk.Frame(self);bar.pack(fill='x',pady=4)
        ttk.Label(bar,text='Window on each side, s').pack(side='left')
        ttk.Entry(bar,textvariable=self.window,width=6).pack(side='left',padx=4)
        for title,fn in [('Compare',self.refresh_stats),('Save comparison…',self.export),('Delete annotation',self.remove)]:
            ttk.Button(bar,text=title,command=fn).pack(side='left',padx=2)
        self.cols=('Period','From, s','To, s','Visible, s','Unobserved, s','Distance, px','Px/s','Time at rest, s','Rest, %','Reversals¹')
        self.stats=ttk.Treeview(self,columns=self.cols,show='headings',height=2)
        for col in self.cols:
            self.stats.heading(col,text=col);self.stats.column(col,width=78,minwidth=55,anchor='center')
        self.stats.pack(fill='x')
        ttk.Label(self,textvariable=self.note,wraplength=730).pack(anchor='w',pady=4)

    def reset(self,folder=None):
        self.folder=folder;self.first.set('');self.last.set('')
        self.name.set('Hand in frame');self.blocked.set(True)
        self.reload()

    def mark(self,start):
        if self.app.data is None or self.app.busy:return
        self.app.stop()
        var=self.first if start else self.last
        var.set(str(self.app.frame+1))
        self.app.note.set(f'Event boundary marked at frame {self.app.frame+1}.')
        if not start:self.app.tabs.select(self)

    def db(self):
        return result_path(self.folder, 'Events.sqlite3')

    def reload(self,selected=None):
        self.table.delete(*self.table.get_children());self.rows=[]
        if self.folder and self.db().is_file():
            with closing(sqlite3.connect(self.db())) as conn:
                self.rows=conn.execute('SELECT id,name,first,last,blocked FROM events ORDER BY first,last,id').fetchall()
        for key,name,i,j,flag in self.rows:
            a,b=self.app.data[[i-1,j-1],0]
            self.table.insert('','end',iid=str(key),values=(name,f'{a:.3f}',f'{b:.3f}',f'{b-a:.3f}','Yes' if flag else 'No'))
        if self.rows:self.table.selection_set(str(selected if selected is not None else self.rows[0][0]))
        self.refresh_stats()

    def add(self):
        if self.folder is None or self.app.busy:return
        try:
            i,j=int(self.first.get()),int(self.last.get())
            name=self.name.get().strip()
            if not name or not 1<=i<=j<=len(self.app.data):raise ValueError
        except ValueError:
            self.note.set('Enter a name and two frame numbers within the recording. The end frame must be at or after the start.');return
        try:
            with closing(sqlite3.connect(self.db())) as conn,conn:
                conn.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY,name TEXT NOT NULL,first INTEGER NOT NULL,last INTEGER NOT NULL,blocked INTEGER NOT NULL,UNIQUE(name,first,last,blocked))')
                params=(name,i,j,int(self.blocked.get()))
                conn.execute('INSERT OR IGNORE INTO events(name,first,last,blocked) VALUES(?,?,?,?)',params)
                key=conn.execute('SELECT id FROM events WHERE name=? AND first=? AND last=? AND blocked=?',params).fetchone()[0]
            self.reload(key)
        except (OSError,sqlite3.Error) as err:self.note.set(str(err))

    def selected(self):
        ids=self.table.selection()
        return next((r for r in self.rows if ids and r[0]==int(ids[0])),None)

    def remove(self):
        row=self.selected()
        if row is None or not messagebox.askyesno('Delete annotation',f'Delete “{row[1]}” from the recording annotations?'):return
        try:
            with closing(sqlite3.connect(self.db())) as conn,conn:
                conn.execute('DELETE FROM events WHERE id=?',(row[0],))
            self.reload()
        except sqlite3.Error as err:self.note.set(str(err))

    def jump(self):
        row=self.selected()
        if row:
            self.app.stop();self.app.tabs.select(self.app.video);self.app.display(row[2]-1)

    def refresh_stats(self):
        self.stats.delete(*self.stats.get_children())
        row=self.selected()
        if not row:
            self.note.set('No events annotated.' if self.folder else 'Open a saved result.');return []
        try:
            s=float(self.window.get().replace(',','.'))
            if not math.isfinite(s) or s<=0:raise ValueError
        except ValueError:
            self.note.set('Enter a positive window duration in seconds.');return []
        app=self.app
        result=compare(app.data,app.pauses,app.turns if app.directions is not None or app.rect_view else None,row,self.rows,s)
        for label,*nums in result:
            self.stats.insert('','end',values=(label,*['—' if v is None else f'{v:.3f}' for v in nums[:-1]],'—' if nums[-1] is None else int(nums[-1])))
        self.note.set('Gaps and marked obstructions are excluded. Windows are clipped at the recording boundaries. ¹ Reversal candidates.')
        return result

    def export(self):
        result=self.refresh_stats()
        if not result:return
        key,name,i,j,flag=self.selected()
        dest=choose_save_file(initialdir=self.folder,initialfile=f'Event comparison {key}.csv',defaultextension='.csv',filetypes=[('CSV table','*.csv')])
        if not dest:return
        try:
            with open(dest,'w',encoding='utf-8-sig',newline='') as f:
                w=csv.writer(f,delimiter=';')
                w.writerow(('Event','First frame','First frame after','Obstruction','Window, s',*self.cols[:-1],'Reversal candidates'))
                for label,*nums in result:
                    w.writerow((name,i,j,'Yes' if flag else 'No',self.window.get(),label,*['' if v is None else f'{v:.3f}' for v in nums[:-1]],nums[-1]))
            self.note.set('Comparison saved: '+dest)
        except OSError as err:self.note.set(str(err))
