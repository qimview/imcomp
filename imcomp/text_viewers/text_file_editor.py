"""Qt widgets for editing text and JSON files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from PySide6 import QtCore, QtGui, QtWidgets


class TextSyntaxHighlighter(QtGui.QSyntaxHighlighter):
    """Apply lightweight syntax highlighting to common text formats."""

    _LANGUAGES = {
        ".c": "c",
        ".cc": "cpp",
        ".cpp": "cpp",
        ".cxx": "cpp",
        ".h": "c",
        ".hh": "cpp",
        ".hpp": "cpp",
        ".hxx": "cpp",
        ".ini": "ini",
        ".cfg": "ini",
        ".json": "json",
        ".md": "markdown",
        ".markdown": "markdown",
        ".py": "python",
        ".pyw": "python",
        ".sh": "shell",
        ".bash": "shell",
        ".zsh": "shell",
        ".xml": "xml",
        ".html": "xml",
        ".htm": "xml",
        ".yaml": "yaml",
        ".yml": "yaml",
    }

    def __init__(self, document: QtGui.QTextDocument, language: str = "plain") -> None:
        super().__init__(document)
        self.language = language
        self._formats = {
            "key": self._format("#0451a5"),
            "string": self._format("#a31515"),
            "number": self._format("#098658"),
            "literal": self._format("#0000ff"),
            "punctuation": self._format("#444444"),
            "comment": self._format("#008000"),
            "keyword": self._format("#0000ff"),
            "type": self._format("#267f99"),
            "decorator": self._format("#795e26"),
            "heading": self._format("#800080"),
            "section": self._format("#af00db"),
        }

    @staticmethod
    def _format(color: str) -> QtGui.QTextCharFormat:
        text_format = QtGui.QTextCharFormat()
        text_format.setForeground(QtGui.QColor(color))
        return text_format

    @classmethod
    def language_for_path(cls, path: Optional[str]) -> str:
        if not path:
            return "plain"
        return cls._LANGUAGES.get(Path(path).suffix.lower(), "plain")

    def set_language(self, language: str) -> None:
        self.language = language
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        if self.language == "markdown":
            self._highlight_markdown(text)
        elif self.language == "xml":
            self._highlight_xml(text)
        elif self.language == "ini":
            self._highlight_ini(text)
        else:
            self._highlight_code(text)

    def _highlight_code(self, text: str) -> None:
        comment_pattern = r"//[^\n]*|/\*.*?\*/" if self.language in {"c", "cpp"} else r"#.*"
        if self.language == "python":
            comment_pattern = r"#.*"
        self._apply(comment_pattern, "comment")

        if self.language in {"c", "cpp"}:
            keywords = (
                "alignas|alignof|auto|bool|break|case|catch|class|const|constexpr|"
                "continue|default|delete|do|else|enum|explicit|export|extern|for|"
                "friend|goto|if|inline|namespace|new|noexcept|nullptr|operator|"
                "private|protected|public|return|sizeof|static|struct|switch|"
                "template|this|throw|try|typedef|typename|union|using|virtual|"
                "void|volatile|while"
            )
            types = (
                "char|double|float|int|long|short|signed|size_t|string|uint8_t|"
                "uint16_t|uint32_t|uint64_t|unsigned|vector"
            )
        elif self.language == "python":
            keywords = (
                "and|as|assert|async|await|break|case|class|continue|def|del|elif|"
                "else|except|finally|for|from|global|if|import|in|is|lambda|match|"
                "nonlocal|not|or|pass|raise|return|try|while|with|yield"
            )
            types = "bool|bytes|dict|float|int|list|None|set|str|tuple"
            self._apply(r"@[A-Za-z_][A-Za-z0-9_]*", "decorator")
        elif self.language in {"yaml", "shell"}:
            keywords = "if|then|else|elif|fi|for|while|in|do|done|case|esac|function"
            types = "true|false|null|yes|no"
        else:
            keywords = "true|false|null"
            types = ""

        self._apply(rf"\b({keywords})\b", "keyword")
        if types:
            self._apply(rf"\b({types})\b", "type")
        self._apply(r"-?\b\d+(\.\d+)?([eE][+-]?\d+)?\b", "number")
        self._apply(r'"([^"\\]|\\.)*"|\'([^\'\\]|\\.)*\'|`[^`]*`', "string")
        if self.language == "json":
            self._apply(r'"([^"\\]|\\.)*"(?=\s*:)', "key")
            self._apply(r"\b(true|false|null)\b", "literal")
            self._apply(r"[{}\[\],:]", "punctuation")

    def _highlight_markdown(self, text: str) -> None:
        self._apply(r"^\s{0,3}#{1,6}\s+.*$", "heading")
        self._apply(r"`[^`]+`", "string")
        self._apply(r"\*\*[^*]+\*\*|__[^_]+__", "keyword")
        self._apply(r"\*[^*]+\*|_[^_]+_", "type")
        self._apply(r"\[[^\]]+\]\([^)]+\)", "decorator")
        self._apply(r"^\s{0,3}(>\s|[-*+]\s|\d+\.\s).*$", "punctuation")

    def _highlight_xml(self, text: str) -> None:
        self._apply(r"<!--.*?-->", "comment")
        self._apply(r"</?[A-Za-z_:][^>]*>", "keyword")
        self._apply(r"\b[A-Za-z_:][A-Za-z0-9_.:-]*(?=\s*=)", "type")
        self._apply(r'"[^"]*"|\'[^\']*\'', "string")

    def _highlight_ini(self, text: str) -> None:
        self._apply(r"^\s*[#;].*$", "comment")
        self._apply(r"^\s*\[[^]]+\]\s*$", "section")
        self._apply(r"^\s*[A-Za-z_][A-Za-z0-9_.-]*(?=\s*=)", "key")
        self._apply(r'"[^"]*"|\'[^\']*\'', "string")

    def _apply(self, pattern: str, format_name: str) -> None:
        expression = QtCore.QRegularExpression(pattern)
        match = expression.match(self.currentBlock().text())
        while match.hasMatch():
            self.setFormat(match.capturedStart(), match.capturedLength(), self._formats[format_name])
            match = expression.match(self.currentBlock().text(), match.capturedEnd())


class JsonSyntaxHighlighter(TextSyntaxHighlighter):
    """Backward-compatible JSON-specific highlighter."""

    def __init__(self, document: QtGui.QTextDocument) -> None:
        super().__init__(document, "json")


class TextFileEditor(QtWidgets.QWidget):
    """A reusable UTF-8 text-file editor."""

    file_changed = QtCore.Signal(str)
    modified_changed = QtCore.Signal(bool)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.editor = QtWidgets.QPlainTextEdit()
        self.editor.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self._set_editor_palette()
        self.editor.document().modificationChanged.connect(self.modified_changed)
        self.highlighter = TextSyntaxHighlighter(self.editor.document())

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.editor)

        self._path: Optional[Path] = None

    def _set_editor_palette(self) -> None:
        palette = self.editor.palette()
        palette.setColor(QtGui.QPalette.ColorRole.Base, QtGui.QColor("#ffffff"))
        palette.setColor(QtGui.QPalette.ColorRole.AlternateBase, QtGui.QColor("#f5f5f5"))
        palette.setColor(QtGui.QPalette.ColorRole.Text, QtGui.QColor("#202020"))
        palette.setColor(QtGui.QPalette.ColorRole.Highlight, QtGui.QColor("#cce8ff"))
        palette.setColor(QtGui.QPalette.ColorRole.HighlightedText, QtGui.QColor("#000000"))
        self.editor.setPalette(palette)
        self.editor.setStyleSheet(
            "QPlainTextEdit { background: #ffffff; color: #202020; }"
        )

    @property
    def path(self) -> Optional[Path]:
        return self._path

    @property
    def is_modified(self) -> bool:
        return self.editor.document().isModified()

    def set_text(self, text: str, path: Optional[str] = None) -> None:
        self.editor.setPlainText(text)
        self.editor.document().setModified(False)
        self._path = Path(path) if path is not None else None
        self.highlighter.set_language(TextSyntaxHighlighter.language_for_path(path))
        self.file_changed.emit(str(self._path) if self._path else "")

    def text(self) -> str:
        return self.editor.toPlainText()

    def load_file(self, path: str) -> None:
        file_path = Path(path)
        try:
            text = file_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise RuntimeError(f"Unable to read text file '{file_path}': {error}") from error
        self.set_text(text, str(file_path))

    def save_file(self, path: Optional[str] = None) -> Path:
        file_path = Path(path) if path is not None else self._path
        if file_path is None:
            raise ValueError("A path is required to save a text file")
        try:
            file_path.write_text(self.text(), encoding="utf-8", newline="")
        except (OSError, UnicodeError) as error:
            raise RuntimeError(f"Unable to write text file '{file_path}': {error}") from error
        self._path = file_path
        self.editor.document().setModified(False)
        self.file_changed.emit(str(file_path))
        return file_path


class JsonFileEditor(TextFileEditor):
    """A JSON editor with highlighting, formatting, and a parsed tree view."""

    validation_changed = QtCore.Signal(bool, str)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.highlighter.set_language("json")
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["JSON", "Value"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumWidth(220)

        splitter = QtWidgets.QSplitter()
        splitter.addWidget(self.editor)
        splitter.addWidget(self.tree)
        self.layout().replaceWidget(self.editor, splitter)
        self.editor.setParent(splitter)
        self.editor.textChanged.connect(self._update_tree)
        self._update_tree()

    def set_text(self, text: str, path: Optional[str] = None) -> None:
        super().set_text(text, path)
        self.highlighter.set_language("json")

    def format_json(self) -> None:
        try:
            value = json.loads(self.text())
        except json.JSONDecodeError as error:
            self.validation_changed.emit(False, self._error_message(error))
            raise ValueError(self._error_message(error)) from error
        self.editor.setPlainText(json.dumps(value, indent=4, ensure_ascii=False) + "\n")
        self.editor.document().setModified(True)
        self._update_tree()
        self.validation_changed.emit(True, "")

    def validate_json(self) -> bool:
        try:
            json.loads(self.text())
        except json.JSONDecodeError as error:
            self.validation_changed.emit(False, self._error_message(error))
            return False
        self.validation_changed.emit(True, "")
        return True

    @staticmethod
    def _error_message(error: json.JSONDecodeError) -> str:
        return f"{error.msg} at line {error.lineno}, column {error.colno}"

    def _update_tree(self) -> None:
        self.tree.clear()
        try:
            value = json.loads(self.text())
        except json.JSONDecodeError:
            self.validation_changed.emit(False, "Invalid JSON")
            return
        self._add_value(self.tree.invisibleRootItem(), "root", value)
        self.validation_changed.emit(True, "")

    def _add_value(self, parent: QtWidgets.QTreeWidgetItem, name: str, value: object) -> None:
        if isinstance(value, dict):
            item = QtWidgets.QTreeWidgetItem(parent, [name, "object"])
            for key, child in value.items():
                self._add_value(item, str(key), child)
        elif isinstance(value, list):
            item = QtWidgets.QTreeWidgetItem(parent, [name, "array"])
            for index, child in enumerate(value):
                self._add_value(item, str(index), child)
        else:
            QtWidgets.QTreeWidgetItem(parent, [name, self._display_value(value)])

    @staticmethod
    def _display_value(value: object) -> str:
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)
