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

"""Read the original 1.5.0 result format and preserve its vocabulary on edits."""
FILES = {
    'Corrected trajectory.csv': 'Исправленная траектория.csv',
    'Trajectory.csv': 'Траектория.csv', 'Geometry.json': 'Геометрия.json',
    'Tracking preview.avi': 'Проверка.avi', 'Unmarked patches.avi': 'Фон под меткой.avi',
    'Automatic reversals.csv': 'Автоматические развороты.csv',
    'Square arena turns.csv': 'Повороты квадратного поля.csv',
    'Reviewed reversals.csv': 'Проверенные развороты.csv',
    'Manual reversal review.sqlite3': 'Ручная проверка разворотов.sqlite3',
    'Events.sqlite3': 'События.sqlite3', 'Outer wall marks.json': 'Метки внешней стенки.json',
    'Arena zones.csv': 'Зоны арены.csv', 'Zone transitions.csv': 'Переходы между зонами.csv',
}

VALUES = {
    'Вправо': 'Right', 'Влево': 'Left', 'Не определена': 'Undetermined',
    'Поворот': 'Turn', 'Разворот': 'Reversal', 'Подтверждён': 'Confirmed',
    'Отклонён': 'Rejected', 'Сомнительное событие': 'Uncertain event',
    'Да': 'Yes', 'Нет': 'No', 'Кадр с 1': 'Frame (1-based)', 'Время, с': 'Time, s',
    'Угол курса, °': 'Heading change, °', 'Сторона': 'Side', 'Тип': 'Type',
    'Интервал, с': 'Interval, s', 'Направление до': 'Incoming direction',
    'По часовой': 'Clockwise', 'Против часовой': 'Counterclockwise',
    'Сторона рыбки': 'Fish turn side', 'Основание': 'Basis', 'По траектории': 'Trajectory-based',
    'Папка результата для продолжения проверки': 'Result folder for resuming review',
}
ORIGINAL = {value: key for key, value in VALUES.items()}


def original_format(folder):
    return not (folder/'Trajectory.csv').exists() and (folder/FILES['Trajectory.csv']).is_file()


def result_path(folder, name):
    return folder / (FILES[name] if original_format(folder) else name)


def english(value):
    return VALUES.get(value, value)
