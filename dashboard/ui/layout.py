from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Optional, Protocol

import pandas as pd
from plotly.graph_objects import Figure

from dashboard.models.dataset import Dataset
from dashboard.services.filter import FilterCondition
from dashboard.ui.metrics import ColumnMap, SummaryMetrics, TopItem
from dashboard.ui.sidebar import SidebarState
from dashboard.utils.exceptions import ChartRenderError, EmptyDatasetError
from dashboard.visualization.builders import ChartBuilder, ChartSpec


class RowFilter(Protocol):
    def apply(self, df: pd.DataFrame, filters: list[FilterCondition]) -> pd.DataFrame: ...


class ChartProvider(Protocol):
    def create(self, spec: ChartSpec) -> ChartBuilder: ...


class MetricsProvider(Protocol):
    COUNT_COLUMN: str
    columns: ColumnMap

    def summarize(self, df: pd.DataFrame) -> SummaryMetrics: ...

    def count_by(
        self,
        df: pd.DataFrame,
        column: str,
        top_n: Optional[int] = None,
        merge_rest: bool = False,
    ) -> pd.DataFrame: ...


class FilterControl(Protocol):
    def render(self, dataset: Dataset) -> list[FilterCondition]: ...


class PageStyler(Protocol):
    def inject(self, mode: str) -> None: ...

    def kpi_card(self, label: str, value: str, sub: str, primary: bool = False) -> str: ...

    def style_figure(self, figure: Figure, mode: str) -> Figure: ...


@dataclass(frozen=True)
class ChartSlot:
    column_key: str
    chart_type: str
    title: str
    top_n: Optional[int] = None
    merge_rest: bool = False
    orientation: str = "v"
    width: int = 1


@dataclass(frozen=True)
class KpiSlot:
    label: str
    value: str
    sub: str
    source: Optional[str] = None
    column_key: Optional[str] = None
    primary: bool = False


