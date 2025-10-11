from __future__ import annotations

from io import BytesIO
from typing import Dict, List

import pandas as pd

from w_scraper.config import ExcelExtractionSettings


class ExcelExtractor:
    def __init__(self, settings: ExcelExtractionSettings) -> None:
        self.settings = settings

    def extract(self, data: bytes) -> Dict[str, List[dict]]:
        workbook = pd.ExcelFile(BytesIO(data))
        records: Dict[str, List[dict]] = {}
        for sheet in workbook.sheet_names:
            df = workbook.parse(sheet)
            if self.settings.normalize_dates:
                df = df.apply(_normalize_series)
            records[sheet] = df.to_dict(orient="records")
        return records


def _normalize_series(series):
    if pd.api.types.is_datetime64_any_dtype(series):
        return series.dt.strftime("%Y-%m-%d")
    return series
