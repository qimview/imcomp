
import os
import copyreg
import multiprocessing
import types
import psutil

from qimview.utils.qt_imports       import QtWidgets, QtCore, QtGui
from qimview.utils.viewer_image     import *
from qimview.utils.menu_selection   import MenuSelection
from qimview.image_viewers          import MultiView, ViewerType
from .imcomp_table                  import ImCompTable
from qimview.cache                  import ImageCache, FileCache
from qimview.image_readers          import gb_image_reader
from typing                         import Optional, Any, Dict
from .imcomp_config                 import ImCompConfig
from .text_viewers                  import JsonFileEditor, MarkdownFileEditor, TextFileComparison
from .text_viewers                  import TextFileEditor
# Only enable vlc player for windows by default

userconf = ImCompConfig.user_config()
try:
    use_vlc_player = userconf.get_boolean('VIDEOPLAYER','UseVLC')
    print(f"use_vlc_player {use_vlc_player}")
except Exception as e:
    print(f"Failed to get UseVLC config {e}")
    use_vlc_player = False # sys.platform == "win32"

try:
    from qimview.video_player.video_player_av import VideoPlayerAV as VideoPlayer
    has_video_player = True
except Exception as e:
    print(f"Failed to import VideoPlayerAV: {e}")
    has_video_player = False

from imcomp import fill_table_data

# import matplotlib
# from matplotlib import cm
# matplotlib.rcParams.update({'font.size': 22})


# Deal with compatibility issues of different Qt versions
if hasattr(QtCore.Qt, 'Vertical'):
    QT_ORIENTATION = QtCore.Qt
else:
    QT_ORIENTATION = QtCore.Qt.Orientation


def _pickle_method(m):
    if m.__self__ is None:
        return getattr, (m.__self__.__class__, m.__func__.__name__)
    else:
        return getattr, (m.__self__, m.__func__.__name__)

copyreg.pickle(types.MethodType, _pickle_method)


def is_float_number(s):
    """ Returns True is string is a number. """
    try:
        float(s)
        return True
    except ValueError:
        return False


def is_int_number(s):
    """ Returns True is string is a number. """
    try:
        int(s)
        return True
    except ValueError:
        return False

class ParallelImageRead:
    """ Not used? """
    def __init__(self):
        pass

    def __call__(self, image_filename):
        try:
            cv2_im = gb_image_reader.read(image_filename)
        except Exception as e:
            print("Failed to load image {0}: {1}".format(image_filename, e))
            return None
        else:
            return cv2_im

    def process(self, image_list):
        pool = multiprocessing.Pool()
        return pool.map(self, image_list)

class EmptyIconProvider(QtWidgets.QFileIconProvider):
    def icon(self, _):
        return QtGui.QIcon()


class FileSystemSortProxyModel(QtCore.QSortFilterProxyModel):
    """Sort QFileSystemModel's displayed modification date chronologically."""

    DATE_MODIFIED_COLUMN = 3

    def lessThan(self, left, right):
        if left.column() == self.DATE_MODIFIED_COLUMN:
            model = self.sourceModel()
            if isinstance(model, QtWidgets.QFileSystemModel):
                left_date = model.fileInfo(left).lastModified()
                right_date = model.fileInfo(right).lastModified()
                if left_date != right_date:
                    return left_date < right_date

        return super().lessThan(left, right)


