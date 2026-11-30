from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# `streamlit run dashboard/app.py`는 sys.path에 스크립트 폴더(dashboard/)만 넣고
# 저장소 루트는 넣지 않는다. 배포 환경(Streamlit Cloud)에서도 `dashboard.*` 패키지를
# import할 수 있도록 저장소 루트를 직접 추가한다.
_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import pandas as pd

from dashboard.config.settings import AppConfig
from dashboard.config.theme import ThemeConfig
from dashboard.data.cleaner import DataCleaner
from dashboard.data.loader import ExcelLoader
from dashboard.data.parser import SheetParser
from dashboard.data.validator import DataValidator
from dashboard.models.dataset import Dataset
from dashboard.services.filter import DataFilter
from dashboard.ui.filter_bar import FilterBar
from dashboard.ui.layout import PageLayout
from dashboard.ui.metrics import ColumnMap, MetricsCalculator
from dashboard.ui.sidebar import SidebarComponent
from dashboard.ui.style import PageStyle
from dashboard.utils.exceptions import DashboardError
from dashboard.visualization.factory import ChartFactory

SHEETS_FILE_KEY = "sheets_file_key"
SHEET_NAMES_KEY = "sheet_names"
DATASET_KEY = "dataset_key"
DATASET_VALUE = "dataset_value"


class DashboardApp:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.theme = ThemeConfig()
        self.columns = ColumnMap()

        self.loader = ExcelLoader(config)
        self.parser = SheetParser()
        self.validator = DataValidator()
        self.cleaner = DataCleaner()

        self.data_filter = DataFilter()

        self.chart_factory = ChartFactory(self.theme)

        self.metrics = MetricsCalculator(self.columns)
        self.sidebar = SidebarComponent()
        self.layout = PageLayout(
            data_filter=self.data_filter,
            chart_factory=self.chart_factory,
            metrics=self.metrics,
            filter_bar=FilterBar(self.columns),
            style=PageStyle(),
        )

    def run(self) -> None:
        import streamlit as st

        st.set_page_config(page_title="서울사랑상품권 가맹점 현황 대시보드", page_icon="📊", layout="wide")

        sidebar_state = self.sidebar.render(None, st.session_state.get(SHEET_NAMES_KEY))
        self._apply_theme(sidebar_state.theme_mode)

        dataset = None
        if sidebar_state.uploaded_file is not None:
            self._remember_sheets(sidebar_state.uploaded_file)
            dataset = self._handle_file_upload(sidebar_state.uploaded_file, sidebar_state.selected_sheet)
        else:
            self._forget_file()

        self.layout.render(dataset, sidebar_state)

    def _handle_file_upload(self, file: Any, sheet: Optional[str] = None) -> Dataset:
        import streamlit as st

        file_name = getattr(file, "name", "")
        cache_key = (self._file_key(file), sheet)
        if st.session_state.get(DATASET_KEY) == cache_key:
            return st.session_state[DATASET_VALUE]

        try:
            self._rewind(file)
            tables = self.loader.load(file)
            if not tables:
                st.warning("파일에서 읽을 수 있는 시트가 없어요.")
                return self._empty_dataset(file_name)

            sheet_names = list(tables)
            if sheet in tables:
                chosen = sheet
            else:
                chosen = sheet_names[min(self.config.default_sheet_index, len(sheet_names) - 1)]

            parsed = self.parser.parse(tables[chosen])

            result = self.validator.validate(parsed)
            for message in result.warnings:
                st.warning(message)
            if not result.is_valid:
                for message in result.errors:
                    st.error(message)
                return self._empty_dataset(file_name)

            cleaned = self.cleaner.clean(parsed)
        except DashboardError as error:
            st.error(str(error))
            return self._empty_dataset(file_name)

        dataset = Dataset(df=cleaned, source_file=file_name, loaded_at=datetime.now())
        st.session_state[DATASET_KEY] = cache_key
        st.session_state[DATASET_VALUE] = dataset
        return dataset

    def _apply_theme(self, mode: str) -> None:
        self.theme = ThemeConfig.for_mode(mode)
        self.chart_factory.theme = self.theme

    def _remember_sheets(self, file: Any) -> None:
        import streamlit as st

        file_key = self._file_key(file)
        if st.session_state.get(SHEETS_FILE_KEY) == file_key:
            return

        self._rewind(file)
        try:
            names = self.loader.list_sheets(file)
        except DashboardError:
            names = []
        self._rewind(file)

        st.session_state[SHEETS_FILE_KEY] = file_key
        st.session_state[SHEET_NAMES_KEY] = names
        if len(names) > 1:
            st.rerun()

    def _forget_file(self) -> None:
        import streamlit as st

        for key in (SHEETS_FILE_KEY, SHEET_NAMES_KEY, DATASET_KEY, DATASET_VALUE):
            st.session_state.pop(key, None)

    def _file_key(self, file: Any) -> tuple:
        return (getattr(file, "name", ""), getattr(file, "size", None))

    def _rewind(self, file: Any) -> None:
        seek = getattr(file, "seek", None)
        if callable(seek):
            seek(0)

    def _empty_dataset(self, file_name: str) -> Dataset:
        return Dataset(df=pd.DataFrame(), source_file=file_name, loaded_at=datetime.now())


def main() -> None:
    DashboardApp(AppConfig()).run()


if __name__ == "__main__":
    main()
