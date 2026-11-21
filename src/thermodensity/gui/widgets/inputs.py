"""Shared UTC, table and selectable text widgets."""

import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from PySide6.QtCore import QDateTime, Qt, QTimeZone
from PySide6.QtWidgets import QDateTimeEdit, QLabel, QPlainTextEdit, QTableWidget, QTableWidgetItem


def utc_edit(value: datetime) -> QDateTimeEdit:
    edit = QDateTimeEdit()
    edit.setTimeZone(QTimeZone.utc())
    edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
    edit.setCalendarPopup(True)
    edit.setDateTime(QDateTime.fromString(value.isoformat(), Qt.DateFormat.ISODate))
    return edit


def utc_text(edit: QDateTimeEdit) -> str:
    return edit.dateTime().toString(Qt.DateFormat.ISODate)


def text_box() -> QPlainTextEdit:
    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    return widget


def display_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def label(text: str) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    widget.setWordWrap(True)
    return widget


def rows_to_table(table: QTableWidget, names: Sequence[str], rows: Iterable[Sequence[Any]]) -> None:
    table.clear()
    table.setRowCount(0)
    table.setColumnCount(len(names))
    table.setHorizontalHeaderLabels(names)
    for index, row in enumerate(rows):
        table.insertRow(index)
        for column, value in enumerate(row):
            item = QTableWidgetItem("" if value is None else str(value))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(index, column, item)
    table.horizontalHeader().setStretchLastSection(True)