class ImCompWindow(QtWidgets.QMainWindow):

    """
    Main class that controls the interface
    """
    def __init__(self, parent=None,
                    viewer_mode = ViewerType.QT_VIEWER):
        super(ImCompWindow, self).__init__(parent)

        self.main_widget = QtWidgets.QWidget(self)
        # no edits
        # self.table_widget.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)

        self.create_menu()

        self.menu_compute = self.menuBar().addMenu(self.tr('Compute'))
        start_bc = self.menu_compute.addAction(self.tr('Resulting image differences'))
        start_bc.triggered.connect(self.compute_image_differences)
        start_bc = self.menu_compute.addAction(self.tr('Update Colors'))
        start_bc.triggered.connect(self.update_colors)

        # self.statusBar()
        self.statusBar().setContentsMargins(2,2,2,2)

        self.progressBar = QtWidgets.QProgressBar()
        self.progressBar.setMaximumWidth(210)

        # ImageCache instance shared between MultiView instances
        self.image_cache = ImageCache()

        self.cache_progress_widget = QtWidgets.QWidget()
        self.cache_progress_widget.setMaximumWidth(200)
        self.cache_progress_widget.setMaximumHeight(50)
        self.cache_progress_layout = QtWidgets.QVBoxLayout()
        self.cache_progress_layout.setContentsMargins(2,2,2,2)
        self.cache_progress_widget.setLayout(self.cache_progress_layout)

        self.image_cache_progress = QtWidgets.QProgressBar()
        self.image_cache_progress.setMaximumHeight(25)
        self.image_cache_progress.setMaximumWidth(200)
        self.image_cache_progress.setTextVisible(False)
        self.file_cache_progress = QtWidgets.QProgressBar()
        self.file_cache_progress.setMaximumHeight(25)
        self.file_cache_progress.setMaximumWidth(200)
        self.file_cache_progress.setTextVisible(False)
        self.cache_progress_layout.addWidget(self.file_cache_progress)
        self.cache_progress_layout.addWidget(self.image_cache_progress)

        self.statusBar().addPermanentWidget(self.progressBar)
        self.statusBar().addPermanentWidget(self.cache_progress_widget)
        self.cache_progress_widget.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.cache_progress_widget.customContextMenuRequested.connect(self.show_cache_progress_menu)

        # Create FileCache instance
        self.file_cache = FileCache()
        self.file_cache.set_memory_bar(self.file_cache_progress)
        # gb_image_reader.set_file_cache(self.file_cache)

        # Add popup menu to cache progress bar
        self._cache_progress_menu = QtWidgets.QMenu(self.image_cache_progress)

        self.action_file_cache_enabled = QtGui.QAction("File cache enabled", self._cache_progress_menu, checkable=True)
        self.action_file_cache_enabled.setChecked(True)
        self._cache_progress_menu.addAction(self.action_file_cache_enabled)
        self._cache_progress_menu.triggered.connect(self.toggle_file_cache)

        # set cache in percentage of memory
        cache_unit = 1024*1024 # 1 Mb
        total_memory = psutil.virtual_memory().total / cache_unit
        self._cache_sizes = {
                    f'2%:  {int(0.02*total_memory)} Mb' :int(0.02*total_memory), 
                    f'5%:  {int(0.05*total_memory)} Mb' :int(0.05*total_memory), 
                    f'10%: {int(0.10*total_memory)} Mb' :int(0.10*total_memory), 
                    f'20%: {int(0.20*total_memory)} Mb' :int(0.20*total_memory),
                    f'40%: {int(0.40*total_memory)} Mb' :int(0.40*total_memory)
        }
        if total_memory<16000:
            self._default_file_cache_size = f'10%: {int(0.10*total_memory)} Mb'
        else:
            self._default_file_cache_size = f'5%:  {int(0.05*total_memory)} Mb'
        # self._cache_progress_menu.addSection("File Cache")
        self._file_cache_selection = MenuSelection("File Cache", self._cache_progress_menu,
                                        self._cache_sizes, self._default_file_cache_size,
                                        self.update_file_max_cache_size)
        self._cache_progress_menu.addSeparator()
        self.action_load_files_in_cache = self._cache_progress_menu.addAction('Load files in cache')
        self._cache_progress_menu.addSeparator()
        # self._cache_progress_menu.addSection("Image Cache")
        if total_memory<16000:
            self._default_image_cache_size = f'20%: {int(0.20*total_memory)} Mb'
        else:
            self._default_image_cache_size = f'10%: {int(0.10*total_memory)} Mb'
        self._image_cache_selection = MenuSelection("Image Cache", self._cache_progress_menu,
                                        self._cache_sizes, self._default_image_cache_size,
                                        self.update_image_max_cache_size)
        self.action_load_files_in_cache.triggered.connect(self.load_files_in_cache)

        # Enable or Disable file cache
        self.toggle_file_cache()

        self.params : Optional[Dict[str, Any]] = None
        self.viewer_mode = viewer_mode
        self.table_widget : Optional[ImCompTable] = None
        self.clip = QtWidgets.QApplication.clipboard()

        self.image1 = dict()
        self.image2 = dict()
        self.verbosity = 0
        self.verbosity_LIGHT = 1
        self.verbosity_TIMING = 1 << 2
        self.verbosity_TIMING_DETAILED = 1 << 3
        self.verbosity_TRACE = 1 << 4
        self.verbosity_DEBUG = 1 << 5
        # self.set_verbosity(self.verbosity_TIMING_DETAILED)
        # self.set_verbosity(self.verbosity_TRACE)

        # List of MultiView (multiple image viewers) for different tabs
        self.multiviews : dict[QtWidgets.QWidget, MultiView] = {}
        # Current MultiView
        self.multiview : MultiView | None = None
        self.text_tabs : dict[QtWidgets.QWidget, str] = {}
        self.text_editor_tab: Optional[QtWidgets.QWidget] = None
        self.text_editor_layout: Optional[QtWidgets.QVBoxLayout] = None
        self.text_editor: Optional[TextFileEditor] = None
        self.text_editor_filename: Optional[str] = None

        self._folder_select            : QtWidgets.QComboBox = QtWidgets.QComboBox()

    def create_menu(self):
        self.option_menu = self.menuBar().addMenu(self.tr('File'))
        read_menu = self.option_menu.addAction(self.tr('Read file'))
        read_menu.triggered.connect(self.read_file)
        open_text_menu = self.option_menu.addAction(self.tr('Open text or JSON file'))
        open_text_menu.triggered.connect(self.open_text_file_dialog)
        compare_text_menu = self.option_menu.addAction(self.tr('Compare text files'))
        compare_text_menu.triggered.connect(self.compare_text_files_dialog)
        write_menu = self.option_menu.addAction(self.tr('Write file'))
        write_menu.triggered.connect(self.write_file)
        write_menu = self.option_menu.addAction(self.tr('Reload'))
        write_menu.triggered.connect(self.reload)
        start_sc = self.option_menu.addAction(self.tr('Export current image to clipboad'))
        start_sc.triggered.connect(self.export_to_clipboard)
        start_ex = self.option_menu.addAction(self.tr('Export to excel'))
        start_ex.triggered.connect(self.export_to_excel)

        self.option_menu = self.menuBar().addMenu(self.tr('Options'))
        self.option_readsize = self.option_menu.addMenu(self.tr('Read image size'))
        self.read_sizes = {'full':1, "1/2":2, "1/4":4, "1/8":8}
        self.read_size_selection = MenuSelection("Read size", self.option_readsize, self.read_sizes,
                                            _default='full', _callback=self.set_readsize)

        # self.antialiasing_menu = QtWidgets.QAction('anti-aliasing',  self.option_menu, checkable=True)
        # self.antialiasing_menu.setChecked(True)
        # self.anti_aliasing = True
        # self.option_menu.addAction(self.antialiasing_menu)
        # self.antialiasing_menu.triggered.connect(self.toggle_antialiasing)

        self.raw_bayer = {
            'Read': None,
            'Bayer0': ImageFormat.CH_GBRG,
            'Bayer1': ImageFormat.CH_BGGR,
            'Bayer2': ImageFormat.CH_RGGB,
            'Bayer3': ImageFormat.CH_GRBG
            }
        self.default_raw_bayer = 'Read'
        self.option_raw_bayer = self.option_menu.addMenu('RAW Bayer')
        for l in self.raw_bayer.keys():
            action = QtGui.QAction(l,  self.option_raw_bayer, checkable=True)
            self.option_raw_bayer.addAction(action)
            if l == self.default_raw_bayer:
                action.setChecked(True)
                self.current_raw_bayer = l
        self.option_raw_bayer.triggered.connect(self.update_raw_bayer_callback)

    def show_cache_progress_menu(self, pos):
        self._cache_progress_menu.show()
        self._cache_progress_menu.popup( self.image_cache_progress.mapToGlobal(pos) )

    def toggle_file_cache(self):
        is_enabled = self.action_file_cache_enabled.isChecked()
        self._file_cache_selection.setEnabled(is_enabled)
        self.action_load_files_in_cache.setEnabled(is_enabled)
        if is_enabled:
            gb_image_reader.set_file_cache(self.file_cache)
        else:
            gb_image_reader.set_file_cache(None)
            self.file_cache.reset()
            self.file_cache.check_size_limit()


    def update_file_max_cache_size(self):
        try:
            new_cache_size = self._file_cache_selection.get_selection_value()
            if gb_image_reader.file_cache is not None:
                gb_image_reader.file_cache.set_max_cache_size(new_cache_size)
            self.file_cache_progress.setToolTip(f"{new_cache_size} Mb")
        except Exception as e:
            print(f"Failed to set file cache size with exception {e}")

    def update_image_max_cache_size(self):
        try:
            new_cache_size = self._image_cache_selection.get_selection_value()
            self.multiview.cache.set_max_cache_size(new_cache_size)
            self.image_cache_progress.setToolTip(f"{new_cache_size} Mb")
        except Exception as e:
            print(f"Failed to set image cache size with exception {e}")

    def set_image_list(self, imlist):
        self.image_list = imlist

    def print_log(self, mess):
        if self.verbosity & self.verbosity_LIGHT:
            print(mess)

    def set_verbosity(self, flag, enable=True):
        """
        :param v: verbosity flags
        :param b: boolean to enable or disable flag
        :return:
        """
        if enable:
            self.verbosity = self.verbosity | flag
        else:
            self.verbosity = self.verbosity & ~flag

    def check_verbosity(self, flag):
        return self.verbosity & flag

    def show_timing(self):
        return self.check_verbosity(self.verbosity_TIMING) or self.check_verbosity(self.verbosity_TIMING_DETAILED)

    def show_timing_detailed(self):
        return self.check_verbosity(self.verbosity_TIMING_DETAILED)

    def show_trace(self):
        return self.check_verbosity(self.verbosity_TRACE)

    def set_readsize(self):
        self.multiview.set_read_size(self.read_size_selection.get_selection())

    def update_raw_bayer_callback(self):
        # change bayer phase of current displayed image?
        menu = self.option_raw_bayer
        for action in menu.actions():
            if action.text() == self.current_raw_bayer:
                action.setChecked(False)
        for action in menu.actions():
            if action.isChecked():
                self.current_raw_bayer = self.multiview.current_raw_bayer = action.text()
        self.multiview.update_image()

    def create_table_widget(self, _rows=0, _columns=0):
        self.table_widget = ImCompTable(self, _rows=_rows, _columns=_columns)
        self.table_widget.create()

    def set_table_info(self):
        if self.table_widget:
            self.table_widget.set_info(self.image_list, self.useful_data, self.set_selection)

    def set_params(self, params : Dict[str, Any]) -> None:
        self.params = params

    def get_params(self):
        return self.params

    def fill_data(self, config):
        if self.params:
            jpeg_only = self.params['config'] == 'default'
            list_jpegs = fill_table_data.parse_images(self.params['image_sets'], self.params['filters'],
                                                        self.params['ext'], self.params['recursive'])
            fill_table_data.CreateTableFromImages(self, list_jpegs, config)
            if self.params['report'] and self.table_widget:
                self.table_widget.read_report(self.params['report'], self.statusBar(), self.setProgress)

    def set_default_report_file(self, filename):
        print(" set_default_report_file {0}".format(filename))
        self.table_widget.default_report_file = filename

    def read_file(self):
        fname = QtWidgets.QFileDialog.getOpenFileName(None, 'Read contents from file',
                                                  self.default_report_file, 'Json (*.json)')
        self.read_report(fname[0])

    @staticmethod
    def _is_text_file(filename: str) -> bool:
        return os.path.splitext(filename)[1].lower() in {
            '.txt', '.json', '.cfg', '.ini', '.log', '.md', '.markdown', '.csv',
            '.xml', '.yaml', '.yml', '.py', '.cmake', '.h', '.hpp',
            '.c', '.cpp',
        }

    def open_text_file_dialog(self):
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            self.tr('Open text or JSON file'),
            '',
            self.tr('Text and JSON files (*.txt *.json *.cfg *.ini *.log *.md *.markdown *.csv '
                    '*.xml *.yaml *.yml *.py *.cmake *.h *.hpp *.c *.cpp);;All files (*)'),
        )
        if filename:
            self.open_text_file(filename)

    def open_text_file(self, filename: str):
        filename = os.path.abspath(filename)
        extension = os.path.splitext(filename)[1].lower()
        editor_class = {
            '.json': JsonFileEditor,
            '.md': MarkdownFileEditor,
            '.markdown': MarkdownFileEditor,
        }.get(extension, TextFileEditor)
        if self.text_editor_tab is None or self.right_tabs_widget.indexOf(self.text_editor_tab) < 0:
            self.text_editor_tab = QtWidgets.QWidget()
            self.text_editor_layout = QtWidgets.QVBoxLayout(self.text_editor_tab)
            self.text_editor_layout.setContentsMargins(0, 0, 0, 0)
            tab_index = max(0, self.right_tabs_widget.count() - 1)
            self.right_tabs_widget.insertTab(tab_index, self.text_editor_tab, "Text")
            self.text_editor = None
            self.text_editor_filename = None

        if self.text_editor_filename == filename and self.text_editor is not None:
            self.right_tabs_widget.setCurrentWidget(self.text_editor_tab)
            return self.text_editor

        candidate = editor_class()
        try:
            candidate.load_file(filename)
        except (RuntimeError, ValueError) as error:
            candidate.deleteLater()
            QtWidgets.QMessageBox.critical(self, self.tr('Open text file'), str(error))
            return None

        current_editor = self.text_editor
        if current_editor is not None and current_editor.is_modified:
            current_filename = str(current_editor.path) if current_editor.path else "current file"
            buttons = (
                QtWidgets.QMessageBox.StandardButton.Save
                | QtWidgets.QMessageBox.StandardButton.Discard
                | QtWidgets.QMessageBox.StandardButton.Cancel
            )
            answer = QtWidgets.QMessageBox.question(
                self,
                self.tr("Unsaved text changes"),
                self.tr(f"Save changes to {current_filename} before opening another file?"),
                buttons,
                QtWidgets.QMessageBox.StandardButton.Cancel,
            )
            if answer == QtWidgets.QMessageBox.StandardButton.Save:
                try:
                    current_editor.save_file()
                except (RuntimeError, ValueError) as error:
                    candidate.deleteLater()
                    QtWidgets.QMessageBox.critical(self, self.tr('Save text file'), str(error))
                    return None
            elif answer != QtWidgets.QMessageBox.StandardButton.Discard:
                candidate.deleteLater()
                return None

        same_editor_type = current_editor is not None and type(current_editor) is editor_class
        if same_editor_type:
            current_editor.set_text(candidate.text(), filename)
            candidate.deleteLater()
            editor = current_editor
        else:
            if current_editor is not None:
                self.text_editor_layout.removeWidget(current_editor)
                current_editor.deleteLater()
            self.text_editor_layout.addWidget(candidate)
            editor = candidate

        self.text_editor = editor
        self.text_editor_filename = filename
        self.text_tabs[self.text_editor_tab] = filename
        tab_index = self.right_tabs_widget.indexOf(self.text_editor_tab)
        self.right_tabs_widget.setTabText(tab_index, os.path.basename(filename))
        self.right_tabs_widget.setCurrentIndex(tab_index)
        return editor

    def compare_text_files_dialog(self):
        filenames, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self,
            self.tr('Select two text files to compare'),
            '',
            self.tr('Text and JSON files (*.txt *.json *.cfg *.ini *.log *.md *.markdown *.csv '
                    '*.xml *.yaml *.yml *.py *.cmake *.h *.hpp *.c *.cpp);;All files (*)'),
        )
        if len(filenames) != 2:
            if filenames:
                QtWidgets.QMessageBox.warning(
                    self,
                    self.tr('Compare text files'),
                    self.tr('Select exactly two files.'),
                )
            return
        self.compare_text_files(filenames[0], filenames[1])

    def compare_text_files(self, left_filename: str, right_filename: str):
        comparison = TextFileComparison()
        try:
            comparison.load_files(left_filename, right_filename)
        except RuntimeError as error:
            QtWidgets.QMessageBox.critical(self, self.tr('Compare text files'), str(error))
            return None
        tab_index = self.right_tabs_widget.insertTab(
            self.right_tabs_widget.count() - 1,
            comparison,
            f'{os.path.basename(left_filename)} \u2194 {os.path.basename(right_filename)}',
        )
        self.right_tabs_widget.setCurrentIndex(tab_index)
        self.text_tabs[comparison] = left_filename
        return comparison

    def reload(self):
        self.fill_data()

    def read_report(self, filename):
        import os
        self.statusBar().showMessage(" Reading report {0}".format(os.path.basename(filename)))
        data = fill_table_data.readJson(filename)
        self.table_widget.read_report(data, self.statusBar(), self.setProgress)

    def write_file(self, selected_rows=None, save_folder=None):
        self.table_widget.write_file(self.params, selected_rows, save_folder)

    def export_to_clipboard(self):
        self.multiview.set_clipboard(self.clip, save_image=True)
        self.multiview.update_image()
        self.multiview.set_clipboard(None,      save_image=False)

    def export_to_excel(self):
        self.table_widget.export_to_excel()

    def setUsefulData(self, useful_data):
        self.useful_data = useful_data

    def load_files_in_cache(self):
        # start reading in the cache file ?
        filename_list = []
        for row in self.useful_data:
            for im in self.image_list:
                if im != 'none':
                    filename_list.append(self.useful_data[row][im])
        print(f"ImCompWindow.load_files_in_cache() {len(filename_list)} files")
        self.file_cache.add_files(filename_list)

    def setAllData(self, all_data):
        self.all_data = all_data

    def setImageComparePair(self, diff_name, image1, image2):
        """
        :param diff_name: name that identifies the difference
        :param image1: Name of first image to compare in self.useful_data
        :param image2: Name of second image to compare in self.useful_data
        """
        self.image1[diff_name] = image1
        self.image2[diff_name] = image2

    def folder_select_changed(self, pos):
        current_text = self._folder_select.currentText()
        if current_text.lower() == "root":
            current_index = QtCore.QModelIndex()
        else:
            current_index = self.model.index(self._folder_select.currentText())
        self.filesystem_tree.setRootIndex(self.proxy_model.mapFromSource(current_index))

    def set_next_row(self):
        # selected_ranges = self.table_widget.selectedRanges()
        # new_ranges = []
        # Get selected range and increase positions
        # not working well for the moment
        # if len(selected_ranges) == 1:
        #     _range = selected_ranges[0]
        #     left   = _range.leftColumn()
        #     right  = _range.rightColumn()
        #     top    = _range.topRow()
        #     bottom = _range.bottomRow()
        #     out_range = QtWidgets.QTableWidgetSelectionRange(top, left, top, right)
        #     in_range   = QtWidgets.QTableWidgetSelectionRange(bottom+1, left, bottom+1, right)
        #     # new_ranges.append(new_range)
        #     # self.table_widget.selectRow(self.table_widget.previous_row+1)
        #     self.table_widget.setRangeSelected(out_range, False)
        #     self.table_widget.setRangeSelected(in_range, True)
        # else:
        # Check which tab is active: spreadsheet or filesystem
        if self.left_tabs_widget.currentWidget() == self.table_widget:
            self.table_widget.selectRow(self.table_widget.previous_row+1)
            # Set focus to widget under cursor
            widget = QtWidgets.QApplication.instance().widgetAt(QtGui.QCursor.pos())
            if widget: widget.setFocus()
        if self.left_tabs_widget.currentWidget() == self.folder_tab_widget:
            nextIndex = self.filesystem_tree.indexBelow(self.filesystem_tree.currentIndex())
            while nextIndex.flags() != QtGui.Qt.ItemFlag.NoItemFlags and not nextIndex.flags()&QtGui.Qt.ItemFlag.ItemIsEnabled:
                nextIndex = self.filesystem_tree.indexBelow(nextIndex)
            if nextIndex.flags() != QtGui.Qt.ItemFlag.NoItemFlags:
                self.filesystem_tree.setCurrentIndex(nextIndex)
                widget = QtWidgets.QApplication.instance().widgetAt(QtGui.QCursor.pos())
                if widget: widget.setFocus()

    def set_previous_row(self):
        # Check which tab is active: spreadsheet or filesystem
        if self.left_tabs_widget.currentWidget() == self.table_widget:
            self.table_widget.selectRow(max(0,self.table_widget.previous_row-1))
            # Set focus to widget under cursor
            widget = QtWidgets.QApplication.instance().widgetAt(QtGui.QCursor.pos())
            if widget: widget.setFocus()
        if self.left_tabs_widget.currentWidget() == self.folder_tab_widget:
            nextIndex = self.filesystem_tree.indexAbove(self.filesystem_tree.currentIndex())
            while nextIndex.flags() != QtGui.Qt.ItemFlag.NoItemFlags and not nextIndex.flags()&QtGui.Qt.ItemFlag.ItemIsEnabled:
                nextIndex = self.filesystem_tree.indexAbove(nextIndex)
            if nextIndex.flags() != QtGui.Qt.ItemFlag.NoItemFlags:
                self.filesystem_tree.setCurrentIndex(nextIndex)
                widget = QtWidgets.QApplication.instance().widgetAt(QtGui.QCursor.pos())
                if widget: widget.setFocus()

    def new_multiview_widget(self):
        # --- create multiview tab
        multiview_widget = QtWidgets.QWidget()
        multiview_layout = QtWidgets.QVBoxLayout()
        multiview_widget.setLayout(multiview_layout)

        # within parent widget and layout
        self.multiview = MultiView(parent=multiview_widget, viewer_mode=self.viewer_mode, 
                                   image_cache = self.image_cache)
        self.multiviews[multiview_widget] = self.multiview
        self.multiview.set_key_down_callback(self.set_next_row)
        self.multiview.set_key_up_callback  (self.set_previous_row)
        self.multiview.set_cache_memory_bar(self.image_cache_progress)
        self.multiview.set_verbosity(self.verbosity)
        multiview_layout.addWidget(self.multiview, 1)

        self.multiview.set_message_callback( lambda m : self.statusBar().showMessage(m))

        images_dict = {}
        for im in self.image_list:
            images_dict[im] = None
        self.multiview.set_images(images_dict)
        self.multiview.update_layout()
        return multiview_widget

    def add_multiview_tab(self, tab_name):
        self.multiview_widget = self.new_multiview_widget()
        index = self.right_tabs_widget.addTab(self.multiview_widget, tab_name)
        self.right_tabs_widget.tabBar().setTabButton(index, QtWidgets.QTabBar.RightSide, None)

    def add_plus_tab(self):
        self.plus_tab_widget = QtWidgets.QWidget()
        index = self.right_tabs_widget.addTab(self.plus_tab_widget, "+")
        self.right_tabs_widget.tabBar().setTabButton(index, QtWidgets.QTabBar.RightSide, None)

    def righttabs_clicked(self, index:int):
        print(f"righttab_clicked {index=}")
        tab = self.right_tabs_widget.widget(index)
        if tab==self.plus_tab_widget:
            multiview_widget = self.new_multiview_widget()
            self.right_tabs_widget.insertTab(index, multiview_widget, "Images")
        else:
            if tab in self.multiviews:
                # select the multiview of the clicked tab
                self.multiview = self.multiviews[tab]

    def close_tab(self, index:int):
        tab = self.right_tabs_widget.widget(index)
        self.right_tabs_widget.removeTab(index)
        self.text_tabs.pop(tab, None)
        if tab is self.text_editor_tab:
            self.text_editor_tab = None
            self.text_editor_layout = None
            self.text_editor = None
            self.text_editor_filename = None
        if tab not in self.multiviews:
            tab.deleteLater()
            return
        self.multiviews.pop(tab)
        current_widget = self.right_tabs_widget.currentWidget()
        if current_widget in self.multiviews:
            self.multiview = self.multiviews[current_widget]

    def update_layout(self):
        print("update_layout")

        # ----- Left widget -----
        self.left_tabs_widget = QtWidgets.QTabWidget()
        # --- Table tab
        self.left_tabs_widget.addTab(self.table_widget, 'table')

        # --- folder tab
        folder_tab_widget = QtWidgets.QWidget()
        self._vertical_layout = QtWidgets.QVBoxLayout()
        folder_tab_widget.setLayout(self._vertical_layout)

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
        self._folder_select.setMaximumWidth(int(self.width()/3))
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
        self.proxy_model =  FileSystemSortProxyModel(self)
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

        self.left_tabs_widget.addTab(folder_tab_widget, 'File System')
        self.folder_tab_widget = folder_tab_widget

        # ----- Right widget -----
        self.right_tabs_widget = QtWidgets.QTabWidget()
        self.right_tabs_widget.setTabsClosable(True)

        # --- create multiview tab
        self.add_multiview_tab(self.params['config_name'])

        # --- create '+' tab
        self.add_plus_tab()

        # --- create help tab
        help_tab = QtWidgets.QWidget()
        self.right_tabs_widget.setMovable(True)
        index = self.right_tabs_widget.addTab(help_tab, "Help")
        self.right_tabs_widget.tabBar().setTabButton(index, QtWidgets.QTabBar.RightSide, None)
        doc_layout = QtWidgets.QVBoxLayout()
        view = QtWidgets.QTextBrowser()
        # html has been generated from the webpage https://html-online.com/editor/
        file_dir = os.path.abspath(os.path.dirname(__file__))
        with open(os.path.join(file_dir,"help/imcomp_help.html")) as imcomp_help:
            view.setText(imcomp_help.read())
        view.show()
        view.raise_()
        doc_layout.addWidget(view)
        help_tab.setLayout(doc_layout)

        # --- create video tab
        if has_video_player:
            self.video_tab = QtWidgets.QWidget()
            self.right_tabs_widget.setMovable(True)
            index = self.right_tabs_widget.addTab(self.video_tab, "Video")
            self.right_tabs_widget.tabBar().setTabButton(index, QtWidgets.QTabBar.RightSide, None)
            self._video_layout = QtWidgets.QHBoxLayout()
            self.nb_video_players = 4
            self.video_player : list[VideoPlayer]= []
            for n in range(self.nb_video_players):
                self.video_player.append(VideoPlayer(self))
                self._video_layout.addWidget(self.video_player[n], 1)
                self.video_player[n].hide()
            self.video_tab.setLayout(self._video_layout)

        # --- main layout
        main_layout = QtWidgets.QHBoxLayout()
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        splitter.addWidget(self.left_tabs_widget)
        splitter.addWidget(self.right_tabs_widget)
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)

        # event
        self.right_tabs_widget.tabBarClicked.connect(self.righttabs_clicked)
        self.right_tabs_widget.tabCloseRequested.connect(self.close_tab)

        main_layout.addWidget(splitter)
        self.main_widget.setLayout(main_layout)
        self.setCentralWidget(self.main_widget)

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
        self.on_selection(file_list)

    def on_selection(self, file_list):
        self.set_selection(file_list)

    def set_video_selection(self, files: list | dict):
        self.right_tabs_widget.setCurrentWidget(self.video_tab)
        # Limit number of selections to max number of video players
        nb_selections = min(self.nb_video_players, len(files))
        self.video_player[0].hide()
        for n in range(nb_selections):
            self.video_player[n].set_video(files[n])
            self.video_player[n].set_name(f'player{n}')
            if n!=0:
                self.video_player[n].init_and_display()
                self.video_player[n].show()
        self.video_player[0].empty_compare()
        for n in range(1,nb_selections):
            self.video_player[0].compare(self.video_player[n])
        self.video_player[0].init_and_display()
        self.video_player[0].show()
        for n in range(nb_selections,self.nb_video_players):
            self.video_player[n].hide()
        # TODO: deal with multiple video streams
        if nb_selections == 1:
            nb_video_streams = len(self.video_player[0]._frame_provider.get_video_streams())
            if nb_video_streams > 1:
                for n in range(1,min(nb_video_streams,self.nb_video_players)):
                    self.video_player[n].set_video(files[0]+f':{n}')
                    self.video_player[n].set_name(f'player{n}')
                    self.video_player[n].init_and_display()
                    self.video_player[n].show()
                self.video_player[0].compare(self.video_player[n])

    def set_image_selection(self, files: list | dict ):
        nb_selections = len(files)
        for tab, multiview in self.multiviews.items():
            if multiview is self.multiview:
                self.right_tabs_widget.setCurrentWidget(tab)
                break
        def get_name(path, maxlength=15):
            return os.path.splitext(os.path.basename(path))[0][-maxlength:]

        if type(files) == list:
            images_dict = {}
            for idx, im in enumerate(files):
                image_key = f'{idx}...{get_name(im)}'
                images_dict[image_key] = im
        else:
            images_dict = files
        print(f" images_dict {images_dict}")
        nb_inputs = len(images_dict)
        max_viewers = 100
        self.multiview.set_images(images_dict)
        self.multiview.set_number_of_viewers(len(images_dict))
        row_size = len([ l for l in self.image_list if l != 'none'])
        if nb_inputs>=1 and nb_inputs<=max_viewers:
            if self.multiview.nb_viewers_used > nb_inputs:
                self.multiview.set_number_of_viewers(nb_inputs, max_columns=row_size)            
            self.multiview.set_viewer_images()
            # self.multiview.viewer_grid_layout.update()
        self.multiview.update_image()

    def set_selection(self, files: list | dict):
        import gc
        gc.collect()
        flist = files if type(files)==list else list(files.values())
        nb_selections = len(flist)
        text_files = [filename for filename in flist if self._is_text_file(filename)]
        if len(text_files) == nb_selections and nb_selections in (1, 2):
            if nb_selections == 1:
                self.open_text_file(text_files[0])
            else:
                self.compare_text_files(text_files[0], text_files[1])
            return

        # TODO: improve this part
        def is_video(f):
            return f.lower().endswith("mp4") or f.lower().endswith(".360")
        all_videos = all([ is_video(f) for f in flist ])

        if has_video_player and nb_selections>0 and all_videos:
            self.set_video_selection(flist)
        else:
            self.set_image_selection(files)

    def handleNewWindow(self):
        window = QtWidgets.QMainWindow(self)
        window.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        window.setWindowTitle(self.tr('New Window'))
        return window

    def get_array(self, data, key):
        if key in list(data.keys()):
            return np.array(data[key]['values'])
        else:
            print(" dictionary key {0} not found (keys are {1})".format(key, list(data.keys())))
            return None


    def keyPressEvent(self, event):
        if type(event) == QtGui.QKeyEvent:
            if self.show_trace():
                print("key is ", event.key())
                print("key down int is ", int(QtCore.Qt.Key_Down))
            modifiers = QtWidgets.QApplication.keyboardModifiers()
            if event.key() == QtCore.Qt.Key_F11:
                print("key F11 pressed")
                # self.main_tab_widget.setWindowState(
                #     #self.main_tab_widget.windowState() ^
                #                                     QtCore.Qt.WindowFullScreen)
                self.setWindowState(self.windowState() ^ QtCore.Qt.WindowFullScreen)
                self.table_widget .setVisible(not self.table_widget .isVisible())
            # allow to switch between images by pressing Alt+'image position' (Alt+0, Alt+1, etc)
            if modifiers & QtCore.Qt.AltModifier:
                # select row down
                if event.key() == QtCore.Qt.Key_Plus:
                    print("event + {}".format(self.table_widget.previous_row))
                    # items = self.table_widget.selectedItems()
                    # _col = items[0].column()
                    self.table_widget.cellClicked.emit(self.table_widget.previous_row+2, 1)

                # select row up
                if event.key() == QtCore.Qt.Key_Minus:
                    print("event - {}".format(self.table_widget.previous_row))
                    # items = self.table_widget.selectedItems()
                    # _col = items[0].column()
                    self.table_widget.cellClicked.emit(max(0, self.table_widget.previous_row-1), 0)
                event.accept()
                return

            selected = self.table_widget.selectedRanges()
            if event.modifiers() & QtCore.Qt.ControlModifier:
                if event.key() == QtCore.Qt.Key_C:  # copy
                    s = '\t' + "\t".join([str(self.table_widget.horizontalHeaderItem(i).text()) for i in
                                          range(selected[0].leftColumn(), selected[0].rightColumn() + 1)])
                    s = s + '\n'

                    for r in range(selected[0].topRow(), selected[0].bottomRow() + 1):
                        # s += self.table_widget.verticalHeaderItem(r).text() + '\t'
                        for c in range(selected[0].leftColumn(), selected[0].rightColumn() + 1):
                            try:
                                s += str(self.table_widget.item(r, c).text()) + "\t"
                            except AttributeError:
                                s += "\t"
                        s = s[:-1] + "\n"  # eliminate last '\t'
                    self.clip.setText(s)

            # here accept the event and do something
            # deal with F1 key
            event.accept()
        else:
            event.ignore()

    def setProgress(self, progress):
        self.progressBar.setValue(progress)

    def compute_image_differences(self):
        self.table_widget.compute_image_differences_thread(self.setProgress, self.statusBar())

    def update_colors(self):
        """
        set column color for QTable
        """
        self.table_widget.update_colors(self.statusBar(), self.setProgress)
