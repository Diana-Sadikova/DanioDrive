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

"""Окно Windows для обработки одной записи и проверки траектории."""
import csv
import json
import os
from pathlib import Path
from windows_paths import io_path, shell_path, choose_save_file
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import cv2
import numpy as np
from PIL import Image, ImageTk, ImageDraw
from tracking import analyse, opened, reduced, ring, track_array
from pauses import find_pauses, observed_time, selected_pauses
from sectors import NAMES, sector_spans, sector_times, sector_entries
from swims import measure_swims, fastest_windows
from directions import classify_directions, direction_totals
from laps import measure_laps
from minutes import by_minute, COLUMNS as MINUTE_COLUMNS
from interventions import EventPanel
from walls import measure_walls, wall_times
from rectangle import Rectangle, ZONE_NAMES, zone_spans, zone_times, write_zones, zone_transitions, write_transitions
from release import APP_NAME, VERSION

from ring_controls import RingControls, first_frame, initial_circle, pixel_circle, tracking_circle
from processing_time import ProcessingTime
from batch_window import BatchWindow
from turn_review import BASELINE, Review, linked_result, result_identity, load_baseline, summary
from turn_review_window import ReviewWindow
from square_turns import KINDS, SQUARE_BASELINE, load_square_baseline, square_turns
from waterline import Waterline
from waterline_window import WaterlineWindow
from position_edits import Positions, pixel_at, screen_at
from position_window import draw_manual, source_for

BASE=Path(os.environ.get('DANIO_FISH_DATA_DIRECTORY') or Path(__file__).resolve().parent.parent)
INPUT=BASE/'Видео'
OUTPUT=BASE/'Результаты'

