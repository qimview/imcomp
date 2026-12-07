"""Read-only side-by-side comparison widget for text files."""

from __future__ import annotations

import difflib
from typing import Optional

from PySide6 import QtGui, QtWidgets

from .text_file_editor import TextFileEditor


class TextFileComparison(QtWidgets.QWidget):
    """Display two text files side by side with changed lines highlighted."""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.left = TextFileEditor()
        self.right = TextFileEditor()
        self.left.editor.setReadOnly(True)
        self.right.editor.setReadOnly(True)

        splitter = QtWidgets.QSplitter()
        splitter.addWidget(self.left)
        splitter.addWidget(self.right)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

    def load_files(self, left_path: str, right_path: str) -> None:
        self.left.load_file(left_path)
        self.right.load_file(right_path)
        self._highlight_differences()

    def set_texts(self, left_text: str, right_text: str) -> None:
        self.left.set_text(left_text)
        self.right.set_text(right_text)
        self._highlight_differences()

    def _highlight_differences(self) -> None:
        left_lines = self.left.text().splitlines()
        right_lines = self.right.text().splitlines()
        matcher = difflib.SequenceMatcher(a=left_lines, b=right_lines)
        left_ranges: list[tuple[int, int]] = []
        right_ranges: list[tuple[int, int]] = []

        for tag, left_start, left_end, right_start, right_end in matcher.get_opcodes():
            if tag != "equal":
                left_ranges.append((left_start, left_end))
                right_ranges.append((right_start, right_end))

        self._apply_line_highlights(self.left.editor, left_ranges, "#ffd6d6")
        self._apply_line_highlights(self.right.editor, right_ranges, "#d8f3dc")
        self.left.editor.verticalScrollBar().valueChanged.connect(
            self.right.editor.verticalScrollBar().setValue
        )
        self.right.editor.verticalScrollBar().valueChanged.connect(
            self.left.editor.verticalScrollBar().setValue
        )

    @staticmethod
    def _apply_line_highlights(
        editor: QtWidgets.QPlainTextEdit,
        ranges: list[tuple[int, int]],
        color: str,
    ) -> None:
        selections: list[QtWidgets.QTextEdit.ExtraSelection] = []
        for start, end in ranges:
            if start == end:
                continue
            cursor = editor.textCursor()
            cursor.movePosition(QtGui.QTextCursor.MoveOperation.Start)
            cursor.movePosition(QtGui.QTextCursor.MoveOperation.Down, n=start)
            cursor.movePosition(QtGui.QTextCursor.MoveOperation.StartOfLine)
            cursor.setPosition(
                editor.document().findBlockByLineNumber(end - 1).position(),
                QtGui.QTextCursor.MoveMode.KeepAnchor,
            )
            cursor.movePosition(
                QtGui.QTextCursor.MoveOperation.EndOfLine,
                QtGui.QTextCursor.MoveMode.KeepAnchor,
            )
            selection = QtWidgets.QTextEdit.ExtraSelection()
            selection.cursor = cursor
            selection.format.setBackground(QtGui.QColor(color))
            selections.append(selection)
        editor.setExtraSelections(selections)
