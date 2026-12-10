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

"""Время обработки от монотонных часов. Доля работы задаётся обработчиком видео."""
import math
import time


def duration(seconds):
    minutes, seconds = divmod(max(0, math.ceil(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f'{hours} ч {minutes:02d} мин'
    if minutes:
        return f'{minutes} мин {seconds:02d} с'
    return f'{seconds} с'


class ProcessingTime:
    def __init__(self):
        self.started = time.monotonic()
        self.sample = self.started
        self.fraction = 0.

    def update(self, fraction):
        if fraction > self.fraction:
            self.sample = time.monotonic()
            self.fraction = min(fraction, 1.)

    def text(self):
        now = time.monotonic()
        elapsed = now - self.started
        observed = self.sample - self.started
        if self.fraction >= 1:
            return f'Затрачено {duration(elapsed)}'
        left = 'оцениваю…'
        if self.fraction > 0 and observed >= 1:
            remaining = observed / self.fraction - elapsed
            if remaining >= 1:
                left = 'около ' + duration(remaining)
            elif self.fraction >= .98:
                left = 'меньше минуты'
            else:
                left = 'уточняется…'
        return f'Прошло {duration(elapsed)} · Осталось {left}'
