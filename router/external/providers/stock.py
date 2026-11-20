"""주가 제공자 — 종목 하나의 현재가·전일 대비 등락률을 받는다 (Yahoo Finance chart API, 키 불필요).

상태: 검증됨 — tests/test_p5_external.py (가짜 응답), 실제 응답 확인 (2026-11-10, 005930.KS)
주의: 공식 공개 API 가 아니다(비공식 엔드포인트). 형식이 바뀌면 받기에 실패하고 '정보 없음'으로 처리된다.
     공식 키(공공데이터포털 금융위원회 주식시세, 증권사 Open API)를 받으면 같은 InfoProvider 로 바꿔 끼운다.
웹 검색을 뺀 대신(2026-11-10 면담) 주가처럼 자주 묻는 정보만 API 로 받는다. 종목 목록은 config/external.yaml stocks.
유효 기한은 10분 — 장중에는 값이 계속 바뀌므로 날씨(1시간)보다 짧게 둔다. 장 마감 뒤에는 마지막 거래가가 나온다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from router.core.clock import ko_time
from router.external.providers.base import GetJson
from router.external.schemas import ExternalFact, Source

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
TTL_MINUTES = 10


class StockProvider:
    def __init__(self, name: str, symbol: str, get: GetJson):
        self.topic = f"stock:{symbol}"
        self._name, self._symbol, self._get = name, symbol, get

    def fetch(self, now: datetime) -> ExternalFact:
        url = CHART_URL.format(symbol=self._symbol)
        meta = self._get(url, {"range": "1d", "interval": "1d"})["chart"]["result"][0]["meta"]
        price, prev = float(meta["regularMarketPrice"]), meta.get("chartPreviousClose") or meta.get("previousClose")
        change = meta.get("regularMarketChangePercent")
        if change is None and prev:
            change = (price - float(prev)) / float(prev) * 100
        at = datetime.fromtimestamp(int(meta["regularMarketTime"]), tz=now.tzinfo)
        money = f"{price:,.0f}원" if meta.get("currency") == "KRW" else f"{price:,.2f} {meta.get('currency', '')}".strip()
        diff = f", 전일 대비 {change:+.2f}%" if change is not None else ""
        summary = f"{self._name} 주가 {money}{diff} ({ko_time(at)} 거래 기준)."
        return ExternalFact(topic=self.topic, summary=summary,
                            values={"price": price, "change_pct": None if change is None else round(change, 2),
                                    "currency": meta.get("currency")},
                            source=Source(title="Yahoo Finance (비공식 API)", url=url), observed_at=at, fetched_at=now,
                            valid_until=now + timedelta(minutes=TTL_MINUTES))
