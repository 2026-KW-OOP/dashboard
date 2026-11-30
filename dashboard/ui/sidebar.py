from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from dashboard.models.dataset import Dataset
from dashboard.services.filter import FilterCondition


@dataclass
class SidebarState:
    uploaded_file: Optional[Any] = None
    selected_sheet: Optional[str] = None
    filters: list[FilterCondition] = field(default_factory=list)
    theme_mode: str = "light"


class SidebarComponent:
    def render(self, dataset: Optional[Dataset], sheets: Optional[List[str]] = None) -> SidebarState:
 
        import streamlit as st

        st.sidebar.title("⚙️ 설정")
        uploaded_file = self._render_file_uploader()
        selected_sheet = self._render_sheet_selector(sheets) if sheets and len(sheets) > 1 else None
        theme_mode = self._render_theme_toggle()

        return SidebarState(
            uploaded_file=uploaded_file,
            selected_sheet=selected_sheet,
            filters=[],
            theme_mode=theme_mode,
        )

    def _render_file_uploader(self) -> Optional[Any]:
        import streamlit as st

        return st.sidebar.file_uploader("엑셀/CSV 파일 업로드", type=["xlsx", "xls", "csv"])

    def _render_sheet_selector(self, sheets: list[str]) -> Optional[str]:
        import streamlit as st

        return st.sidebar.selectbox("시트 선택", sheets)

    def _render_theme_toggle(self) -> str:
        import streamlit as st

        return st.sidebar.radio("테마", ["light", "dark"], horizontal=True)
