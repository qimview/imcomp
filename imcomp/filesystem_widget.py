import os
from typing                         import Any, Callable
from   qimview.utils.qt_imports     import QtWidgets, QtCore, QtGui
from   qimview.image_readers        import gb_image_reader


class EmptyIconProvider(QtWidgets.QFileIconProvider):
    def icon(self, _):
        return QtGui.QIcon()


class FileSystemSortProxyModel(QtCore.QSortFilterProxyModel):
    """Sort modification dates chronologically instead of by display text."""

    DATE_MODIFIED_COLUMN = 3

    def lessThan(self, left, right):
        if left.column() == self.DATE_MODIFIED_COLUMN:
            model = self.sourceModel()
            if isinstance(model, QtWidgets.QFileSystemModel):
                left_date = model.fileInfo(left).lastModified()
                right_date = model.fileInfo(right).lastModified()
                left_timestamp = left_date.toMSecsSinceEpoch()
                right_timestamp = right_date.toMSecsSinceEpoch()
                if left_timestamp != right_timestamp:
                    return left_timestamp < right_timestamp

        return super().lessThan(left, right)


class FileSystemWidget:
    
    def __init__(self,  params: dict[str, Any], selection_callback: Callable):

        self.params              : dict[str, Any]      = params
        self._selection_callback : Callable            = selection_callback

        self._folder_select      : QtWidgets.QComboBox = QtWidgets.QComboBox()
        self._vertical_layout                          = QtWidgets.QVBoxLayout()
        self.widget = QtWidgets.QWidget()
        self.widget.setLayout(self._vertical_layout)
        
    def create(self):
        
        # user paths
        user_path = os.path.expanduser('~')
        std_paths = [os.path.expanduser('~'), os.getcwd()]
        # picture path
        picture_path = os.path.join(user_path, "Pictures")
        if os.path.isdir(picture_path):
            std_paths.append(picture_path)

        # command line folders paths
        sets_folders = []
        for image_set in self.params['image_sets']:
            dir = image_set['directory']
            if dir not in sets_folders:
                sets_folders.append(dir)

        # --- root folder selection
        # self._folder_select.setMaximumWidth(int(self.width()/3))
        self._folder_select.addItems(sets_folders)
        self._folder_select.addItems(std_paths)
        self._folder_select.addItem("Root")
        self._folder_select.currentIndexChanged.connect(self.folder_select_changed)
        self._user_filters = QtWidgets.QLineEdit()
        self._vertical_layout.addWidget(self._folder_select)
        self._vertical_layout.addWidget(self._user_filters)
        self._checkboxes_layout = QtWidgets.QHBoxLayout()

        self._file_filters_disables_cb : QtWidgets.QCheckBox = QtWidgets.QCheckBox("Filter disables")
        self._checkboxes_layout.addWidget(self._file_filters_disables_cb)
        self._file_filters_disables_cb.clicked.connect(self._set_user_filters)

        self._file_filters_include_default : QtWidgets.QCheckBox = QtWidgets.QCheckBox("include default")
        self._checkboxes_layout.addWidget(self._file_filters_include_default)
        self._file_filters_include_default.clicked.connect(self._set_user_filters)

        self._vertical_layout.addLayout(self._checkboxes_layout)
        self._user_filters.textEdited.connect(self._set_user_filters)

        # --- filesystem tree view/model
        self.model : QtWidgets.QFileSystemModel = QtWidgets.QFileSystemModel()
        # Set user home directory as root
        #print(f"set model root path to {user_path}")
        self.model.setRootPath(user_path)
        # self.model.setFilters(QDir::Files | QDir::AllDirs | QDir::NoDotAndDotDot)
        # *.dxr DXO image format
        # *.ARW sony raw image format

        extension_list = gb_image_reader.extensions()
        extension_list.extend([
            '*.pdf',
            '*.MP4', '*.360', '*.txt', '*.json', '*.cfg', '*.ini', '*.log',
            '*.md', '*.markdown', '*.csv', '*.xml', '*.yaml', '*.yml', '*.py', '*.cmake',
            '*.h', '*.hpp', '*.c', '*.cpp',
        ])
        full_list = []
        for e in extension_list:
            if e.lower() not in full_list:
                full_list.append(f'*{e}')
            if e.upper() not in full_list:
                full_list.append(f'*{e}')

        self.model.setNameFilters(full_list)
        self.model.setIconProvider(EmptyIconProvider())
        self.filesystem_tree = QtWidgets.QTreeView()

        # To enable sorting
        self.proxy_model = FileSystemSortProxyModel()
        self.proxy_model.setSourceModel(self.model)

        self.filesystem_tree.setModel(self.proxy_model)
        self.filesystem_tree.setUniformRowHeights(True)

        print(f" root index is {self.filesystem_tree.rootIndex()}")
        self.filesystem_tree.setRootIndex(self.proxy_model.mapFromSource(self.model.index(self._folder_select.currentText())))

        self.filesystem_tree.setAnimated(False)
        self.filesystem_tree.setIndentation(20)
        self.filesystem_tree.setSortingEnabled(True)
        self.filesystem_tree.setWindowTitle("Dir View")
        # self.filesystem_tree.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectItems)
        self.filesystem_tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.filesystem_tree.selectionModel().selectionChanged.connect( self.on_filesystem_selection_changed)
        self._vertical_layout.addWidget(self.filesystem_tree)

    def _set_user_filters(self):
        extension_list = gb_image_reader.extensions()
        extension_list.extend([
            '*.pdf',
            '*.MP4', '*.360', '*.txt', '*.json', '*.cfg', '*.ini', '*.log',
            '*.md', '*.markdown', '*.csv', '*.xml', '*.yaml', '*.yml', '*.py', '*.cmake',
            '*.h', '*.hpp', '*.c', '*.cpp',
        ])
        full_list = []
        if self._file_filters_include_default.isChecked():
            for e in extension_list:
                if e.lower() not in full_list:
                    full_list.append(f'*{e}')
                if e.upper() not in full_list:
                    full_list.append(f'*{e}')

        user_filters = self._user_filters.text()
        if user_filters != "":
            for f in user_filters.split(';'):
                full_list.append(f)
        self.model.setNameFilters(full_list)
        self.model.setNameFilterDisables(self._file_filters_disables_cb.isChecked())
        self.proxy_model.setSourceModel(self.model)
        self.filesystem_tree.setModel(self.proxy_model)
        self.filesystem_tree.setRootIndex(self.proxy_model.mapFromSource(self.model.index(self._folder_select.currentText())))

    def folder_select_changed(self, pos):
        current_text = self._folder_select.currentText()
        if current_text.lower() == "root":
            current_index = QtCore.QModelIndex()
        else:
            current_index = self.model.index(self._folder_select.currentText())
        self.filesystem_tree.setRootIndex(self.proxy_model.mapFromSource(current_index))

    def on_filesystem_selection_changed(self, selected, deselected):
        #print("selectedIndexes ", self.filesystem_tree.selectedIndexes())
        selection_list = self.filesystem_tree.selectedIndexes()
        #print("selection_list size {}".format(len(selection_list)))
        file_list = []
        for index in selection_list:
            selected = index
            indexItem = self.proxy_model.index(selected.row(), 0, selected.parent())  # print(indexItem)
            filePath = self.model.filePath(self.proxy_model.mapToSource(indexItem))
            if filePath not in file_list:
                file_list.append(filePath)
        print(f"file_list {file_list}")
        self._selection_callback(file_list)

    def set_next_row(self):
        nextIndex = self.filesystem_tree.indexBelow(self.filesystem_tree.currentIndex())
        while nextIndex.flags() != QtGui.Qt.ItemFlag.NoItemFlags and not nextIndex.flags()&QtGui.Qt.ItemFlag.ItemIsEnabled:
            nextIndex = self.filesystem_tree.indexBelow(nextIndex)
        if nextIndex.flags() != QtGui.Qt.ItemFlag.NoItemFlags:
            self.filesystem_tree.setCurrentIndex(nextIndex)
            widget = QtWidgets.QApplication.instance().widgetAt(QtGui.QCursor.pos())
            if widget: widget.setFocus()

    def set_previous_row(self):
        nextIndex = self.filesystem_tree.indexAbove(self.filesystem_tree.currentIndex())
        while nextIndex.flags() != QtGui.Qt.ItemFlag.NoItemFlags and not nextIndex.flags()&QtGui.Qt.ItemFlag.ItemIsEnabled:
            nextIndex = self.filesystem_tree.indexAbove(nextIndex)
        if nextIndex.flags() != QtGui.Qt.ItemFlag.NoItemFlags:
            self.filesystem_tree.setCurrentIndex(nextIndex)
            widget = QtWidgets.QApplication.instance().widgetAt(QtGui.QCursor.pos())
            if widget: widget.setFocus()
