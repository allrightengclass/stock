#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
공개용 앱 「주식 점검노트」의 데이터 → docs/app/data.json
금융위원회 공공데이터(공공누리 제1유형: 출처표시)만 쓴다. 야후·네이버·뉴스는 쓰지 않는다.
환경변수 DATA_GO_KR_KEY (공공데이터포털 일반 인증키, Decoding)
"""
import datetime
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

import market_data as md

BASE = "https://apis.data.go.kr/1160100/"
STOCK = "GetStockSecuritiesInfoService_V3/getStockPriceInfo_V3"
ETF = "GetSecuritiesProductInfoService_V3/getETFPriceInfo_V3"
INDEX = "GetMarketIndexInfoService_V3/getStockMarketIndex_V3"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "app", "data.json")


def call(path, key, **params):
    """한 번 호출해 항목 목록을 돌려준다. 인증 오류는 바로 멈추고, 접속 오류는 다시 시도한다."""
    p = {"serviceKey": key, "resultType": "json", "numOfRows": 5000, "pageNo": 1, **params}
    err = ""
    for wait in (0, 3, 8, 20):
        time.sleep(wait)
        try:
            r = requests.get(BASE + path, params=p, timeout=40)
            j = r.json()
        except (requests.RequestException, ValueError) as e:
            err = type(e).__name__                           # 주소에 인증키가 들어 있으므로 오류 내용은 출력하지 않는다
            continue
        if "OpenAPI_ServiceResponse" in j:
            msg = j["OpenAPI_ServiceResponse"]["cmmMsgHeader"].get("errMsg", "")
            if "KEY" in msg or "DENIED" in msg:
                raise SystemExit(f"인증키 문제: {msg} ({path})")
            err = msg
            continue
        body = j.get("response", j).get("body") or {}
        items = body.get("items") or {}
        items = items.get("item", []) if isinstance(items, dict) else items
        items = [items] if isinstance(items, dict) else items
        total = int(body.get("totalCount") or len(items))
        if p["pageNo"] == 1 and total > len(items) > 0:      # 한 쪽에 다 못 담긴 경우 이어서 받는다
            for page in range(2, -(-total // len(items)) + 1):
                items = items + call(path, key, **{**params, "pageNo": page, "numOfRows": len(items)})
        return items
    raise RuntimeError(f"{path} 호출 실패: {err}")


def num(v):
    return float(str(v or 0).replace(",", ""))


def adjusted(rows):
    """실제 거래가격 → 분할·권리락을 반영한 종가. rows는 날짜순 (날짜, 종가, 전일대비, 거래량).
    거래소의 '대비'는 조정된 전일가를 쓰므로, 종가-대비가 직전 종가와 다르면 그 비율만큼 과거를 조정한다."""
    out, factor = [], 1.0
    for i in range(len(rows) - 1, -1, -1):
        d, close, vs, vol = rows[i]
        out.append((d, close * factor, vol / factor if factor else vol))
        if i and rows[i - 1][1] > 0 and close - vs > 0:
            f = (close - vs) / rows[i - 1][1]
            if abs(f - 1) > 0.005:
                factor *= f
    out.reverse()
    return pd.DataFrame({"Close": [x[1] for x in out], "Volume": [x[2] for x in out]},
                        index=pd.to_datetime([x[0] for x in out]))


def item_row(code, name, kind, market, rows, amount):
    df = adjusted(rows)
    if len(df) < 21 or df["Close"].iloc[-1] <= 0:
        return None
    d = md.indicators(df["Close"])
    f = md.flow_from_volume(df)
    above = 1 if d["last"] > d["ma20"] else 0
    up = 1 if d["trend"] == "상승" else 0
    return [code, name, kind, market, d["last"], d["chg_pct"], d["from_high_pct"], d["pos52"], d["rsi"],
            d["exp_pct"], above, up, f["ratio"] if f else None, round(amount / 1e8)]


def build(key):
    today = md.now_kst().date()
    days = [d for d in (today - datetime.timedelta(days=i) for i in range(1, 380)) if d.weekday() < 5]
    days = [d.strftime("%Y%m%d") for d in days]
    latest = next((d for d in days[:12] if call(STOCK, key, basDt=d, numOfRows=1)), None)
    if not latest:
        raise SystemExit("최근 시세가 없습니다")
    try:
        with open(OUT, encoding="utf-8") as f:
            if json.load(f).get("d", "").replace("-", "") >= latest:
                print("이미 최신:", latest)
                return
    except Exception:
        pass
    days = [d for d in days if d <= latest]

    hist, meta = {}, {}
    def day(job):
        path, kind, d = job
        return kind, d, call(path, key, basDt=d)
    with ThreadPoolExecutor(4) as ex:
        for kind, d, items in ex.map(day, [(p, k, d) for p, k in ((STOCK, 0), (ETF, 1)) for d in days]):
            for x in items:
                code = str(x["srtnCd"])[-6:]
                hist.setdefault(code, []).append((d, num(x["clpr"]), num(x["vs"]), num(x["trqu"])))
                if d == latest:
                    meta[code] = (x["itmsNm"], kind, x.get("mrktCtg") or "ETF", num(x.get("trPrc")))
    rows = []
    for code, (name, kind, market, amt) in meta.items():
        if market == "KONEX":
            continue
        r = item_row(code, name, kind, market, sorted(hist[code]), amt)
        if r:
            rows.append(r)
    rows.sort(key=lambda r: -r[13])
    if len(rows) < 1500:
        raise SystemExit(f"종목이 너무 적어 저장하지 않습니다: {len(rows)}")

    idx = []
    for name, market in (("코스피", "KOSPI"), ("코스닥", "KOSDAQ")):
        got = call(INDEX, key, idxNm=name, beginBasDt=days[-1])
        s = pd.Series({pd.Timestamp(str(x["basDt"])): num(x["clpr"]) for x in got if x.get("idxNm") == name}).sort_index()
        if len(s) < 61:
            continue
        e, d = md.expected_range(s), md.indicators(s)
        chg = [r[5] for r in rows if r[3] == market and r[2] == 0]
        idx.append({"n": name, "p": d["last"], "c": d["chg_pct"], "h": d["from_high_pct"], "e": e["pct"], "lo": e["low"],
                    "hi": e["high"], "hit": e["hit"], "days": e["n"], "lv": e["level"], "up": sum(c > 0 for c in chg),
                    "dn": sum(c < 0 for c in chg), "s": [round(float(v), 2) for v in s.tail(60)]})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "src": "금융위원회 주식·증권상품·지수시세정보(공공데이터포털)을 가공함", "lic": "CC BY-SA 4.0 (저작자표시-동일조건변경허락), 공공누리 제1유형", "d": f"{latest[:4]}-{latest[4:6]}-{latest[6:]}", "made": md.now_kst().strftime("%Y-%m-%d %H:%M"),
                   "idx": idx, "items": rows}, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    print(f"저장: {latest} 기준 {len(rows)}종목, 지수 {len(idx)}개")


if __name__ == "__main__":
    k = os.environ.get("DATA_GO_KR_KEY", "").strip()
    if not k:
        print("DATA_GO_KR_KEY가 없어 건너뜁니다")
        sys.exit(0)
    build(requests.utils.unquote(k))
