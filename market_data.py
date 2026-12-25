# -*- coding: utf-8 -*-
"""
시세·수급 수집과 지표 계산.
- 시세: 야후(yfinance) 1년 일봉. 국내는 야후의 당일 종가가 늦게 채워져 네이버 KRX 정규장 값으로 메운다.
- 수급: 국내는 외국인·기관 순매수(네이버), 미국은 무료 수급 자료가 없어 상승일/하락일 거래량 비율로 대신한다.
- 네이버 주소는 비공식이라 언제든 바뀔 수 있다. 실패하면 그 항목만 비우고 나머지는 정상 동작한다.
"""
import datetime
import math

import pandas as pd
import requests
import yfinance as yf

KST = datetime.timezone(datetime.timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0"}
NAVER_INDEX = {"^KS11": "KOSPI", "^KQ11": "KOSDAQ"}
_HIST, _FLOW, _CODE = {}, {}, {}


def now_kst():
    return datetime.datetime.now(KST)


def safe(v, nd=2):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, nd) if math.isfinite(f) else None


def _num(s):
    return float(str(s).replace(",", "").replace("+", ""))


def _get(url, **params):
    r = requests.get(url, params=params or None, headers=UA, timeout=12)
    r.raise_for_status()
    return r.json()


def is_kr(symbol):
    return (symbol or "").endswith((".KS", ".KQ")) or symbol in NAVER_INDEX


# ── 시세 ────────────────────────────────────────────────
def _naver_last_bar(symbol):
    """국내 종목·지수의 최신 정규장 값 → (날짜, 종가, 거래량, 장중 여부)."""
    if symbol in NAVER_INDEX:
        url = f"https://polling.finance.naver.com/api/realtime/domestic/index/{NAVER_INDEX[symbol]}"
    else:
        url = f"https://polling.finance.naver.com/api/realtime/domestic/stock/{symbol[:6]}"
    d = _get(url)["datas"][0]
    day = pd.Timestamp(d["localTradedAt"][:10])
    return day, float(d["closePriceRaw"]), float(d["accumulatedTradingVolumeRaw"]), d.get("marketStatus") == "OPEN"


def history(symbol):
    """1년 일봉 DataFrame(Close, Volume). 날짜 인덱스는 시간대 없는 현지 날짜."""
    if symbol in _HIST:
        return _HIST[symbol]
    df = pd.DataFrame(columns=["Close", "Volume"], dtype=float)
    for attempt in range(2):
        try:
            raw = yf.Ticker(symbol).history(period="1y", interval="1d")
            if not raw.empty:
                df = raw[["Close", "Volume"]].copy()
                df.index = pd.to_datetime([t.date() for t in df.index])
                df = df[~df.index.duplicated(keep="last")]
                break
        except Exception as e:
            print(f"시세 재시도 {symbol}: {type(e).__name__}")
    if is_kr(symbol):
        try:
            day, close, vol, _ = _naver_last_bar(symbol)
            if df.empty or day >= df.dropna(subset=["Close"]).index[-1]:
                df.loc[day, ["Close", "Volume"]] = [close, vol]
        except Exception as e:
            print(f"네이버 종가 보정 실패 {symbol}: {type(e).__name__}")
    df = df.dropna(subset=["Close"]).sort_index()
    _HIST[symbol] = df
    return df


def session_open(symbol, bar_day, now=None):
    """마지막 봉이 아직 장이 끝나지 않은 당일 봉인지."""
    now = now or now_kst()
    if is_kr(symbol):
        t, close = now, datetime.time(15, 30)
    else:
        try:
            from zoneinfo import ZoneInfo
            t = now.astimezone(ZoneInfo("America/New_York"))
        except Exception:
            t = now.astimezone(datetime.timezone(datetime.timedelta(hours=-5)))
        d = t.date()
        thanksgiving_friday = d.month == 11 and d.weekday() == 4 and 23 <= d.day <= 29
        early = (d.month, d.day) in ((12, 24), (7, 3)) or thanksgiving_friday      # 미국 조기 폐장일
        close = datetime.time(13 if early else 16, 0)
    return bar_day.date() == t.date() and t.weekday() < 5 and t.time() < close