class PageLayout:
    BAR_TOP_N = 10
    PIE_TOP_N = 6
    KPI_SLOTS = (
        KpiSlot("전체 가맹점 수", "{total:,}개", "필터에 해당하는 가맹점", primary=True),
        KpiSlot("가맹점이 가장 많은 {district}", "{name}", "{count:,}개 (선택 범위의 {ratio:.1%})",
                source="top_district", column_key="district"),
        KpiSlot("가장 큰 비율의 업종", "{name}", "선택 범위의 {ratio:.1%}", source="top_category", column_key="category"),
    )
    CHART_SLOTS = (
        ChartSlot("district", "bar", "{column}별 가맹점 현황", top_n=BAR_TOP_N, orientation="h", width=3),
        ChartSlot("category", "pie", "{column}별 가맹점 비율", top_n=PIE_TOP_N, merge_rest=True, width=2),
    )

    def __init__(
        self,
        data_filter: RowFilter,
        chart_factory: ChartProvider,
        metrics: MetricsProvider,
        filter_bar: FilterControl,
        style: PageStyler,
    ) -> None:
        self.data_filter = data_filter
        self.chart_factory = chart_factory
        self.metrics = metrics
        self.filter_bar = filter_bar
        self.style = style
        self.mode = "light"

    def render(self, dataset: Optional[Dataset], sidebar_state: SidebarState) -> None:
        import streamlit as st

        self.mode = sidebar_state.theme_mode
        self.style.inject(self.mode)

        has_data = dataset is not None and not dataset.df.empty
        title_slot, filter_slot = st.columns([5, 4], vertical_alignment="bottom")
        with title_slot:
            self._render_header(dataset)

        filters: list[FilterCondition] = []
        if dataset is not None and has_data:
            with filter_slot:
                filters = self.filter_bar.render(dataset)

        if dataset is None:
            self._render_empty_state()
            return
        if not has_data:
            st.warning("표시할 데이터가 없어요. 파일 내용이나 시트를 확인해 주세요.")
            return

        filtered = self._apply_filters(dataset.df, filters)
        if filtered.empty:
            st.warning("선택한 조건에 해당하는 가맹점이 없어요. 필터를 바꿔 보세요.")
            return

        self._render_kpi_cards(filtered)
        self._render_charts(filtered)

    def _render_header(self, dataset: Optional[Dataset]) -> None:
        import streamlit as st

        st.title("📊 서울사랑상품권 가맹점 현황 시각화 대시보드")
        if dataset is not None:
            st.caption(f"파일: {dataset.source_file} · 로드 시각: {dataset.loaded_at:%Y-%m-%d %H:%M:%S}")

    def _render_empty_state(self) -> None:
        import streamlit as st

        st.info("왼쪽 사이드바에서 엑셀 파일을 업로드하면 대시보드가 표시됩니다.")
        st.caption("아래는 실제 데이터 대신 보여주는 예시 차트입니다 (샘플 데이터).")

        sample = pd.DataFrame({"월": ["1월", "2월", "3월", "4월"], "매출": [120, 150, 90, 200]})
        self._render_chart(sample, ChartSpec(chart_type="bar", x="월", y="매출", title="예시 매출 차트"))

    def _apply_filters(self, df: pd.DataFrame, filters: list[FilterCondition]) -> pd.DataFrame:
        try:
            return self.data_filter.apply(df, filters)
        except EmptyDatasetError:
            return df.iloc[0:0]

    def _render_kpi_cards(self, df: pd.DataFrame) -> None:
        import streamlit as st

        summary = self.metrics.summarize(df)
        names = asdict(self.metrics.columns)
        cards = [self._kpi_card(slot, summary, names) for slot in self.KPI_SLOTS]

        for area, card in zip(st.columns(len(cards)), cards):
            area.markdown(card, unsafe_allow_html=True)

    def _kpi_card(self, slot: KpiSlot, summary: SummaryMetrics, names: dict[str, str]) -> str:
        label = slot.label.format(**names)
        if slot.source is None:
            values: dict[str, object] = {"total": summary.total}
        else:
            item: Optional[TopItem] = getattr(summary, slot.source)
            if item is None:
                missing = names.get(slot.column_key or "", "")
                return self.style.kpi_card(label, "-", f"'{missing}' 컬럼 없음", primary=slot.primary)
            values = {"name": item.name, "count": item.count, "ratio": item.ratio}
        return self.style.kpi_card(label, slot.value.format(**values), slot.sub.format(**values), primary=slot.primary)

    def _render_charts(self, df: pd.DataFrame) -> None:
        import streamlit as st

        areas = st.columns([slot.width for slot in self.CHART_SLOTS])
        for area, slot in zip(areas, self.CHART_SLOTS):
            column = asdict(self.metrics.columns)[slot.column_key]
            table = self.metrics.count_by(df, column, top_n=slot.top_n, merge_rest=slot.merge_rest)
            spec = ChartSpec(
                chart_type=slot.chart_type,
                x=column,
                y=self.metrics.COUNT_COLUMN,
                title=slot.title.format(column=column),
                orientation=slot.orientation,
            )
            with area:
                with st.container(border=True):
                    self._render_chart(table, spec)

    def _render_chart(self, table: pd.DataFrame, spec: ChartSpec) -> None:
        import streamlit as st

        if table.empty:
            st.info(f"'{spec.x}' 컬럼이 없거나 그릴 데이터가 없어요.")
            return

        try:
            figure = self.chart_factory.create(spec).build(table, spec)
        except (KeyError, ChartRenderError) as error:
            st.error(f"차트를 만들지 못했어요: {error}")
            return

        if len(figure.data) == 0:
            st.info(f"'{spec.title}' 차트 빌더가 아직 그림을 그리지 않았어요. (시각화 담당 구현 필요)")
            return

        self.style.style_figure(figure, self.mode)
        st.plotly_chart(figure, width="stretch", theme=None)
