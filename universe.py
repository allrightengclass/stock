#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
이용자가 '내 종목'에 담을 수 있는 공용 종목 데이터 → docs/universe.json
국내 시가총액 상위(코스피 250, 코스닥 250), 국내 ETF 순자산 상위 45, 미국 주요 종목과 ETF.
AI를 쓰지 않고 차트·수급만 규칙으로 계산한다. 실패하면 이전 파일을 그대로 둔다.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests
import yfinance as yf

import market_data as md

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "universe.json")

# 섹터 → "티커=한글 이름"
US = {
    "반도체": "NVDA=엔비디아 AVGO=브로드컴 AMD=AMD TSM=TSMC ASML=ASML MU=마이크론 QCOM=퀄컴 TXN=텍사스인스트루먼트 INTC=인텔 AMAT=어플라이드머티어리얼즈 LRCX=램리서치 KLAC=KLA ARM=ARM MRVL=마벨 ADI=아날로그디바이스",
    "빅테크·AI": "AAPL=애플 MSFT=마이크로소프트 GOOGL=알파벳 AMZN=아마존 META=메타 PLTR=팔란티어 ORCL=오라클 IBM=IBM CRM=세일즈포스 ADBE=어도비 NOW=서비스나우 SNOW=스노우플레이크 CRWD=크라우드스트라이크 PANW=팔로알토 NET=클라우드플레어 DDOG=데이터독 SHOP=쇼피파이 UBER=우버 ABNB=에어비앤비 APP=앱러빈 SMCI=슈퍼마이크로 DELL=델 ANET=아리스타 CSCO=시스코",
    "미디어·통신": "NFLX=넷플릭스 DIS=디즈니 SPOT=스포티파이 RBLX=로블록스 T=AT&T VZ=버라이즌 TMUS=T모바일 RDDT=레딧",
    "자동차·모빌리티": "TSLA=테슬라 F=포드 GM=GM RIVN=리비안 TM=도요타",
    "우주·방산": "SPCX=스페이스X LMT=록히드마틴 RTX=RTX NOC=노스롭그루먼 GD=제너럴다이내믹스 BA=보잉 RKLB=로켓랩 GE=GE에어로스페이스 ASTS=AST스페이스모바일",
    "금융": "BRK-B=버크셔해서웨이 JPM=JP모건 BAC=뱅크오브아메리카 WFC=웰스파고 GS=골드만삭스 MS=모건스탠리 C=씨티 V=비자 MA=마스터카드 AXP=아메리칸익스프레스 BLK=블랙록 PYPL=페이팔 SOFI=소파이 HOOD=로빈후드 COIN=코인베이스 MSTR=스트래티지",
    "헬스케어": "LLY=일라이릴리 UNH=유나이티드헬스 JNJ=존슨앤드존슨 MRK=머크 ABBV=애브비 PFE=화이자 NVO=노보노디스크 AMGN=암젠 GILD=길리어드 VRTX=버텍스 ISRG=인튜이티브서지컬 TMO=써모피셔 ABT=애보트 MRNA=모더나",
    "소비재": "WMT=월마트 COST=코스트코 HD=홈디포 PG=P&G KO=코카콜라 PEP=펩시코 MCD=맥도날드 SBUX=스타벅스 NKE=나이키 LULU=룰루레몬 TGT=타깃 LOW=로우스 PM=필립모리스 MO=알트리아 CMG=치폴레 BKNG=부킹홀딩스",
    "에너지": "XOM=엑슨모빌 CVX=셰브론 COP=코노코필립스 OXY=옥시덴탈 SLB=SLB",
    "산업·전력": "CAT=캐터필러 DE=디어 HON=하니웰 GEV=GE버노바 ETN=이튼 VRT=버티브 UPS=UPS VST=비스트라 CEG=컨스텔레이션에너지 NEE=넥스트에라 OKLO=오클로",
    "리츠": "O=리얼티인컴 AMT=아메리칸타워 PLD=프로로지스",
    "ETF·지수": "SPY=SPY(S&P500) VOO=VOO(S&P500) IVV=IVV(S&P500) QQQ=QQQ(나스닥100) QQQM=QQQM(나스닥100) DIA=DIA(다우) IWM=IWM(러셀2000) VTI=VTI(미국전체) VT=VT(전세계) SCHD=SCHD(미배당) VYM=VYM(고배당) VIG=VIG(배당성장) JEPI=JEPI(월배당) JEPQ=JEPQ(월배당) SOXX=SOXX(미반도체) SMH=SMH(미반도체) XLK=XLK(기술) XLF=XLF(금융) XLE=XLE(에너지) XLV=XLV(헬스케어) ITA=ITA(미방산) ARKK=ARKK(혁신) VNQ=VNQ(리츠) EWY=EWY(한국) GLD=GLD(금) SLV=SLV(은) TLT=TLT(미장기채) SGOV=SGOV(초단기채) BND=BND(채권) TQQQ=TQQQ(나스닥3배) SQQQ=SQQQ(나스닥-3배) SOXL=SOXL(반도체3배) UPRO=UPRO(S&P3배) QLD=QLD(나스닥2배) IBIT=IBIT(비트코인)",
}
KR_SECTOR = {
    "반도체": "반도체와반도체장비", "자동차·모빌리티": "자동차 자동차부품", "금융": "은행 증권 카드 손해보험 생명보험 기타금융 창업투자",
    "헬스케어": "제약 생물공학 건강관리업체및서비스 건강관리장비와용품 생명과학도구및서비스 건강관리기술",
    "우주·방산": "우주항공과국방", "조선·기계": "조선 기계 해운사", "전자부품": "전자장비와기기 전자제품 핸드셋 디스플레이패널 디스플레이장비및부품 컴퓨터와주변기기 통신장비",
    "인터넷·게임": "양방향미디어와서비스 게임엔터테인먼트 소프트웨어 IT서비스 인터넷과카탈로그소매", "2차전지·전기": "전기제품 전기장비",
    "화학·철강": "화학 철강 비철금속", "에너지": "석유와가스 전기유틸리티 가스유틸리티 복합유틸리티 에너지장비및서비스",
    "소비재": "화장품 식품 음료 담배 백화점과일반상점 섬유,의류,신발,호화품 가정용품 가정용기기와용품 식품과기본식료품소매 호텔,레스토랑,레저 레저용장비와제품 전문소매",
    "미디어·통신": "무선통신서비스 다각화된통신서비스 방송과엔터테인먼트 광고 출판", "건설": "건설 건축제품 건축자재", "지주·복합": "복합기업 무역회사와판매업체 판매업체 상업서비스와공급품",
    "운송": "항공사 항공화물운송과물류 도로와철도운송 운송인프라",
}