def ewma_sigma(rets, lam=0.94):
    """RiskMetrics 방식 일간 변동성. 각 날짜 값은 그날까지의 수익률만 쓴다."""
    return (rets.pow(2).ewm(alpha=1 - lam, adjust=False).mean()).pow(0.5)


def expected_range(close):
    """다음 거래일 예상 등락폭(1시그마)과, 같은 방법을 과거에 썼을 때의 적중률."""
    rets = close.pct_change().dropna()
    if len(rets) < 60:
        return None
    sig = ewma_sigma(rets)
    test = pd.DataFrame({"r": rets.abs(), "s": sig.shift(1)}).dropna().tail(120)
    last, s = float(close.iloc[-1]), float(sig.iloc[-1])
    rank = float((sig.tail(250) <= s).mean() * 100)
    return {"pct": safe(s * 100), "low": safe(last * (1 - s)), "high": safe(last * (1 + s)),
            "hit": round(float((test.r <= test.s).mean() * 100)), "n": len(test),
            "level": "높음" if rank >= 67 else "낮음" if rank < 33 else "보통", "rank": round(rank)}


def rsi(close, period=14):
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = -delta.clip(upper=0).rolling(period).mean()
    val = (100 - 100 / (1 + gain / loss.replace(0, float("nan")))).dropna()
    return safe(val.iloc[-1], 1) if len(val) else None


def indicators(close):
    """종가 시계열 → 화면·채점용 지표."""
    last, prev = float(close.iloc[-1]), float(close.iloc[-2])
    rets = close.pct_change().dropna()
    ma20 = float(close.tail(20).mean())
    ma60 = float(close.tail(60).mean()) if len(close) >= 60 else None
    hi, lo = float(close.max()), float(close.min())
    r20 = close.tail(20)
    return {
        "last": safe(last), "chg_pct": safe((last / prev - 1) * 100),
        "vol_annual": safe(rets.tail(20).std() * math.sqrt(252) * 100, 1),
        "range20_pct": safe((r20.max() / r20.min() - 1) * 100, 1),
        "rsi": rsi(close), "ma20": safe(ma20), "ma60": safe(ma60),
        "trend": "상승" if (ma60 and ma20 > ma60) else "하락/횡보",
        "from_high_pct": safe((last / hi - 1) * 100, 1),
        "pos52": round((last - lo) / (hi - lo) * 100) if hi > lo else None,
        "ret20_pct": safe((last / float(close.iloc[-21]) - 1) * 100, 1) if len(close) > 21 else None,
        "exp_pct": safe(float(ewma_sigma(rets).iloc[-1]) * 100),
    }


def analyze(name, symbol, group="지표"):
    base = {"name": name, "symbol": symbol, "group": group}
    try:
        df = history(symbol)
        if len(df) < 5:
            return {**base, "error": "no data"}
        day = df.index[-1]
        return {**base, **indicators(df["Close"]), "as_of": day.strftime("%Y-%m-%d"),
                "live": session_open(symbol, day)}
    except Exception as e:
        return {**base, "error": str(e)[:120]}


def chart_score(d: dict) -> str:
    """차(차트)를 20일선 위치·추세·RSI 과열로 판정."""
    if not d or d.get("error") or d.get("last") is None or d.get("ma20") is None:
        return "❓"
    pts = int(d["last"] > d["ma20"]) + int(d.get("trend") == "상승")
    sym = "✅" if pts == 2 else "⚠️" if pts == 1 else "❌"
    if sym == "✅" and (d.get("rsi") or 0) >= 80:
        sym = "⚠️"                                           # 과열
    return sym


