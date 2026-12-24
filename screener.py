# -*- coding: utf-8 -*-
"""
특징주 자동 추출: 코스피·코스닥 시가총액 상위에서 당일 거래대금이 큰 보통주를 고르고 정량 지표를 붙인다.
(KRX 정보데이터시스템이 로그인제로 바뀌어 pykrx 대신 네이버 증권 목록을 쓴다.)
"""
import market_data as md

SKIP = ("스팩", "리츠")


def _is_common(name):
    return not (any(s in name for s in SKIP) or name.endswith(("우", "우B", "우C")) or "우(전환)" in name)


def featured_stocks(top=8, pages=2):
    rows = []
    for market, suffix in (("KOSPI", ".KS"), ("KOSDAQ", ".KQ")):
        for page in range(1, pages + 1):
            d = md._get(f"https://m.stock.naver.com/api/stocks/marketValue/{market}", page=page, pageSize=100)
            for s in d.get("stocks", []):
                if s.get("stockEndType") != "stock" or not _is_common(s["stockName"]):
                    continue
                try:
                    rows.append((md._num(s["accumulatedTradingValue"]) / 100, s["stockName"],
                                 s["itemCode"] + suffix, md._num(s["fluctuationsRatio"]), s["localTradedAt"][:10]))
                except (KeyError, ValueError):
                    continue
    rows.sort(reverse=True)
    items = []
    for eok, name, sym, chg, _ in rows[:top]:
        d = md.analyze(name, sym, "특징주")
        if d.get("error"):
            continue
        vol = md.history(sym)["Volume"]
        avg = float(vol.iloc[-21:-1].mean()) if len(vol) > 21 else 0
        d.update({"chg_pct": chg, "value_eok": round(eok),
                  "volume_ratio": round(float(vol.iloc[-1]) / avg, 2) if avg else None,
                  "flow": md.flow(sym)})
        items.append(d)
    return {"date": max((r[4] for r in rows), default=None), "items": items}


if __name__ == "__main__":
    import json
    print(json.dumps(featured_stocks(5), ensure_ascii=False, indent=2))