def kr_sectors(need, known):
    """종목코드 → 섹터. 이미 아는 종목은 다시 묻지 않는다."""
    out = {c: known[c] for c in need if known.get(c)}
    if len(out) >= len(need) * 0.97:
        return out
    where = {g: sec for sec, names in KR_SECTOR.items() for g in names.split()}
    for g in md._get("https://m.stock.naver.com/api/stocks/industry", page=1, pageSize=100).get("groups", []):
        try:
            for page in range(1, min(g["totalCount"], 300) // 100 + 2):
                d = md._get(f"https://m.stock.naver.com/api/stocks/industry/{g['no']}", page=page, pageSize=100)
                for s in d.get("stocks", []):
                    if s["itemCode"] in need:
                        out[s["itemCode"]] = where.get(g["name"], "기타")
        except Exception as e:
            print("업종 건너뜀", g.get("name"), type(e).__name__)
    return out


def kr_list():
    rows = []
    for market, suffix, n in (("KOSPI", ".KS", 250), ("KOSDAQ", ".KQ", 250)):
        got = []
        for page in (1, 2, 3):
            d = md._get(f"https://m.stock.naver.com/api/stocks/marketValue/{market}", page=page, pageSize=100)
            got += [s for s in d["stocks"] if s.get("stockEndType") == "stock"]
        for s in got[:n]:
            try:
                rows.append({"n": s["stockName"], "y": s["itemCode"] + suffix, "last": md._num(s["closePrice"]),
                             "day": s["localTradedAt"][:10], "vol": md._num(s["accumulatedTradingVolume"])})
            except ValueError:                               # 거래정지 등으로 값이 '-'인 종목
                continue
    r = requests.get("https://finance.naver.com/api/sise/etfItemList.nhn", headers=md.UA, timeout=15)
    etfs = json.loads(r.content.decode("euc-kr", "ignore"))["result"]["etfItemList"]
    day = rows[0]["day"]
    for e in sorted(etfs, key=lambda x: -x["marketSum"])[:45]:
        rows.append({"n": e["itemname"], "y": e["itemcode"] + ".KS", "last": float(e["nowVal"]), "day": day,
                     "vol": float(e["quant"]), "s": "ETF·지수"})
    return rows


def build():
    try:
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)
    except Exception:
        old = {}
    known = {i["y"][:6]: i.get("s") for i in old.get("items", []) if md.is_kr(i["y"])}
    kr = kr_list()
    sec = kr_sectors({r["y"][:6] for r in kr if "s" not in r}, known)
    rows = kr + [{"n": p.split("=")[1], "y": p.split("=")[0], "s": s} for s, line in US.items() for p in line.split()]

    syms = [r["y"] for r in rows]
    data = pd.concat([yf.download(syms[i:i + 100], period="1y", auto_adjust=True, progress=False, threads=6)[["Close", "Volume"]]
                      for i in range(0, len(syms), 100)], axis=1, sort=True)
    with ThreadPoolExecutor(8) as ex:
        def rows_of(r):
            try:
                return md.kr_flow_rows(r["y"][:6], size=20)
            except Exception:
                return []
        flows = dict(zip((r["y"] for r in kr), ex.map(rows_of, kr)))

    items = []
    for r in rows:
        try:
            df = pd.DataFrame({"Close": data["Close"][r["y"]], "Volume": data["Volume"][r["y"]]})
            df.index = pd.to_datetime([t.date() for t in df.index])
            if r.get("day"):
                df.loc[pd.Timestamp(r["day"]), ["Close", "Volume"]] = [r["last"], r["vol"]]
            df = df.dropna(subset=["Close"]).sort_index()
            if len(df) < 25:
                continue
            d = md.indicators(df["Close"])
            f = md.flow_from_rows(flows[r["y"]]) if r["y"] in flows else md.flow_from_volume(df)
            day = df.index[-1]
            it = {"n": r["n"], "y": r["y"], "s": r.get("s") or sec.get(r["y"][:6], "기타"), "d": day.strftime("%Y-%m-%d"),
                  "p": d["last"], "c": d["chg_pct"], "h": d["from_high_pct"], "w": d["pos52"], "r": d["rsi"],
                  "e": d["exp_pct"], "a": md.chart_score(d)}
            if md.session_open(r["y"], day):
                it["l"] = 1
            if f:
                it["f"] = [f["sym"], f["foreign5"], f["inst5"], f["foreign_streak"], f["inst_streak"]] if f["kind"] == "KR" else [f["sym"], f["ratio"]]
            items.append(it)
        except Exception as e:
            print("건너뜀", r["y"], type(e).__name__)
    if len(items) < len(rows) * 0.8:
        raise SystemExit(f"수집 실패가 많아 이전 파일을 유지합니다 ({len(items)}/{len(rows)})")
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(md_clean({"updated_at": md.now_kst().strftime("%Y-%m-%d %H:%M KST"), "items": items}), f,
                  ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    print(f"universe {len(items)}/{len(rows)}종목")


def md_clean(o):
    if isinstance(o, dict):
        return {k: md_clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [md_clean(v) for v in o]
    return None if isinstance(o, float) and o != o else o


if __name__ == "__main__":
    build()