# ── 수급 ────────────────────────────────────────────────
def kr_flow_rows(code, before=None, size=20):
    p = {"pageSize": size}
    if before:
        p["bizdate"] = before
    out = []
    for r in _get(f"https://m.stock.naver.com/api/stock/{code}/trend", **p):
        try:
            px = _num(r["closePrice"])
            out.append({"d": r["bizdate"], "f": _num(r["foreignerPureBuyQuant"]) * px / 1e8,
                        "i": _num(r["organPureBuyQuant"]) * px / 1e8})
        except (KeyError, ValueError):
            continue
    return out                                                 # 최신순, 억원


def _streak(vals):
    """최신순 값 목록에서 같은 방향이 며칠 이어졌는지. 순매도면 음수."""
    if not vals or vals[0] == 0:
        return 0
    s = 1 if vals[0] > 0 else -1
    n = 0
    for v in vals:
        if v * s <= 0:
            break
        n += 1
    return n * s


def flow_from_rows(rows):
    if len(rows) < 5:
        return None
    f5, i5 = sum(r["f"] for r in rows[:5]), sum(r["i"] for r in rows[:5])
    sym = "✅" if f5 > 0 and i5 > 0 else "❌" if f5 < 0 and i5 < 0 else "⚠️"
    d = rows[0]["d"]
    return {"sym": sym, "kind": "KR", "as_of": f"{d[:4]}-{d[4:6]}-{d[6:]}",
            "foreign5": round(f5), "inst5": round(i5),
            "foreign_streak": _streak([r["f"] for r in rows]), "inst_streak": _streak([r["i"] for r in rows])}


def flow_from_volume(df):
    """최근 20거래일 상승일 거래량 ÷ 하락일 거래량."""
    t = df.tail(21)
    if len(t) < 21:
        return None
    chg, vol = t["Close"].diff().iloc[1:], t["Volume"].iloc[1:]
    up, dn = float(vol[chg > 0].sum()), float(vol[chg < 0].sum())
    if up + dn <= 0:
        return None
    ratio = up / dn if dn else 9.99
    return {"sym": "✅" if ratio >= 1.2 else "❌" if ratio <= 0.8 else "⚠️", "kind": "VOL",
            "ratio": round(min(ratio, 9.99), 2)}


def flow(symbol):
    if symbol not in _FLOW:
        res = None
        try:
            if is_kr(symbol):
                res = flow_from_rows(kr_flow_rows(symbol[:6]))
            else:
                res = flow_from_volume(history(symbol))
        except Exception as e:
            print(f"수급 건너뜀 {symbol}: {type(e).__name__}")
        _FLOW[symbol] = res
    return _FLOW[symbol]


def market_flows():
    """코스피·코스닥 투자자별 순매수(억원)."""
    out = {}
    for idx in ("KOSPI", "KOSDAQ"):
        try:
            d = _get(f"https://m.stock.naver.com/api/index/{idx}/trend")
            b = d["bizdate"]
            out[idx] = {"date": f"{b[:4]}-{b[4:6]}-{b[6:]}", "foreign": int(_num(d["foreignValue"])),
                        "inst": int(_num(d["institutionalValue"])), "personal": int(_num(d["personalValue"]))}
        except Exception as e:
            print(f"시장 수급 건너뜀 {idx}: {type(e).__name__}")
    return out


# ── 종목 찾기 ───────────────────────────────────────────
def find_kr_symbol(name):
    """국내 종목명 → 야후 심볼. 이름이 정확히 같을 때만 인정한다."""
    key = (name or "").split("(")[0].replace(" ", "").upper()
    if not key:
        return None
    if key not in _CODE:
        _CODE[key] = None
        try:
            for it in _get("https://ac.stock.naver.com/ac", q=key, target="stock").get("items", []):
                if it.get("nationCode") == "KOR" and it["name"].replace(" ", "").upper() == key:
                    _CODE[key] = it["code"] + (".KQ" if it.get("typeCode") == "KOSDAQ" else ".KS")
                    break
        except Exception as e:
            print(f"종목 검색 실패 {name}: {type(e).__name__}")
    return _CODE[key]