class Window:
    def __init__(self,root):
        self.root=root
        self.editing_positions=False
        self.positions=self.position_session=self.position_original=None
        self.position_source_name=''
        self.coordinate_status=tk.StringVar()
        root.title(f'{APP_NAME} {VERSION}')
        root.geometry('1040x800');root.minsize(790,660)
        self.cap=None;self.source=None;self.first=None;self.folder=None
        self.data=None;self.frame=0;self.timer=None;self.busy=False;self.closing=False
        self.batch=None
        self.processing_time=None
        self.time_note=tk.StringVar()
        self.events=queue.Queue();self.cancel=threading.Event()
        self.note=tk.StringVar(value='Откройте исходное видео или сохранённый результат.')
        self.title=tk.StringVar(value='Запись не выбрана')
        self.scale=tk.StringVar();self.lo=tk.StringVar(value='0');self.hi=tk.StringVar(value='0')
        self.metric=tk.StringVar();self.counter=tk.StringVar()
        self.geometry_fields=[tk.StringVar() for _ in range(3)]
        self.arena_choice=tk.StringVar(value='ring')
        self.corners=[]
        self.extra_contours={}
        self.band=tk.StringVar(value='20')
        self.fixed_camera=tk.BooleanVar(value=False)
        self.search_margin=tk.StringVar(value='0')
        self.contrast=tk.StringVar(value='Темнее фона')
        self.rect_geometry=None
        self.zone_spans=None
        self.rect_view=False
        style=ttk.Style(root);style.theme_use('vista' if 'vista' in style.theme_names() else 'clam')
        root.option_add('*Font','{Segoe UI} 10')
        base=ttk.Frame(root,padding=(18,12));base.pack(fill='both',expand=True)
        ttk.Label(base,text=APP_NAME,font=('Segoe UI',20,'bold')).pack(anchor='w')
        tools=ttk.Frame(base);tools.pack(fill='x',pady=(8,3))
        def button(bar,text,command):
            b=ttk.Button(bar,text=text,command=command);b.pack(side='left',padx=(0,5));return b
        self.open_btn=button(tools,'Открыть видео…',self.choose)
        self.batch_btn=button(tools,'Серия видео кольца…',self.choose_batch)
        self.load_btn=button(tools,'Открыть результат…',self.choose_result)
        self.run_btn=button(tools,'Обработать запись',self.start)
        self.cancel_btn=button(tools,'Отменить',self.cancel.set)
        self.folder_btn=button(tools,'Папка результата',self.show_folder)
        ttk.Label(base,textvariable=self.title,font=('Segoe UI',11,'bold')).pack(anchor='w',pady=(6,2))
        self.geom=ttk.Frame(base)
        arena_bar=ttk.Frame(base);arena_bar.pack(fill='x')
        ttk.Label(arena_bar,text='Арена').pack(side='left')
        self.arena_buttons=[]
        for label,value in (('Кольцевая дорожка','ring'),('Квадратное поле','rectangle')):
            choice=ttk.Radiobutton(arena_bar,text=label,value=value,variable=self.arena_choice,
                            command=self.configure_arena)
            choice.pack(side='left',padx=5)
            self.arena_buttons.append(choice)
        self.contour_button=button(arena_bar,'Контур 2…',self.edit_contour)
        self.ring_bar=RingControls(self.geom,self.geometry_fields,self.ring_shape,self.preview,self.note.set)
        self.ring_silhouette=tk.BooleanVar(value=False)
        self.silhouette_button=ttk.Checkbutton(self.geom,text='Искать тёмный силуэт рыбы',
                                                variable=self.ring_silhouette)
        self.rect_bar=ttk.Frame(self.geom)
        zone_bar=ttk.Frame(self.rect_bar);zone_bar.pack(fill='x')
        ttk.Label(zone_bar,text='Контур 1').pack(side='left',padx=4)
        button(zone_bar,'Отменить точку',self.undo_corner)
        ttk.Label(zone_bar,text='Рыба').pack(side='left',padx=3)
        ttk.Combobox(zone_bar,textvariable=self.contrast,values=('Темнее фона','Светлее фона'),
                     state='readonly',width=14).pack(side='left')
        ttk.Label(zone_bar,text='Полоса у стенок, % стороны').pack(side='left',padx=5)
        ttk.Entry(zone_bar,textvariable=self.band,width=5).pack(side='left')
        camera_bar=ttk.Frame(self.rect_bar);camera_bar.pack(fill='x')
        self.camera_button=ttk.Checkbutton(camera_bar,text='Неподвижная камера',variable=self.fixed_camera)
        self.camera_button.pack(side='left',padx=4)
        self.square_silhouette=tk.BooleanVar(value=False)
        self.square_silhouette_button=ttk.Checkbutton(camera_bar,text='Искать тёмный силуэт рыбы',
                                                     variable=self.square_silhouette)
        self.square_silhouette_button.pack(side='left',padx=4)
        self.contrast.trace_add('write',self.update_square_silhouette)
        ttk.Label(camera_bar,text='Запас поиска за Контуром 1, пикс.').pack(side='left',padx=5)
        self.margin_entry=ttk.Entry(camera_bar,textvariable=self.search_margin,width=5)
        self.margin_entry.pack(side='left')
        for var in (self.band,self.search_margin):
            var.trace_add('write',lambda *_:self.preview() if self.first is not None and self.rect_view else None)
        self.tabs=ttk.Notebook(base);self.tabs.pack(fill='both',expand=True,pady=(4,0))
        self.video=ttk.Frame(self.tabs);self.plots=ttk.Frame(self.tabs,padding=6)
        self.tabs.add(self.video,text='Видео');self.tabs.add(self.plots,text='Траектория и скорость')
        pauses=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(pauses,text='Остановки')
        self.pauses=[]
        self.sector_spans=None
        self.pause_summary=tk.StringVar()
        ttk.Label(pauses,textvariable=self.pause_summary,wraplength=740).pack(anchor='w',pady=(0,8))
        columns=('start','end','duration','location','left','right')
        self.pause_table=ttk.Treeview(pauses,columns=columns,show='headings',selectmode='browse')
        for col,title,width in zip(columns,('Начало','Конец','Секунды','Сектор¹','Левая граница','Правая граница'),(90,90,70,120,145,145)):
            self.pause_table.heading(col,text=title)
            self.pause_table.column(col,width=width,anchor='center')
        scroll=ttk.Scrollbar(pauses,command=self.pause_table.yview)
        scroll.pack(side='right',fill='y')
        self.pause_table.configure(yscrollcommand=scroll.set)
        self.pause_table.pack(fill='both',expand=True)
        self.pause_table.bind('<Double-1>',self.show_pause)
        self.pause_table.bind('<Return>',self.show_pause)
        ttk.Label(pauses,text='¹ Область, где прошла большая часть эпизода. Двойной щелчок открывает видео за секунду до остановки.').pack(anchor='w',pady=4)
        sectors=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(sectors,text='Секторы')
        self.sector_note=tk.StringVar()
        ttk.Label(sectors,textvariable=self.sector_note,wraplength=740).pack(anchor='w',pady=(0,8))
        self.sector_table=ttk.Treeview(sectors,columns=('zone','observed','entries','quiet','share'),show='headings',height=8)
        for col,title in zip(self.sector_table['columns'],('Сектор в кадре','Рыбка видна, с','Входы','Почти без движения, с','Доля покоя в секторе')):
            self.sector_table.heading(col,text=title)
            self.sector_table.column(col,width=155,anchor='center')
        self.sector_table.pack(fill='x')
        self.sector_map=tk.Canvas(sectors,background='white',width=240,height=180,highlightthickness=0)
        self.sector_map.pack(fill='both',expand=True,pady=(4,0))
        self.sector_exposure=None
        self.entries=np.empty((0,2))
        self.sector_map.bind('<Configure>',lambda e:self.draw_sector_map())
        self.zones_tab=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(self.zones_tab,text='Зоны арены',state='hidden')
        self.zone_note=tk.StringVar()
        ttk.Label(self.zones_tab,textvariable=self.zone_note,wraplength=720).pack(anchor='w',pady=5)
        self.zone_table=ttk.Treeview(self.zones_tab,columns=('zone','seconds','share'),show='headings',height=3)
        for col,label in zip(self.zone_table['columns'],('Зона','Время, с','Доля времени наблюдения')):
            self.zone_table.heading(col,text=label)
        self.zone_table.pack(fill='x',pady=4)
        ttk.Button(self.zones_tab,text='Сохранить таблицу интервала…',command=self.save_zones).pack(anchor='w')
        ttk.Label(self.zones_tab,text='Переходы рыбы между зонами').pack(anchor='w',pady=(12,2))
        self.transition_table=ttk.Treeview(self.zones_tab,columns=('from','to','count'),show='headings',height=6)
        for col,label in zip(self.transition_table['columns'],('Из зоны','В зону','Число переходов')):
            self.transition_table.heading(col,text=label)
        self.transition_table.pack(fill='x')
        ttk.Button(self.zones_tab,text='Сохранить переходы интервала…',command=self.save_transitions).pack(anchor='w')
        swims=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(swims,text='Заплывы')
        self.swims=[]
        self.swim_summary=tk.StringVar()
        ttk.Label(swims,textvariable=self.swim_summary,wraplength=740).pack(anchor='w',pady=(0,8))
        ttk.Label(swims,text='Самые быстрые участки движения · двойной щелчок открывает эпизод').pack(anchor='w')
        self.peak_table=ttk.Treeview(swims,columns=('window','start','end','speed'),show='headings',height=3,selectmode='browse')
        for col,title in zip(self.peak_table['columns'],('Окно, с','Начало','Конец','Средняя скорость, пикс./с')):
            self.peak_table.heading(col,text=title)
            self.peak_table.column(col,width=150,minwidth=60,anchor='center')
        self.peak_table.pack(fill='x',pady=(2,8))
        self.peak_table.bind('<Double-1>',self.show_peak)
        self.peak_table.bind('<Return>',self.show_peak)
        ttk.Label(swims,text='Двойной щелчок открывает начало фрагмента на видео.').pack(anchor='w')
        ttk.Button(swims,text='Сохранить таблицу…',command=self.save_swims).pack(side='bottom',anchor='w')
        self.swim_table=ttk.Treeview(swims,columns=('start','end','duration','path','speed','left','right'),show='headings',selectmode='browse')
        for col,title,width in zip(self.swim_table['columns'],('Начало','Конец','Время, с','Путь, пикс.','Скорость, пикс./с','Левая граница','Правая граница'),(88,88,75,94,132,126,126)):
            self.swim_table.heading(col,text=title)
            self.swim_table.column(col,width=width,minwidth=50,anchor='center')
        scroll=ttk.Scrollbar(swims,command=self.swim_table.yview)
        scroll.pack(side='right',fill='y')
        self.swim_table.configure(yscrollcommand=scroll.set)
        self.swim_table.pack(fill='both',expand=True)
        self.swim_table.bind('<Double-1>',self.show_swim)
        self.swim_table.bind('<Return>',self.show_swim)
        direction=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(direction,text='Направление')
        self.directions=None
        self.direction_note=tk.StringVar()
        ttk.Label(direction,textvariable=self.direction_note,wraplength=740).pack(anchor='w',pady=(0,8))
        self.direction_table=ttk.Treeview(direction,columns=('name','time','share','path'),show='headings',height=3)
        for col,title in zip(self.direction_table['columns'],('Направление по кольцу','Плавание, с','Доля времени плавания','Путь, пикс.')):
            self.direction_table.heading(col,text=title)
            self.direction_table.column(col,width=165,anchor='center')
        self.direction_table.pack(fill='x')
        walls=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(walls,text='Стенки')
        self.wall_center=self.wall_shifts=self.wall_diff=self.wall_preview=None
        self.wall_pending=False
        self.wall_note=tk.StringVar()
        self.wall_calc=ttk.Button(walls,text='Рассчитать по видео',command=self.start_walls)
        self.wall_calc.pack(anchor='w')
        self.wall_check=ttk.Button(walls,text='Показать контуры на первом кадре',command=self.show_walls)
        self.wall_check.pack(anchor='w',pady=4)
        ttk.Label(walls,textvariable=self.wall_note,wraplength=740).pack(anchor='w',pady=6)
        self.wall_table=ttk.Treeview(walls,columns=('wall','time','share'),show='headings',height=3)
        for col,title in zip(self.wall_table['columns'],('Ближайшая стенка','Плавание, с','Доля времени плавания')):
            self.wall_table.heading(col,text=title)
            self.wall_table.column(col,width=165,anchor='center')
        self.wall_table.pack(fill='x')
        self.update_walls()
        turns=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(turns,text='Развороты')
        self.turns=[]
        self.review=None
        self.turn_tab=turns
        self.turn_note=tk.StringVar()
        ttk.Label(turns,textvariable=self.turn_note,wraplength=740).pack(anchor='w',pady=(0,8))
        turn_actions=ttk.Frame(turns);turn_actions.pack(fill='x',pady=(0,5))
        self.check_turns=button(turn_actions,'Проверить спорные эпизоды',self.review_pending)
        self.save_auto=button(turn_actions,'Сохранить автоматический итог…',lambda:self.save_turns(True))
        self.save_review=button(turn_actions,'Сохранить оба итога…',lambda:self.save_turns(False))
        self.turn_table=ttk.Treeview(turns,columns=('time','sector','before','after','side','source'),show='headings',selectmode='browse')
        for col,title,width in zip(self.turn_table['columns'],('Время','Сектор','До','После','Сторона рыбки','Основание'),(85,110,110,110,115,150)):
            self.turn_table.heading(col,text=title)
            self.turn_table.column(col,width=width,minwidth=60,anchor='center')
        ttk.Label(turns,text='Двойной щелчок открывает эпизод. Пропущенный манёвр можно добавить с вкладки «Видео».').pack(side='bottom',anchor='w')
        scroll=ttk.Scrollbar(turns,command=self.turn_table.yview)
        scroll.pack(side='right',fill='y')
        self.turn_table.configure(yscrollcommand=scroll.set)
        self.turn_table.pack(fill='both',expand=True)
        self.turn_table.bind('<Double-1>',self.show_turn)
        self.turn_table.bind('<Return>',self.show_turn)
        laps=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(laps,text='Круги')
        self.ring_tabs=(sectors,direction,walls,laps)
        self.lap_note=tk.StringVar()
        ttk.Label(laps,textvariable=self.lap_note,wraplength=740).pack(anchor='w')
        bar=ttk.Frame(laps);bar.pack(fill='x',pady=4)
        self.include_arcs=tk.BooleanVar(value=False)
        ttk.Checkbutton(bar,text='Показать неполные дуги',variable=self.include_arcs,command=self.draw_laps).pack(side='left')
        ttk.Button(bar,text='Сохранить таблицу…',command=self.save_laps).pack(side='left',padx=8)
        self.laps=[]
        cols=('kind','direction','start','end','duration','angle')
        self.lap_table=ttk.Treeview(laps,columns=cols,show='headings',selectmode='browse')
        for col,label in zip(cols,('Вид','Направление','Начало','Конец','Время, с','Угол, °')):
            self.lap_table.heading(col,text=label)
            self.lap_table.column(col,width=110,minwidth=60,anchor='center')
        scroll=ttk.Scrollbar(laps,command=self.lap_table.yview)
        scroll.pack(side='right',fill='y')
        self.lap_table.configure(yscrollcommand=scroll.set)
        self.lap_table.pack(fill='both',expand=True)
        self.lap_table.bind('<Double-1>',self.show_lap)
        self.lap_table.bind('<Return>',self.show_lap)
        minutes=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(minutes,text='По минутам')
        ttk.Label(minutes,text='Минуты отсчитаны от начала записи. Доля покоя и частота остановок рассчитаны за время наблюдения. ¹ Развороты — кандидаты по траектории.',wraplength=720).pack(anchor='w',pady=(0,5))
        ttk.Button(minutes,text='Сохранить таблицу…',command=self.save_minutes).pack(anchor='w',pady=4)
        self.minutes=[]
        self.minute_table=ttk.Treeview(minutes,columns=MINUTE_COLUMNS,show='headings',selectmode='browse')
        for col,width in zip(MINUTE_COLUMNS,(80,80,78,90,126,80,80,133,157,98)):
            self.minute_table.heading(col,text=col)
            self.minute_table.column(col,width=width,minwidth=width,anchor='center',stretch=False)
        horiz=ttk.Scrollbar(minutes,orient='horizontal',command=self.minute_table.xview)
        horiz.pack(side='bottom',fill='x')
        vert=ttk.Scrollbar(minutes,command=self.minute_table.yview)
        vert.pack(side='right',fill='y')
        self.minute_table.configure(xscrollcommand=horiz.set,yscrollcommand=vert.set)
        self.minute_table.pack(fill='both',expand=True)
        self.minute_table.bind('<Double-1>',self.show_minute)
        self.minute_table.bind('<Return>',self.show_minute)
        self.event_panel=EventPanel(self.tabs,self)
        self.tabs.add(self.event_panel,text='События')
        markbar=ttk.Frame(self.video);markbar.pack(side='bottom',fill='x')
        ttk.Label(markbar,text='Событие в кадре').pack(side='left',padx=4)
        button(markbar,'Начало здесь',lambda:self.event_panel.mark(True))
        button(markbar,'Конец здесь',lambda:self.event_panel.mark(False))
        self.add_turn=button(markbar,'Разметить разворот на этом кадре…',lambda:self.open_review(self.frame))
        editbar=ttk.Frame(self.video)
        editbar.pack(side='bottom',fill='x',pady=(2,0))
        self.edit_position=button(editbar,'Исправить положение рыбы',self.toggle_position)
        self.edit_tools=ttk.Frame(editbar)
        self.restore_point=button(self.edit_tools,'Вернуть автоматику',lambda:self.save_position(None))
        ttk.Label(self.edit_tools,text='Кадр №').pack(side='left',padx=(8,2))
        self.edit_number=tk.StringVar()
        number=ttk.Entry(self.edit_tools,textvariable=self.edit_number,width=7)
        number.pack(side='left')
        number.bind('<Return>',self.jump_position)
        button(self.edit_tools,'Перейти',self.jump_position)
        self.screen=tk.Canvas(self.video,bg='#182825',highlightthickness=0,width=760,height=370)
        self.screen.pack(fill='both',expand=True)
        self.graph=tk.Canvas(self.plots,bg='white',highlightthickness=0);self.graph.pack(fill='both',expand=True)
        self.screen.bind('<Configure>',lambda e:self.paint());self.graph.bind('<Configure>',lambda e:self.draw())
        self.screen.bind('<Button-1>',self.screen_click)
        self.tabs.bind('<<NotebookTabChanged>>',lambda e:self.root.after_idle(self.draw))
        controls=ttk.Frame(base);controls.pack(fill='x',pady=(6,3))
        self.back=button(controls,'← Кадр',lambda:self.step(-1))
        self.play_btn=button(controls,'Воспроизвести',self.play)
        self.forward=button(controls,'Кадр →',lambda:self.step(1))
        self.position=tk.DoubleVar(value=0)
        self.slider=ttk.Scale(controls,from_=0,to=1,variable=self.position,command=self.seek);self.slider.pack(side='left',fill='x',expand=True,padx=7)
        ttk.Label(controls,textvariable=self.counter,width=23).pack(side='right')
        metrics=ttk.Frame(base);metrics.pack(fill='x',pady=5)
        for name,var in [('Начало, с',self.lo),('Конец, с',self.hi),('Пикселей/см',self.scale)]:
            ttk.Label(metrics,text=name).pack(side='left',padx=(0,3))
            ttk.Entry(metrics,textvariable=var,width=8).pack(side='left',padx=(0,8))
        self.calc_btn=button(metrics,'Рассчитать',self.calculate)
        self.reset_btn=button(metrics,'Вся запись',self.reset_range)
        self.save_btn=button(metrics,'Сохранить график…',self.save_plot)
        ttk.Label(base,textvariable=self.metric,font=('Segoe UI',11,'bold'),wraplength=950).pack(anchor='w',pady=3)
        ttk.Label(base,textvariable=self.coordinate_status,wraplength=950).pack(anchor='w')
        self.progress=ttk.Progressbar(base,maximum=100);self.progress.pack(fill='x',pady=(4,2))
        status=ttk.Frame(base);status.pack(fill='x')
        ttk.Label(status,textvariable=self.time_note).pack(side='right')
        ttk.Label(status,textvariable=self.note,wraplength=740).pack(side='left')
        self.picture=None;self.image_box=None;self.shown=None;self.interval=None;self.lock_slider=False
        for key,delta in [('<Left>',-1),('<Right>',1)]:
            root.bind(key,lambda e,d=delta:self.step(d) if e.widget.winfo_class() not in ('TEntry','Entry','TScale') else None)
        root.protocol('WM_DELETE_WINDOW',self.close);self.buttons();self.poll_timer=root.after(100,self.poll)
    def buttons(self):
        editing=self.first is not None and self.data is None and not self.busy
        self.camera_button.configure(state='normal' if editing else 'disabled')
        self.margin_entry.configure(state='normal' if editing and not self.extra_contours.get('polygon') else 'disabled')
        self.contour_button.configure(state='normal' if self.first is not None and not self.busy and self.data is None else 'disabled')
        self.add_turn.configure(state='normal' if self.review is not None and not self.busy else 'disabled')
        self.edit_position.configure(state='normal' if self.positions is not None and not self.busy else 'disabled')
        if self.review is None:
            for button in (self.check_turns,self.save_auto,self.save_review):
                button.configure(state='disabled')
        for choice in self.arena_buttons:
            choice.configure(state='disabled' if self.busy or self.data is not None else 'normal')
        ready=self.source is not None and not self.busy
        if ready and self.rect_view:
            try:self.rectangle()
            except ValueError:ready=False
        for widget,enable in [(self.open_btn,not self.busy),(self.batch_btn,not self.busy),(self.load_btn,not self.busy),(self.run_btn,ready),(self.cancel_btn,self.busy),(self.folder_btn,self.folder and not self.busy)]:
            widget.configure(state='normal' if enable else 'disabled')
        for widget in (self.back,self.forward,self.play_btn,self.slider,self.calc_btn,self.reset_btn,self.save_btn):
            widget.configure(state='normal' if self.data is not None and not self.busy else 'disabled')
    def choose(self):
        name=filedialog.askopenfilename(initialdir=INPUT,title='Исходная запись',filetypes=[('Видео','*.wmv *.avi *.mp4 *.mkv *.mov'),('Все файлы','*.*')])
        if name:self.open_source(Path(name))
    def open_source(self,path):
        try:
            frame=first_frame(path)
            self.clear();self.source=path;self.first=frame;self.title.set(path.name)
            for var in self.geometry_fields:var.set('')
            self.geom.pack(fill='x',before=self.tabs);self.configure_arena()
        except Exception as e:messagebox.showerror('Открытие видео',str(e))
    def set_view(self,rectangular):
        self.rect_view=rectangular
        self.arena_choice.set('rectangle' if rectangular else 'ring')
        for tab in self.ring_tabs:
            self.tabs.tab(tab,state='hidden' if rectangular else 'normal')
        self.tabs.tab(self.zones_tab,state='normal' if rectangular else 'hidden')
        self.tabs.tab(self.turn_tab,text='Повороты' if rectangular else 'Развороты')
        self.add_turn.configure(text='Разметить поворот на этом кадре…' if rectangular else 'Разметить разворот на этом кадре…')
        self.turn_table.configure(displaycolumns=('time','before','after','side','source') if rectangular else '#all')
        self.turn_table.heading('before',text='Тип' if rectangular else 'До')
        self.turn_table.heading('after',text='Угол курса¹' if rectangular else 'После')
        self.pause_table.heading('location',text='Зона¹' if rectangular else 'Сектор¹')
    def update_square_silhouette(self,*_):
        dark = self.contrast.get() == 'Темнее фона'
        self.square_silhouette_button.state(['!disabled' if dark else 'disabled'])
        if not dark:
            self.square_silhouette.set(False)

    def configure_arena(self):
        if self.busy or self.data is not None:return
        self.set_view(self.arena_choice.get()=='rectangle')
        if self.first is None:return
        self.tabs.select(self.video)
        self.ring_bar.pack_forget();self.rect_bar.pack_forget();self.silhouette_button.pack_forget()
        if self.rect_view:
            self.rect_bar.pack(fill='x')
        else:
            self.ring_bar.pack(fill='x')
            self.silhouette_button.pack(anchor='w')
            msg='Проверьте зелёный контур внутренней стенки перед обработкой.'
            if not self.geometry_fields[0].get():
                geometry,fallback=initial_circle(self.first)
                if fallback:
                    msg='Контур не распознан. Уточните центр и радиус по первому кадру.'
                for var,v in zip(self.geometry_fields,geometry):var.set(f'{v:.1f}')
            self.note.set(msg)
        self.preview();self.buttons()
    def rectangle(self):
        try:percent=float(self.band.get().replace(',','.'))
        except ValueError:raise ValueError('Введите ширину полосы в процентах.')
        h,w=self.first.shape[:2]
        polarity='dark' if self.contrast.get()=='Темнее фона' else 'light'
        margin=0
        if not self.extra_contours.get('polygon'):
            try:margin=float(self.search_margin.get().replace(',','.'))
            except ValueError:raise ValueError('Введите запас поиска в пикселях.')
        return Rectangle.create(self.corners,w,h,percent,polarity,
                                fixed_camera=self.fixed_camera.get(),search_margin_px=margin,
                                dark_silhouette=self.square_silhouette.get())
    def edit_contour(self):
        if self.first is None or self.busy or self.data is not None:return
        shape='polygon' if self.rect_view else 'ellipse'
        reference=None
        if self.rect_view and len(self.corners)==4:
            reference=np.array(self.corners)
        elif not self.rect_view:
            try:
                x,y,r=pixel_circle(self.geometry_fields,self.first.shape[:2])
                reference=Waterline('ellipse',(x,y,r,r),0).points()
            except ValueError:pass
        def apply(value):
            self.extra_contours[shape]=value
            self.preview()
        WaterlineWindow(self.root,Image.fromarray(cv2.cvtColor(self.first,cv2.COLOR_BGR2RGB)),shape,
                        self.extra_contours.get(shape),apply,reference)
    def preview_contour(self,frame):
        contour=self.extra_contours.get('polygon' if self.rect_view else 'ellipse')
        if contour:
            cv2.polylines(frame,[np.rint(contour.points()).astype('int32')],True,(40,170,255),2,cv2.LINE_AA)
    def add_corner(self,event):
        if self.busy or self.first is None or self.image_box is None or not self.rect_view or len(self.corners)>=4:return
        left,top,w,h=self.image_box
        if not (left<=event.x<left+w and top<=event.y<top+h):return
        H,W=self.first.shape[:2]
        point=(round((event.x-left)*(W-1)/max(1,w-1)),round((event.y-top)*(H-1)/max(1,h-1)))
        self.corners.append(point)
        self.preview()
    def undo_corner(self):
        if self.corners and not self.busy:
            self.corners.pop()
            self.preview()
    def ring_shape(self):
        if self.first is not None and not self.rect_view and not self.busy:
            return self.first.shape[:2]
    def circle(self):
        return tracking_circle(pixel_circle(self.geometry_fields,self.first.shape[:2]),self.first.shape[1])
    def choose_batch(self):
        if self.batch is not None and self.batch.winfo_exists():
            self.batch.lift()
            return
        folder=filedialog.askdirectory(parent=self.root,initialdir=INPUT,title='Выберите папку с видео кольцевой дорожки')
        if folder:
            try:
                self.stop()
                self.batch=BatchWindow(self.root,Path(folder),OUTPUT)
            except (OSError,ValueError) as err:
                messagebox.showerror('Серия видео',str(err),parent=self.root)
    def preview(self):
        if self.first is None:return
        if self.rect_view:
            f=self.first.copy()
            points=np.int32(self.corners)
            if len(points)>=2:cv2.polylines(f,[points],len(points)==4,(70,230,100),2,cv2.LINE_AA)
            for i,p in enumerate(points,1):
                cv2.circle(f,p,4,(70,230,100),-1)
                cv2.putText(f,str(i),tuple(p+[5,-5]),cv2.FONT_HERSHEY_SIMPLEX,.55,(70,230,100),2)
            if len(points)<4:
                self.note.set(f'Щёлкните четыре внутренних угла арены по периметру. Отмечено {len(points)} из 4.')
            else:
                try:
                    arena=self.rectangle()
                    if arena.search_margin_px:
                        h,w=f.shape[:2]
                        mask=arena.padded_search_mask(w,h,w,h)
                        outlines,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
                        cv2.drawContours(f,outlines,-1,(220,80,220),1)
                    for p,q in np.rint(arena.boundaries()).astype(int):
                        cv2.line(f,p,q,(215,170,65),1,cv2.LINE_AA)
                    if self.extra_contours.get('polygon'):
                        self.note.set('Область поиска и её запас заданы Контуром 2. Зоны заданы Контуром 1.')
                    elif arena.search_margin_px:
                        self.note.set('Фиолетовая линия показывает край поиска. Зоны заданы зелёным Контуром 1.')
                    else:
                        self.note.set('Проверьте границы зон и контраст рыбы, затем нажмите «Обработать запись».')
                except ValueError as err:self.note.set(str(err))
            self.preview_contour(f);self.shown=f;self.paint();self.buttons()
            return
        try:
            factor=self.first.shape[1]/432;x,y,r=[round(v*factor) for v in self.circle()]
            f=self.first.copy();cv2.circle(f,(x,y),r,(80,235,75),2,cv2.LINE_AA);self.preview_contour(f);self.shown=f;self.paint()
        except ValueError as e:self.note.set(str(e))
    def clear(self):
        self.stop()
        self.close_position_source()
        self.positions=self.position_original=None
        self.position_source_name=''
        self.coordinate_status.set('')
        self.position_controls()
        self.scale.set('')
        self.time_note.set('')
        if self.cap:self.cap.release()
        self.cap=None;self.source=None;self.folder=None;self.data=None;self.first=None;self.interval=None;self.shown=None
        self.corners=[];self.zone_spans=None;self.rect_geometry=None
        self.extra_contours={}
        self.fixed_camera.set(False);self.search_margin.set('0')
        self.ring_silhouette.set(False)
        self.square_silhouette.set(False)
        self.event_panel.reset()
        self.geom.pack_forget();self.metric.set('');self.counter.set('');self.graph.delete('all');self.progress['value']=0
        self.wall_center=self.wall_shifts=self.wall_diff=self.wall_preview=None
        self.wall_pending=False
        self.pauses=[];self.sector_spans=None;self.directions=None;self.turns=[];self.review=None;self.update_pauses()
        self.tabs.select(self.video)
    def start(self):
        if self.busy or not self.source:return
        try:circle=self.rectangle() if self.rect_view else self.circle()
        except ValueError as e:self.note.set(str(e));return
        self.busy=True;self.cancel.clear();self.buttons();self.note.set('Подготовка записи…')
        self.processing_time=ProcessingTime();self.progress['value']=0
        self.time_note.set(self.processing_time.text())
        self.geom.pack_forget()
        path=self.source
        contour=self.extra_contours.get('polygon' if self.rect_view else 'ellipse')
        silhouette=not self.rect_view and self.ring_silhouette.get()
        def work():
            try:
                result=analyse(path,OUTPUT,circle,lambda m,p:self.events.put(('progress',(m,p))),self.cancel.is_set,
                               contour2=contour,ring_silhouette=silhouette)
                self.events.put(('done',result))
            except Exception as e:self.events.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        self.poll_timer=None
        try:
            while True:
                typ,val=self.events.get_nowait()
                if typ=='walls':
                    data,result,error=val
                    if data is self.data:
                        self.wall_pending=False
                        if result is not None:self.wall_diff,self.wall_preview,self.wall_outer=result
                        self.update_walls()
                        if error:self.wall_note.set(error)
                    continue
                if typ=='progress':
                    msg,pct=val;self.processing_time.update(pct/100);self.progress['value']=pct;self.note.set(f'{msg} · {pct:.0f}%')
                else:
                    self.busy=False
                    if self.closing:self.close();return
                    if typ=='done':
                        self.load(val)
                        self.processing_time.update(1)
                        self.time_note.set(self.processing_time.text())
                    else:
                        self.geom.pack(fill='x',before=self.tabs)
                        self.note.set(val)
                        if not self.cancel.is_set():
                            messagebox.showerror('Ошибка обработки',val,parent=self.root)
                        self.time_note.set('')
                    self.processing_time=None
                    self.buttons()
        except queue.Empty:pass
        if self.processing_time is not None:self.time_note.set(self.processing_time.text())
        self.poll_timer=self.root.after(100,self.poll)
    def choose_result(self):
        name=filedialog.askopenfilename(initialdir=OUTPUT,title='Выберите Траектория.csv или сохранённый отчёт о разворотах',
                                        filetypes=[('Траектория или отчёт','*.csv')])
        if name:self.open_result_file(Path(name))

    def open_result_file(self,path):
        try:
            path=io_path(path)
            folder,identity,bounds=linked_result(path)
            if identity and (not (folder/'Проверка.avi').is_file() or result_identity(folder)!=identity):
                name=filedialog.askopenfilename(title='Папка результата перемещена. Укажите соответствующую Траектория.csv',
                                                initialdir=shell_path(path.parent),filetypes=[('Траектория','Траектория.csv')])
                if not name:return
                folder=io_path(name).parent
                if result_identity(folder)!=identity:
                    raise ValueError('Эта траектория не соответствует сохранённому отчёту.')
            if not self.load(folder):
                return
            if self.positions and self.positions.edits and path.name==self.positions.path.name:
                self.display(min(self.positions.edits))
            if bounds is not None:
                self.lo.set(f'{bounds[0]:.6f}')
                self.hi.set(f'{bounds[1]:.6f}')
                self.calculate()
                self.display(self.data[:,0].searchsorted(bounds[0]))
                self.tabs.select(self.turn_tab)
        except (OSError,ValueError) as exc:messagebox.showerror('Открытие результата',str(exc))
    def load(self,folder):
        folder=io_path(folder)
        cap=None
        try:
            with (folder/'Траектория.csv').open(encoding='utf-8-sig') as f:
                rows=list(csv.DictReader(f,delimiter=';'))
            data=track_array(rows)
            cap=opened(folder/'Проверка.avi')
            if not len(data) or int(cap.get(cv2.CAP_PROP_FRAME_COUNT))!=len(data):raise ValueError('Количество кадров и строк таблицы различается.')
            pauses=find_pauses(data,cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            center=arena=None
            saved={}
            geometry=folder/'Геометрия.json'
            if geometry.is_file():
                saved=json.loads(geometry.read_text(encoding='utf-8'))
                if saved.get('arena')=='rectangle':
                    experiment=saved.get('experiment',{})
                    arena=Rectangle.create(saved['corners_px'],cap.get(cv2.CAP_PROP_FRAME_WIDTH),
                                           cap.get(cv2.CAP_PROP_FRAME_HEIGHT),saved['band_percent'],saved['polarity'],
                                           fixed_camera=saved.get('fixed_camera',experiment.get('registration')=='fixed_camera_identity'),
                                           search_margin_px=saved.get('search_margin_px',experiment.get('search_margin_original_px',0)),
                                           dark_silhouette=saved.get('dark_silhouette',False))
                else:center=saved['center_x_px'],saved['center_y_px']
            else:
                ok,first=cap.read()
                if ok:
                    try:
                        cx,cy,_=ring(first)
                        center=(cx*first.shape[1]/432,cy*first.shape[0]/reduced(first).shape[0])
                    except ValueError:pass
            spans=sector_spans(data,center) if center is not None else None
            directions,turns=None,[]
            snapshot=(folder/(SQUARE_BASELINE if arena is not None else BASELINE)).is_file()
            if arena is not None:
                turns=load_square_baseline(folder,data[:,0]) if snapshot else square_turns(data,arena)
            if center is not None:
                if snapshot:
                    directions=classify_directions(data,pauses,center,cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    turns=load_baseline(folder,data[:,0])
                else:
                    directions,turns=classify_directions(data,pauses,center,cap.get(cv2.CAP_PROP_FRAME_WIDTH),include_turns=True)
            reviews={}
            review_path=folder/'Проверенные развороты.csv'
            if arena is None and review_path.is_file():
                with review_path.open(encoding='utf-8-sig') as f:
                    for r in csv.DictReader(f,delimiter=';'):
                        reviews[(r['Время, с'],r['Направление до'])]=(r['Сторона рыбки'],r['Основание'])
            review=Review(folder,data[:,0],turns,reviews,square=arena is not None)
            size=tuple(int(cap.get(k)) for k in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT))
            position_error=''
            try:
                positions=Positions(folder,rows,size)
            except (OSError,ValueError,csv.Error) as exc:
                positions=None
                position_error=f'Программа показала автоматическую траекторию. Ошибка чтения ручных точек — {exc}'
            original=self.source
            self.clear();self.cap=cap;cap=None;self.folder=folder;self.data=data;self.title.set(folder.name)
            self.positions=positions
            self.position_source_name=saved.get('source_file','')
            if original and original.name==self.position_source_name:
                self.position_original=original
            self.position_notice()
            if position_error:
                self.coordinate_status.set(position_error)
            self.set_view(arena is not None)
            self.rect_geometry=arena
            if arena is not None:
                self.contrast.set('Темнее фона' if arena.polarity=='dark' else 'Светлее фона')
                self.square_silhouette.set(arena.dark_silhouette)
            self.zone_spans=zone_spans(data,arena) if arena is not None else None
            self.pauses=pauses
            self.sector_spans=spans
            self.entries=sector_entries(spans) if spans is not None else np.empty((0,2))
            self.wall_center=center
            self.wall_shifts=np.array([[float(r[k] or 'nan') for k in ('x_frame_px','y_frame_px')] for r in rows])-data[:,2:4]
            self.directions=directions
            self.turns=[t for t in turns if t.kind=='Разворот'] if arena is not None else turns
            self.review=review
            self.baseline_note='Из сохранённого расчёта.' if snapshot else 'По сохранённой траектории, правила 1.2.0.'
            if arena is not None:
                self.baseline_note='¹ Угол исходного кандидата по траектории, правила 1.3.0.'
            self.event_panel.reset(folder)
            self.slider.configure(to=len(data)-1);self.buttons();self.display(0);self.reset_range()
            self.progress['value']=100;self.note.set('Результат сохранён. Листайте кадры стрелками или выберите интервал в секундах.')
            if review is not None:
                tab='Повороты' if arena is not None else 'Развороты'
                self.note.set(f'Результат открыт. На вкладке «{tab}» требуют просмотра: {len(self.pending_turns())}.')
            if arena is not None and not np.any(data[:,1]):
                self.note.set('Устойчивую метку получить не удалось. Проверьте контраст рыбы, границы арены и неподвижность камеры.')
            if (arena is not None and arena.dark_silhouette) or (arena is None and saved.get('ring_silhouette')):
                self.note.set(self.note.get()+' Режим слежения — тёмный силуэт.')
            return True
        except Exception as e:
            if cap:cap.release()
            messagebox.showerror('Открытие результата',str(e))
    def close_position_source(self):
        self.editing_positions = False
        if self.position_session:
            self.position_session[2].release()
            self.position_session = None

    def position_controls(self):
        self.edit_position.configure(text='Закончить правку' if self.editing_positions else 'Исправить положение рыбы')
        self.screen.configure(cursor='crosshair' if self.editing_positions else '')
        if self.editing_positions:
            self.edit_tools.pack(side='left')
            can_restore = self.shown is not None and self.frame in self.positions.edits
            self.restore_point.configure(state='normal' if can_restore else 'disabled')
            self.edit_number.set(str(self.frame+1))
        else:
            self.edit_tools.pack_forget()

    def position_notice(self):
        count = len(self.positions.edits) if self.positions else 0
        self.coordinate_status.set(f'Кадров с ручной точкой — {count}. Графики и показатели рассчитаны по автоматической траектории.' if count else '')

    def toggle_position(self):
        if self.positions is None or self.busy:
            return
        self.stop()
        if self.editing_positions:
            self.editing_positions = False
            self.note.set('Правка завершена.')
        else:
            previous = self.note.get()
            self.note.set('Проверяю исходное видео…')
            self.root.update_idletasks()
            try:
                source = source_for(self,INPUT)
            except (OSError, ValueError, cv2.error) as error:
                self.note.set(previous)
                messagebox.showerror('Исходное видео',str(error),parent=self.root)
                return
            if source is None:
                self.note.set(previous)
                return
            self.editing_positions = True
            self.note.set('Щёлкните по середине туловища. Листайте кадры стрелками. '
                          'Зелёный круг — автоматика. Розовый крест — сохранённая точка.')
        self.position_controls()
        self.display(self.frame)
        self.screen.focus_set()

    def jump_position(self,event=None):
        try:
            index = int(self.edit_number.get())-1
            if not 0 <= index < len(self.data):
                raise ValueError
        except ValueError:
            self.note.set(f'Введите номер кадра от 1 до {len(self.data)}.')
            return
        self.stop()
        self.display(index)
        self.screen.focus_set()

    def screen_click(self,event):
        if not self.editing_positions:
            return self.add_corner(event)
        if self.shown is not None and self.image_box:
            point = pixel_at(self.image_box,self.positions.size,event.x,event.y)
            if point is not None:
                self.save_position(point)
                self.screen.focus_set()

    def save_position(self,point):
        if not self.editing_positions or self.shown is None:
            return
        self.stop()
        try:
            self.positions.save(self.frame,point,self.position_original,self.position_session[1])
        except (OSError, ValueError) as error:
            messagebox.showerror('Ручная правка координат',str(error),parent=self.root)
        self.position_notice()
        self.position_controls()
        self.paint()

    def paint(self):
        if self.shown is None:return
        cw,ch=self.screen.winfo_width(),self.screen.winfo_height()
        if min(cw,ch)<2:return
        img=Image.fromarray(cv2.cvtColor(self.shown,cv2.COLOR_BGR2RGB));img.thumbnail((cw,ch))
        self.picture=ImageTk.PhotoImage(img);self.screen.delete('all')
        left,top=(cw-img.width)//2,(ch-img.height)//2
        self.image_box=(left,top,img.width,img.height)
        self.screen.create_image(left,top,image=self.picture,anchor='nw')
        if self.positions is not None:
            if self.editing_positions:
                auto = self.positions.auto(self.frame)
                if auto is not None:
                    x,y = screen_at(self.image_box,self.positions.size,auto)
                    self.screen.create_oval(x-9,y-9,x+9,y+9,outline='#55f367',width=2,tags='automatic')
            if self.frame in self.positions.edits:
                draw_manual(self.screen,*screen_at(self.image_box,self.positions.size,self.positions.edits[self.frame]))
    def display(self,i):
        if self.cap is None:return
        i=max(0,min(int(i),len(self.data)-1))
        if self.editing_positions:
            try:
                f=self.position_session[2].read(i)
            except (cv2.error, OSError, ValueError):
                f=None
            if f is None:
                self.stop()
                self.frame=i
                self.shown=self.image_box=None
                self.screen.delete('all')
                self.counter.set(f'{i+1}/{len(self.data)}')
                self.position.set(i)
                self.position_controls()
                self.note.set(f'Не удалось прочитать исходный кадр {i+1}.')
                return
        else:
            if int(self.cap.get(cv2.CAP_PROP_POS_FRAMES))!=i:self.cap.set(cv2.CAP_PROP_POS_FRAMES,i)
            ok,f=self.cap.read()
            if not ok:self.stop();self.note.set('Не удалось прочитать выбранный кадр.');return
        self.shown=f;self.frame=i;self.paint();self.position.set(i)
        if self.editing_positions:
            self.position_controls()
        ti=self.data[i,0];self.counter.set(f'{int(ti)//60}:{ti%60:06.3f} · {i+1}/{len(self.data)}')
    def seek(self,v):
        if self.data is not None and not self.busy:self.stop();self.display(round(float(v)))
    def step(self,d):
        if self.data is not None and not self.busy:self.stop();self.display(self.frame+d)
    def stop(self):
        if self.timer is not None:self.root.after_cancel(self.timer);self.timer=None
        self.play_btn.configure(text='Воспроизвести')
    def play(self):
        if self.timer is not None:self.stop();return
        if self.frame==len(self.data)-1:self.display(0)
        self.play_btn.configure(text='Пауза')
        def tick():
            if self.frame>=len(self.data)-1:self.stop();return
            i=self.frame+1;self.display(i)
            delay=self.data[min(i+1,len(self.data)-1),0]-self.data[i,0]
            self.timer=self.root.after(max(1,round(delay*1000)),tick)
        self.timer=self.root.after(1,tick)
    def reset_range(self):
        if self.data is None:return
        self.lo.set(f'{self.data[0,0]:.6f}'.rstrip('0').rstrip('.') or '0');self.hi.set(f'{self.data[-1,0]:.6f}'.rstrip('0').rstrip('.'));self.calculate()
    def calculate(self):
        try:
            a,b=[float(v.get().replace(',','.')) for v in (self.lo,self.hi)]
            self.unit='пикс.' if not self.scale.get().strip() else 'см'
            k=1 if self.unit=='пикс.' else float(self.scale.get().replace(',','.'))
            if not (self.data[0,0]<=a<b<=self.data[-1,0] and np.isfinite(k) and k>0):raise ValueError
        except (ValueError,TypeError):
            self.interval=None;self.metric.set('Проверьте интервал и положительный масштаб.');self.update_pauses();self.draw();return
        d=self.data[(self.data[:,0]>=a)&(self.data[:,0]<=b)]
        observed=observed_time(self.data,a,b)
        cumulative=np.cumsum(self.data[:,5])
        first,last=np.interp([a,b],self.data[:,0],cumulative)
        path=(last-first)/k
        self.interval=(a,b,k,d)
        self.update_pauses()
        speed=f'{path/observed:.2f} {self.unit}/с' if observed else '—'
        self.metric.set(f'Путь метки: {path:.2f} {self.unit}     Средняя скорость: {speed}     Наблюдение: {observed:.3f} с ({100*observed/(b-a):.1f}%)')
        self.draw()
    def update_zones(self):
        self.transition_table.delete(*self.transition_table.get_children())
        self.zone_table.delete(*self.zone_table.get_children());self.zone_note.set('')
        if self.zone_spans is None or self.interval is None:return
        a,b,_,_=self.interval
        totals=zone_times(self.zone_spans,a,b)
        observed=totals.sum()
        camera='неподвижная' if self.rect_geometry.fixed_camera else 'автоматическое совмещение'
        self.zone_note.set(f'Камера — {camera}. Запас поиска за Контуром 1 — {self.rect_geometry.search_margin_px:g} пикс. '
                           f'Полоса вдоль каждой стороны — {self.rect_geometry.band_percent:g}%. '
                           f'Пересечения двух полос относятся к углам. Наблюдение {observed:.3f} с, '
                           f'без метки или связанного шага {max(0,b-a-observed):.3f} с.')
        for name,t in zip(ZONE_NAMES,totals):
            self.zone_table.insert('','end',values=(name,f'{t:.3f}',f'{100*t/observed:.2f}%' if observed else '—'))
        transitions=zone_transitions(self.zone_spans,a,b)
        for before,source in enumerate(ZONE_NAMES):
            for after,destination in enumerate(ZONE_NAMES):
                if before!=after:
                    count=np.count_nonzero((transitions[:,1]==before)&(transitions[:,2]==after))
                    self.transition_table.insert('','end',values=(source,destination,count))
    def save_transitions(self):
        if self.zone_spans is None or self.interval is None or self.busy:return
        a,b,_,_=self.interval
        name=choose_save_file(initialdir=self.folder,initialfile=f'Переходы между зонами {a:g}–{b:g} с.csv',
                                          defaultextension='.csv',filetypes=[('Таблица CSV','*.csv')])
        if name:
            try:write_transitions(name,self.zone_spans,a,b)
            except OSError as err:messagebox.showerror('Сохранение таблицы',str(err))
    def save_zones(self):
        if self.zone_spans is None or self.interval is None or self.busy:return
        a,b,_,_=self.interval
        name=choose_save_file(initialdir=self.folder,initialfile=f'Зоны арены {a:g}–{b:g} с.csv',
                                          defaultextension='.csv',filetypes=[('Таблица CSV','*.csv')])
        if not name:return
        try:write_zones(name,self.zone_spans,a,b,self.rect_geometry.band_percent)
        except OSError as err:messagebox.showerror('Сохранение таблицы',str(err));return
        self.note.set('Таблица сохранена: '+name)
    def update_pauses(self):
        self.update_zones()
        self.minute_table.delete(*self.minute_table.get_children())
        self.minutes=[]
        if self.interval is not None:
            a,b,_,_=self.interval
            self.minutes=by_minute(self.data,self.pauses,self.turns if self.directions is not None or self.rect_view else None,a,b)
            for i,row in enumerate(self.minutes):
                self.minute_table.insert('','end',iid=str(i),values=row.values())
        self.update_swims()
        self.laps=[]
        if self.interval is not None and self.wall_center is not None:
            self.laps=measure_laps(self.data,self.swims,self.wall_center,self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.draw_laps()
        self.update_walls()
        self.update_directions()
        self.update_turns()
        self.pause_table.delete(*self.pause_table.get_children())
        self.sector_table.delete(*self.sector_table.get_children())
        self.sector_note.set('')
        self.sector_exposure=None
        self.sector_map.delete('all')
        self.pause_summary.set('')
        if self.interval is None:return
        a,b,_,_=self.interval
        events=selected_pauses(self.pauses,a,b)
        observed=observed_time(self.data,a,b)
        total=sum(e.end-e.start for e in events)
        share=f'{100*total/observed:.1f}%' if observed else '—'
        starts=sum(e.left=='Смена состояния' for e in events)
        summary=(f'Почти без движения: {total:.3f} с ({share} наблюдения). '
                 f'Видимых эпизодов: {len(events)}, наблюдаемых начал: {starts}.\n'
                 f'Интервал: {b-a:.3f} с. Наблюдение: {observed:.3f} с. '
                 f'Без наблюдения: {max(0,b-a-observed):.3f} с.')
        complete=[e.end-e.start for e in events if e.left==e.right=='Смена состояния']
        if complete:
            summary+=(f'\nПолностью видимых остановок: {len(complete)}. Средняя длительность: {np.mean(complete):.3f} с, '
                      f'медиана: {np.median(complete):.3f} с, максимум: {max(complete):.3f} с.')
        self.pause_summary.set(summary)
        quiet_by_sector=np.zeros(8)
        for i,e in enumerate(events):
            location='—'
            if self.sector_spans is not None:
                durations=sector_times(self.sector_spans,e.start,e.end)
                quiet_by_sector+=durations
                location=NAMES[durations.argmax()]
            elif self.zone_spans is not None:
                durations=zone_times(self.zone_spans,e.start,e.end)
                if durations.sum():location=ZONE_NAMES[durations.argmax()]
            label=lambda t:f'{int(t)//60}:{t%60:06.3f}'
            self.pause_table.insert('','end',iid=str(i),values=(label(e.start),label(e.end),f'{e.end-e.start:.3f}',location,e.left,e.right))
        if self.sector_spans is None:
            self.sector_note.set('Центр кольца не определён. Для расчёта секторов обработайте запись с указанным центром.')
            return
        self.sector_note.set('Вход засчитывается после 0,12 с в новом секторе. После пропуска отсчёт начинается заново. Карта показывает долю времени наблюдения в каждом секторе.')
        exposure=sector_times(self.sector_spans,a,b)
        within=(self.entries[:,0]>=a)&(self.entries[:,0]<b)
        counts=np.bincount(self.entries[within,1].astype(int),minlength=8)
        self.sector_exposure=exposure
        self.draw_sector_map()
        for zone,seconds,count,quiet in zip(NAMES,exposure,counts,quiet_by_sector):
            fraction=f'{100*quiet/seconds:.2f}%' if seconds else '—'
            self.sector_table.insert('','end',values=(zone,f'{seconds:.3f}',int(count),f'{quiet:.3f}',fraction))

    def draw_sector_map(self):
        canvas=self.sector_map
        canvas.delete('all')
        exposure=self.sector_exposure
        if exposure is None or not exposure.sum():return
        h,w=canvas.winfo_height(),canvas.winfo_width()
        radius=min(h-6,w-6)/2
        if radius<30:return
        cx,cy=w/2,h/2
        for i,share in enumerate(exposure/exposure.sum()):
            weight=np.sqrt(share)
            rgb=np.rint(np.array([240,247,244])*(1-weight)+np.array([0,72,61])*weight).astype(int)
            color='#%02x%02x%02x'%tuple(rgb)
            canvas.create_arc(cx-radius,cy-radius,cx+radius,cy+radius,start=67.5-i*45,extent=45,fill=color,outline='white')
            theta=np.deg2rad(i*45)
            canvas.create_text(cx+.74*radius*np.sin(theta),cy-.74*radius*np.cos(theta),text=f'{share:.0%}',fill='white' if weight>.70 else '#132d28')
        r=.37*radius
        canvas.create_oval(cx-r,cy-r,cx+r,cy+r,fill='white',outline='white')

    def update_swims(self):
        self.swim_table.delete(*self.swim_table.get_children())
        self.peak_table.delete(*self.peak_table.get_children())
        self.peaks=[]
        self.swims=[]
        self.swim_summary.set('')
        if self.interval is None:return
        a,b,_,_=self.interval
        self.swims,transition=measure_swims(self.data,self.pauses,a,b)
        self.peaks=fastest_windows(self.data,self.swims)
        for i,p in enumerate(self.peaks):
            times=[f'{int(t)//60}:{t%60:06.3f}' for t in (p.start,p.start+p.window)]
            self.peak_table.insert('','end',iid=str(i),values=(f'{p.window:g}',*times,f'{p.speed:.2f}'))
        if not self.peaks:
            self.peak_table.insert('','end',iid='empty',values=('—','Нет движения ≥ 0,5 с','—','—'))
        duration=sum(s.duration for s in self.swims)
        path=sum(s.path for s in self.swims)
        observed=observed_time(self.data,a,b)
        share=f'{100*duration/observed:.2f}%' if observed else '—'
        speed=f'{path/duration:.2f} пикс./с' if duration else '—'
        complete=sum(s.left==s.right=='Остановка' for s in self.swims)
        activity='Плавание'
        self.swim_summary.set(f'{activity}: {duration:.3f} с из {observed:.3f} с наблюдения ({share}). '
                              f'Путь: {path:.2f} пикс. Средняя скорость в движении: {speed}.\n'
                              f'Видимых фрагментов: {len(self.swims)}. От остановки до остановки: {complete}. '
                              f'Переходы между движением и остановкой: {transition:.3f} с.')
        for i,s in enumerate(self.swims):
            times=[f'{int(t)//60}:{t%60:06.3f}' for t in (s.start,s.end)]
            self.swim_table.insert('','end',iid=str(i),values=(*times,f'{s.duration:.3f}',f'{s.path:.2f}',f'{s.path/s.duration:.2f}',s.left,s.right))

    def start_walls(self):
        if self.wall_center is None or self.wall_pending or self.wall_diff is not None:return
        self.wall_pending=True;self.update_walls()
        data,shifts,center,path=self.data,self.wall_shifts,np.array(self.wall_center),self.folder/'Проверка.avi'
        def run():
            try:msg=(data,measure_walls(path,data,shifts,center,check_outer=True),None)
            except Exception as err:msg=(data,None,str(err))
            self.events.put(('walls',msg))
        threading.Thread(target=run,daemon=True).start()

    def update_walls(self):
        self.wall_table.delete(*self.wall_table.get_children())
        self.wall_calc.configure(state='normal' if self.wall_center is not None and self.wall_diff is None and not self.wall_pending else 'disabled')
        self.wall_check.configure(state='normal' if self.wall_preview is not None else 'disabled')
        if self.wall_diff is None:
            self.wall_note.set('Определяю контуры стенок…' if self.wall_pending else ('Для расчёта нужен центр кольца.' if self.data is not None and self.wall_center is None else ''))
            return
        self.wall_note.set('Близость к стенке оценивается по изображению. На видимое положение рыбки относительно контуров может влиять глубина.')
        if self.interval is None:return
        values=wall_times(self.data,self.wall_diff,self.swims)
        outside=wall_times(self.data,self.wall_outer,self.swims)[1]
        if outside>=.001:
            self.wall_note.set(f'Центр метки виден за внешним контуром {outside:.3f} с плавания. Это время входит в строку «Внешняя». '
                               'Расстояния оцениваются по изображению. На видимое положение рыбки может влиять глубина.')
        total=sum(values)
        for name,t in zip(('Внутренняя','Внешняя','Контуры не определены'),values):
            self.wall_table.insert('','end',values=(name,f'{t:.3f}',f'{100*t/total:.2f}%' if total else '—'))

    def show_walls(self):
        if self.wall_preview is None:return
        self.stop();self.tabs.select(self.video);self.display(0)
        self.shown=self.wall_preview.copy();self.paint()

    def update_directions(self):
        self.direction_table.delete(*self.direction_table.get_children())
        self.direction_note.set('')
        if self.interval is None:return
        if self.directions is None:
            self.direction_note.set('Для расчёта направления требуется центр кольца. Укажите центр при обработке записи.')
            return
        a,b,_,_=self.interval
        totals=direction_totals(self.data,self.directions,a,b)
        swimming=sum(t for _,t,_ in totals)
        self.direction_note.set(f'Видимое плавание: {swimming:.3f} с. Направление определяется по смещению вокруг центра кольца на изображении. '
                                'Если смещение мало или направление быстро меняется, этот шаг попадает в строку «Не определено».')
        for name,t,length in totals:
            share=f'{100*t/swimming:.2f}%' if swimming else '—'
            self.direction_table.insert('','end',values=(name,f'{t:.3f}',share,f'{length:.2f}'))

    def update_turns(self):
        self.turn_table.delete(*self.turn_table.get_children())
        self.turn_note.set('')
        ready=self.review is not None and self.interval is not None and not self.busy
        for button in (self.save_auto,self.save_review):
            button.configure(state='normal' if ready else 'disabled')
        self.check_turns.configure(state='disabled')
        if not ready:return
        rows=self.turn_rows()
        baseline=self.turn_rows(automatic=True)
        def totals(events):
            if self.review.square:
                counts=[sum(r.included and r.kind==kind for r in events) for kind in KINDS]
                return f'поворотов {counts[0]}, разворотов {counts[1]}.'
            count,left,right,unknown,doubt=summary(events)
            return f'{count} · влево {left}, вправо {right}, сторона не определена {unknown}. Сомнительных вне счёта {doubt}.'
        pending=sum(r.pending for r in rows)
        self.check_turns.configure(text=f'Проверить спорные эпизоды ({pending})',state='normal' if pending else 'disabled')
        self.turn_note.set(f'Кандидатов {len(baseline)}. Автоматически учтено {totals(baseline)} {self.baseline_note}\n'
                           f'С ручной проверкой учтено {totals(rows)}')
        for r in rows:
            t=self.data[r.frame,0]
            before=after=sector='—'
            if self.review.square:
                before=r.kind
                after=f'{r.auto.angle:.1f}°' if r.auto else '—'
            elif r.auto is not None:
                before='По часовой' if r.auto.incoming==1 else 'Против часовой'
                after='Против часовой' if r.auto.incoming==1 else 'По часовой'
                if r.frame==r.auto.frame:sector=NAMES[r.auto.sector]
            self.turn_table.insert('','end',iid=r.key,values=(f'{int(t)//60}:{t%60:06.3f}',sector,before,after,
                                   r.side,r.reason or (r.status if r.auto else 'Добавлен вручную')))

    def turn_rows(self,automatic=False):
        a,b=self.interval[:2]
        return [r for r in self.review.rows(automatic) if a<=self.data[r.frame,0]<=b]

    def pending_turns(self):
        return [r for r in self.turn_rows() if r.pending] if self.review and self.interval else []

    def review_pending(self):
        pending=self.pending_turns()
        if pending:self.open_review(pending[0].frame,pending[0].key)

    def open_review(self,frame,key=None):
        if self.review is None or self.busy:return
        self.stop()
        try:
            self.review.refresh()
            ReviewWindow(self,frame,key)
        except Exception as exc:messagebox.showerror('Ручная проверка разворотов',str(exc))

    def save_turns(self,only_auto):
        if self.review is None or not self.interval:return
        initial='Автоматический итог разворотов.csv' if only_auto else 'Сопоставление разворотов.csv'
        if self.review.square:
            initial='Автоматический итог поворотов.csv' if only_auto else 'Сопоставление поворотов.csv'
        name=choose_save_file(initialdir=self.folder,initialfile=initial,defaultextension='.csv',
                                         filetypes=[('Таблица CSV','*.csv')])
        if name:
            try:
                self.review.refresh()
                self.review.export(name,*self.interval[:2],only_auto)
                self.update_turns()
                self.note.set('Таблица сохранена: '+name)
            except Exception as exc:messagebox.showerror('Сохранение разворотов',str(exc))

    def show_minute(self,event):
        row=self.minute_table.identify_row(event.y) if event.keysym!='Return' else self.minute_table.focus()
        if not row or self.busy:return
        self.stop();self.tabs.select(self.video)
        self.display(self.data[:,0].searchsorted(self.minutes[int(row)].start,'right')-1)

    def save_minutes(self):
        if not self.minutes or self.busy:return
        a,b,_,_=self.interval
        name=choose_save_file(initialdir=self.folder,initialfile=f'По минутам {a:g}–{b:g} с.csv',
                                          defaultextension='.csv',filetypes=[('Таблица CSV','*.csv')])
        if not name:return
        try:
            with open(name,'w',encoding='utf-8-sig',newline='') as f:
                writer=csv.writer(f,delimiter=';')
                writer.writerow((*MINUTE_COLUMNS[:-1],'Кандидаты на разворот'))
                writer.writerows(row.values() for row in self.minutes)
            self.note.set('Таблица сохранена: '+name)
        except OSError as err:messagebox.showerror('Сохранение таблицы',str(err))

    def draw_laps(self):
        self.lap_table.delete(*self.lap_table.get_children())
        self.lap_note.set('')
        if self.interval is None:return
        if self.wall_center is None:
            self.lap_note.set('Для расчёта кругов требуется центр кольца.')
            return
        full=[arc for arc in self.laps if arc.full]
        clockwise=sum(arc.sign==1 for arc in full)
        self.lap_note.set(f'Полных кругов: {len(full)}. По часовой стрелке: {clockwise}, против: {len(full)-clockwise}. '
                          'Отсчёт внутри выбранного интервала. Двойной щелчок открывает начало на видео.')
        for i,arc in enumerate(self.laps):
            if not arc.full and not self.include_arcs.get():continue
            times=[f'{int(t)//60}:{t%60:06.3f}' for t in (arc.start,arc.end)]
            values=('Круг' if arc.full else 'Дуга','По часовой' if arc.sign==1 else 'Против часовой',
                    *times,f'{arc.end-arc.start:.3f}',f'{arc.degrees:.2f}')
            self.lap_table.insert('','end',iid=str(i),values=values)

    def show_lap(self,event):
        row=self.lap_table.identify_row(event.y) if event.keysym!='Return' else self.lap_table.focus()
        if not row or self.busy:return
        self.stop();self.tabs.select(self.video)
        self.display(self.data[:,0].searchsorted(self.laps[int(row)].start,'right')-1)

    def save_laps(self):
        if self.interval is None or self.wall_center is None or self.busy:return
        a,b,_,_=self.interval
        name=choose_save_file(initialdir=self.folder,initialfile=f'Круги {a:g}–{b:g} с.csv',
                                          defaultextension='.csv',filetypes=[('Таблица CSV','*.csv')])
        if not name:return
        try:
            with open(name,'w',encoding='utf-8-sig',newline='') as f:
                writer=csv.writer(f,delimiter=';')
                writer.writerow(('Вид','Направление','Начало, с','Конец, с','Длительность, с','Угол, °'))
                for key in self.lap_table.get_children():
                    arc=self.laps[int(key)]
                    values=self.lap_table.item(key,'values')
                    writer.writerow((*values[:2],*[f'{v:.6f}'.replace('.',',') for v in (arc.start,arc.end,arc.end-arc.start,arc.degrees)]))
            self.note.set('Таблица сохранена: '+name)
        except OSError as err:messagebox.showerror('Сохранение таблицы',str(err))

    def show_turn(self,event):
        row=self.turn_table.identify_row(event.y) if event.keysym!='Return' else self.turn_table.focus()
        if not row or self.busy:return
        selected=next((r for r in self.turn_rows() if r.key==row),None)
        if selected:self.open_review(selected.frame,selected.key)

    def show_swim(self,event):
        row=self.swim_table.identify_row(event.y) if event.keysym!='Return' else self.swim_table.focus()
        if not row or self.busy:return
        self.stop();self.tabs.select(self.video)
        self.display(self.data[:,0].searchsorted(self.swims[int(row)].start, side='right')-1)

    def show_peak(self,event):
        row=self.peak_table.identify_row(event.y) if event.keysym!='Return' else self.peak_table.focus()
        if not row or row=='empty' or self.busy:return
        self.stop();self.tabs.select(self.video)
        self.display(self.data[:,0].searchsorted(self.peaks[int(row)].start, side='right')-1)

    def save_swims(self):
        if self.interval is None or self.busy:return
        a,b,_,_=self.interval
        activity='Заплывы'
        name=choose_save_file(initialdir=self.folder,initialfile=f'{activity} {a:g}–{b:g} с.csv',
                                          defaultextension='.csv',filetypes=[('Таблица CSV','*.csv')])
        if not name:return
        try:
            with open(name,'w',newline='',encoding='utf-8-sig') as f:
                writer=csv.writer(f,delimiter=';')
                writer.writerow(('Фрагмент','Начало, с','Конец, с','Длительность, с','Путь, пиксели','Средняя скорость, пиксели/с','Левая граница','Правая граница'))
                for i,s in enumerate(self.swims,1):
                    numbers=[f'{v:.3f}'.replace('.',',') for v in (s.start,s.end,s.duration,s.path,s.path/s.duration)]
                    writer.writerow((i,*numbers,s.left,s.right))
            self.note.set('Таблица сохранена: '+name)
        except OSError as err:messagebox.showerror('Сохранение таблицы',str(err))

    def show_pause(self,event):
        row=self.pause_table.identify_row(event.y) if event.keysym!='Return' else self.pause_table.focus()
        if not row or self.busy or self.interval is None:return
        a,b,_,_=self.interval
        start=selected_pauses(self.pauses,a,b)[int(row)].start
        self.stop();self.tabs.select(self.video)
        self.display(self.data[:,0].searchsorted(max(0,start-1)))
    def draw(self):
        g=self.graph;g.delete('all')
        if self.interval is None:return
        a,b,k,d=self.interval;w=g.winfo_width();h=g.winfo_height()
        if w<80 or h<80:return
        g.create_text(12,10,anchor='nw',text='Траектория в кадре',fill='#284a43');g.create_text(w*.52,10,anchor='nw',text=f'Скорость метки, {self.unit}/с',fill='#284a43')
        W=self.cap.get(cv2.CAP_PROP_FRAME_WIDTH);H=self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        fac=min((w*.47-15)/W,(h-68)/H)
        g.create_rectangle(10,40,10+W*fac,40+H*fac,outline='#b7c6c0')
        def line(points):
            if len(points)>=4:g.create_line(*points,fill='#007565',width=1.4)
        pts=[];prev=0
        for ti,s,x,y,dt,ds in d:
            if s!=prev:line(pts);pts=[]
            if s:pts.extend((10+x*fac,40+y*fac))
            prev=s
        line(pts)
        # One-second means calculated separately within each observed segment.
        bins={}
        for ti,s,x,y,dt,ds in d[1:]:
            if dt:
                key=(s,int(ti-a));v=bins.setdefault(key,[0.,0.,0.]);v[0]+=ti*dt;v[1]+=dt;v[2]+=ds
        vmax=max([v[2]/(k*v[1]) for v in bins.values()]+[1]);left=w*.53;right=w-12;bottom=h-35;top=40
        g.create_line(left,top,left,bottom,right,bottom,fill='#a3b6b0')
        for x,y,txt in [(left,top,f'{vmax:.1f}'),(left,bottom+12,f'{a:g} с'),(right-20,bottom+12,f'{b:g} с')]:g.create_text(x,y,text=txt,anchor='center',fill='#38514b')
        pts=[];prev=0
        for (s,_),(weighted,dt,ds) in bins.items():
            if s!=prev:line(pts);pts=[]
            x=left+(right-left)*(weighted/dt-a)/(b-a);y=bottom-(bottom-top)*ds/(k*dt*vmax)
            pts.extend((x,y));g.create_oval(x-1,y-1,x+1,y+1,fill='#007565',outline='');prev=s
        line(pts)
    def save_plot(self):
        self.calculate()
        if self.interval is None:return
        a,b,k,d=self.interval
        name=choose_save_file(title='Сохранить график выбранного интервала',initialdir=self.folder,
            initialfile=f'Движение {a:g}–{b:g} с.png',defaultextension='.png',filetypes=[('Изображение PNG','*.png')])
        if not name:return
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            from itertools import groupby
            fig=Figure(figsize=(10,5),layout='constrained')
            FigureCanvasAgg(fig)
            path,speed=fig.subplots(1,2)
            for seg,items in groupby(d,key=lambda row:row[1]):
                run=np.array(list(items))
                if not seg:continue
                path.plot(run[:,2],run[:,3],color='#08796e',lw=1)
                if len(run)<2:continue
                bins=[]
                for _,steps in groupby(run[1:],key=lambda row:int(row[0]-a)):
                    values=np.array(list(steps));weights=values[:,4]
                    if weights.sum()>0:
                        bins.append((np.average(values[:,0],weights=weights),sum(values[:,5])/(k*sum(weights))))
                if bins:speed.plot(*zip(*bins),color='#08796e',marker='.',lw=1)
            path.set(xlim=(0,self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)),ylim=(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT),0),aspect='equal',title='Траектория',xlabel='x, пиксели',ylabel='y, пиксели')
            speed.set(xlim=(a,b),ylim=(0,None),title='Скорость метки по секундным интервалам',xlabel='Время, с',ylabel=self.unit+'/с')
            fig.suptitle(f'{self.folder.name}  ·  {a:g}–{b:g} с',fontsize=12)
            fig.supxlabel(self.metric.get()+(f'   ·   {k:g} пикселей/см' if self.unit=='см' else ''),fontsize=9)
            fig.savefig(name,dpi=150)
            self.note.set('График сохранён: '+name)
        except Exception as err:messagebox.showerror('Сохранение графика',str(err))

    def show_folder(self):
        if self.folder:os.startfile(shell_path(self.folder))
    def close(self):
        if self.batch is not None and self.batch.winfo_exists():
            self.batch.close(after_close=self.close)
            return
        if self.busy:
            self.closing=True;self.cancel.set();self.note.set('Завершаю обработку…');return
        self.stop()
        if self.poll_timer is not None:
            self.root.after_cancel(self.poll_timer)
            self.poll_timer=None
        if self.cap:self.cap.release()
        self.close_position_source()
        self.root.destroy()

if __name__=='__main__':
    io_path(INPUT).mkdir(parents=True,exist_ok=True)
    io_path(OUTPUT).mkdir(parents=True,exist_ok=True)
    root=tk.Tk()
    window=Window(root)
    if len(sys.argv)>1:
        path=Path(sys.argv[1])
        if path.is_dir():window.load(path)
        elif path.suffix.lower()=='.csv':window.open_result_file(path)
        else:window.open_source(path)
    root.mainloop()
