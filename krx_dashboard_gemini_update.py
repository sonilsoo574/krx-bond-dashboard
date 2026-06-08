# ============================================================
# KRX + Gemini + Korea/US/China/Japan News Cross-Check Market Dashboard
# 파일명 권장: krx_dashboard_gemini_update.py
#
# 실행:
#   cd "C:\Users\손일수\파이썬 데이터\krx_project\쓸거"
#   streamlit run krx_dashboard_gemini_update.py
#
# 필요 패키지:
#   pip install streamlit pandas requests plotly xlsxwriter beautifulsoup4 google-genai yfinance selenium webdriver-manager
#
# 핵심 개선 사항:
#   1) 인포맥스 단일 검색 실패 시에도 Bing News RSS 기반으로 기사 후보 수집
#   2) 한국/미국/중국/일본 증시를 기준일자 중심으로 각각 검색·교차검증
#   3) Gemini 실패 시 로컬 규칙 기반 요약으로 대체
#   4) 선택적으로 yfinance 글로벌 지수 데이터 병합
# ============================================================

from __future__ import annotations

import html
import os
import re
import sys
import time
import random
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import requests
import streamlit as st

# ------------------------------------------------------------
# 선택 라이브러리
# ------------------------------------------------------------
try:
    import plotly.express as px
    PLOTLY_AVAILABLE = True
except Exception:
    px = None
    PLOTLY_AVAILABLE = False

try:
    from bs4 import BeautifulSoup
    BS4_AVAILABLE = True
except Exception:
    BeautifulSoup = None
    BS4_AVAILABLE = False

try:
    from google import genai
    from google.genai import types
    GEMINI_AVAILABLE = True
except Exception:
    genai = None
    types = None
    GEMINI_AVAILABLE = False

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except Exception:
    yf = None
    YFINANCE_AVAILABLE = False

try:
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from webdriver_manager.chrome import ChromeDriverManager
    SELENIUM_AVAILABLE = True
except Exception:
    SELENIUM_AVAILABLE = False


# ============================================================
# 0. python 파일 직접 실행 시 Streamlit 자동 실행
# ============================================================

def _is_running_with_streamlit() -> bool:
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        return get_script_run_ctx() is not None
    except Exception:
        return False


def _auto_run_streamlit_if_needed() -> None:
    if _is_running_with_streamlit():
        return

    file_path = Path(__file__).resolve() if "__file__" in globals() else Path("krx_dashboard_gemini_update.py")
    print("\n" + "=" * 80)
    print("Streamlit 대시보드를 실행합니다.")
    print(f"실행 명령: streamlit run {file_path.name}")
    print("=" * 80 + "\n")

    try:
        subprocess.run([sys.executable, "-m", "streamlit", "run", str(file_path)], check=False)
    except FileNotFoundError:
        print("streamlit을 찾지 못했습니다. 먼저 `pip install streamlit`을 실행하세요.")
    except Exception as e:
        print(f"Streamlit 실행 중 오류가 발생했습니다: {e}")
    sys.exit(0)


_auto_run_streamlit_if_needed()


# ============================================================
# 1. 기본 설정
# ============================================================

st.set_page_config(
    page_title="KRX x Gemini 글로벌 주식시장 브리핑",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

BASE_URL = "https://data-dbg.krx.co.kr/svc/apis"
INFOMAX_BASE_URL = "https://news.einfomax.co.kr"

# 사용자가 제공한 기존 코드의 API Key를 그대로 코드 내부에서 사용합니다.
# 외부 공유용 파일로 사용하지 마세요.
KRX_AUTH_KEY_IN_CODE = "18681DF95790434AAC4686123D59B17F7F99EECF"
GEMINI_API_KEY_IN_CODE = "AQ.Ab8RN6LkMkUul_ZQCXbZ77Pc_PfDNzvs5140jj6YyR5y2Iptsg"
GEMINI_MODEL_NAME = "gemini-2.5-flash"

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
}

REGION_ORDER = ["한국", "미국", "중국", "일본"]

REGION_CONFIG = {
    "한국": {
        "queries": [
            "코스피 코스닥 마감 증시",
            "한국 증시 마감 코스피 코스닥",
            "증시-마감 코스피 코스닥",
            "국내 증시 마감 외국인 기관 코스피",
            "연합인포맥스 증시-마감 코스피 코스닥",
        ],
        "must_keywords": ["코스피", "코스닥", "증시", "마감", "국내"],
    },
    "미국": {
        "queries": [
            "뉴욕증시 마감 다우 나스닥 S&P500",
            "미국 증시 마감 나스닥 S&P500",
            "뉴욕증시 다우 나스닥 마감",
            "Wall Street close Nasdaq S&P 500 Korean",
        ],
        "must_keywords": ["뉴욕증시", "미국", "나스닥", "S&P", "다우", "월가"],
    },
    "중국": {
        "queries": [
            "중국 증시 마감 상하이종합 선전성분 홍콩 항셍",
            "중화권 증시 마감 상하이 홍콩 항셍",
            "상하이종합 마감 중국 증시",
            "China stocks close Shanghai Hang Seng Korean",
        ],
        "must_keywords": ["중국", "상하이", "항셍", "홍콩", "중화권", "선전"],
    },
    "일본": {
        "queries": [
            "일본 증시 마감 닛케이 토픽스",
            "도쿄증시 마감 닛케이225 토픽스",
            "닛케이 마감 일본 증시 엔화",
            "Japan stocks close Nikkei Topix Korean",
        ],
        "must_keywords": ["일본", "닛케이", "토픽스", "도쿄", "엔화", "Nikkei", "Topix"],
    },
}

GLOBAL_INDEX_TICKERS = {
    "미국:S&P500": "^GSPC",
    "미국:NASDAQ": "^IXIC",
    "미국:Dow": "^DJI",
    "중국:상하이종합": "000001.SS",
    "중국:선전성분": "399001.SZ",
    "홍콩:항셍": "^HSI",
    "일본:닛케이225": "^N225",
    "일본:TOPIX": "^TOPX",
}


# ============================================================
# 2. 화면 디자인/공통 포맷
# ============================================================

def inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.2rem; padding-bottom: 2rem; max-width: 1520px; }
        .main-header {
            padding: 1.25rem 1.45rem;
            border-radius: 22px;
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 55%, #0247c3 100%);
            color: white;
            margin-bottom: 1rem;
            box-shadow: 0 14px 34px rgba(15, 23, 42, 0.18);
        }
        .main-header h1 { margin: 0; font-size: 2.05rem; font-weight: 850; letter-spacing: -0.04em; }
        .main-header p { margin: .45rem 0 0 0; color: #dbeafe; font-size: .98rem; }
        .status-chip {
            display: inline-block; padding: .25rem .65rem; margin-right: .35rem; border-radius: 999px;
            font-size: .78rem; font-weight: 750; background: rgba(255,255,255,.14); color: #f8fafc;
            border: 1px solid rgba(255,255,255,.18);
        }
        .metric-card {
            padding: 1rem 1.05rem; border-radius: 18px; background: #fff; border: 1px solid #e5e7eb;
            box-shadow: 0 8px 20px rgba(15, 23, 42, .05); min-height: 118px;
        }
        .metric-label { font-size: .82rem; color: #64748b; font-weight: 750; margin-bottom: .35rem; }
        .metric-value { font-size: 1.55rem; color: #0f172a; font-weight: 850; line-height: 1.15; }
        .metric-delta-pos { font-size: .86rem; color: #dc2626; font-weight: 750; margin-top: .35rem; }
        .metric-delta-neg { font-size: .86rem; color: #2563eb; font-weight: 750; margin-top: .35rem; }
        .metric-delta-neu { font-size: .86rem; color: #475569; font-weight: 750; margin-top: .35rem; }
        .ai-box { padding: 1.1rem 1.2rem; border-radius: 18px; background: #f8fafc; border-left: 5px solid #0247c3; margin-bottom: 1rem; }
        .warning-box { padding: .9rem 1rem; border-radius: 15px; background: #fff7ed; border: 1px solid #fed7aa; color: #9a3412; font-size: .92rem; margin: .8rem 0; }
        .soft-card { padding: .95rem 1rem; border-radius: 16px; background: white; border: 1px solid #e5e7eb; box-shadow: 0 6px 14px rgba(15,23,42,.04); }
        div[data-testid="stDataFrame"] { border-radius: 12px; overflow: hidden; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def fmt_num(x, digits: int = 2, suffix: str = "") -> str:
    if pd.isna(x):
        return "-"
    try:
        return f"{float(x):,.{digits}f}{suffix}"
    except Exception:
        return "-"


def fmt_pct(x, digits: int = 2) -> str:
    if pd.isna(x):
        return "-"
    try:
        return f"{float(x):+.{digits}f}%"
    except Exception:
        return "-"


def delta_class(value) -> str:
    if pd.isna(value):
        return "metric-delta-neu"
    try:
        value = float(value)
        if value > 0:
            return "metric-delta-pos"
        if value < 0:
            return "metric-delta-neg"
        return "metric-delta-neu"
    except Exception:
        return "metric-delta-neu"


def metric_card(label: str, value: str, delta: str = "", delta_value=None) -> None:
    css_class = delta_class(delta_value)
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-label">{html.escape(str(label))}</div>
            <div class="metric-value">{html.escape(str(value))}</div>
            <div class="{css_class}">{html.escape(str(delta))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def header_box(bas_dd_fmt: str, include_news: bool, include_gemini: bool) -> None:
    st.markdown(
        f"""
        <div class="main-header">
            <div>
                <span class="status-chip">기준일자 {bas_dd_fmt}</span>
                <span class="status-chip">뉴스 {'ON' if include_news else 'OFF'}</span>
                <span class="status-chip">Gemini {'ON' if include_gemini else 'OFF'}</span>
                <span class="status-chip">한국·미국·중국·일본</span>
            </div>
            <h1>KRX x Gemini 글로벌 주식시장 브리핑</h1>
            <p>KRX 수치, 글로벌 증시 뉴스 교차검증, Gemini 요약을 결합한 시황 정리 대시보드</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_bar_chart(df: pd.DataFrame, x_col: str, y_col: str, title: str, orientation: str = "h", height: int = 360) -> None:
    if df is None or df.empty or x_col not in df.columns or y_col not in df.columns:
        st.info("차트로 표시할 데이터가 없습니다.")
        return
    chart_df = df[[x_col, y_col]].dropna().copy()
    if chart_df.empty:
        st.info("차트로 표시할 데이터가 없습니다.")
        return
    if PLOTLY_AVAILABLE:
        if orientation == "h":
            chart_df = chart_df.sort_values(y_col, ascending=True)
            fig = px.bar(chart_df, x=y_col, y=x_col, orientation="h", text=y_col, title=title)
        else:
            fig = px.bar(chart_df, x=x_col, y=y_col, text=y_col, title=title)
        fig.update_traces(texttemplate="%{text:.2f}", textposition="outside", cliponaxis=False)
        fig.update_layout(height=height, margin=dict(l=10, r=40, t=55, b=15), xaxis_title="", yaxis_title="", showlegend=False)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.bar_chart(chart_df.set_index(x_col)[y_col])


def safe_table_text(df: pd.DataFrame, max_rows: int = 20) -> str:
    if df is None or df.empty:
        return "데이터 없음"
    out = df.head(max_rows).copy()
    for col in out.columns:
        if pd.api.types.is_numeric_dtype(out[col]):
            out[col] = out[col].round(3)
    return out.to_csv(index=False)


# ============================================================
# 3. KRX Open API 및 국내 데이터 가공
# ============================================================

def to_number(x):
    if pd.isna(x):
        return pd.NA
    x = str(x).replace(",", "").strip()
    if x in ["", "-", "nan", "None"]:
        return pd.NA
    try:
        return float(x)
    except Exception:
        return pd.NA


def clean_krx_df(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    numeric_cols = [
        "TDD_CLSPRC", "CMPPREVDD_PRC", "FLUC_RT", "TDD_OPNPRC", "TDD_HGPRC", "TDD_LWPRC",
        "ACC_TRDVOL", "ACC_TRDVAL", "MKTCAP", "LIST_SHRS", "CLSPRC_IDX", "CMPPREVDD_IDX",
        "OPNPRC_IDX", "HGPRC_IDX", "LWPRC_IDX",
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col].apply(to_number), errors="coerce")
    return df


@st.cache_data(ttl=600, show_spinner=False)
def get_krx_data(endpoint: str, bas_dd: str, auth_key: str) -> pd.DataFrame:
    url = BASE_URL + endpoint
    response = requests.get(url, headers={"AUTH_KEY": auth_key}, params={"basDd": bas_dd}, timeout=25)
    if response.status_code != 200:
        raise RuntimeError(f"KRX API 호출 실패: endpoint={endpoint}, status={response.status_code}, response={response.text[:300]}")
    try:
        data = response.json()
    except Exception as e:
        raise RuntimeError(f"KRX 응답 JSON 변환 실패: {e}")
    rows = data.get("OutBlock_1", [])
    if not rows:
        return pd.DataFrame()
    return clean_krx_df(pd.DataFrame(rows))


@st.cache_data(ttl=600, show_spinner=False)
def get_latest_available_date(auth_key: str, max_back_days: int = 20) -> str:
    today = datetime.today()
    for i in range(max_back_days + 1):
        bas_dd = (today - timedelta(days=i)).strftime("%Y%m%d")
        try:
            df = get_krx_data("/sto/stk_bydd_trd", bas_dd, auth_key)
            if not df.empty:
                return bas_dd
        except Exception:
            continue
    raise ValueError(f"최근 {max_back_days}일 내 사용 가능한 KRX 데이터를 찾지 못했습니다.")


def rename_krx_columns(df: pd.DataFrame) -> pd.DataFrame:
    rename_map = {
        "BAS_DD": "기준일자", "ISU_CD": "종목코드", "ISU_SRT_CD": "단축코드", "ISU_NM": "종목명",
        "ISU_ABBRV": "종목명", "MKT_NM": "시장구분", "SECT_TP_NM": "소속부", "TDD_CLSPRC": "종가",
        "CMPPREVDD_PRC": "전일대비", "FLUC_TP_CD": "등락구분", "FLUC_RT": "등락률", "TDD_OPNPRC": "시가",
        "TDD_HGPRC": "고가", "TDD_LWPRC": "저가", "ACC_TRDVOL": "거래량", "ACC_TRDVAL": "거래대금",
        "MKTCAP": "시가총액", "LIST_SHRS": "상장주식수", "IDX_CLSS": "지수분류", "IDX_NM": "지수명",
        "CLSPRC_IDX": "종가", "CMPPREVDD_IDX": "전일대비", "OPNPRC_IDX": "시가", "HGPRC_IDX": "고가", "LWPRC_IDX": "저가",
    }
    return df.rename(columns=rename_map)


def add_readable_units(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "ACC_TRDVAL" in df.columns:
        df["거래대금_억원"] = df["ACC_TRDVAL"] / 100_000_000
    if "MKTCAP" in df.columns:
        df["시가총액_조원"] = df["MKTCAP"] / 1_000_000_000_000
    if "ACC_TRDVOL" in df.columns:
        df["거래량_만주"] = df["ACC_TRDVOL"] / 10_000
    return df


def add_market_contribution(view: pd.DataFrame) -> pd.DataFrame:
    df = view.copy()
    if not {"등락률", "시가총액_조원"}.issubset(df.columns):
        return df
    r = pd.to_numeric(df["등락률"], errors="coerce") / 100
    cap = pd.to_numeric(df["시가총액_조원"], errors="coerce")
    prev_cap = cap / (1 + r)
    prev_cap = prev_cap.where((1 + r).abs() > 1e-9)
    delta_cap = cap - prev_cap
    total_prev_cap = prev_cap.sum(skipna=True)
    df["전일추정시총_조원"] = prev_cap
    df["시총증감_조원"] = delta_cap
    if total_prev_cap and total_prev_cap != 0:
        df["지수기여도_bp"] = delta_cap / total_prev_cap * 10000
        df["지수기여도_%p"] = delta_cap / total_prev_cap * 100
    else:
        df["지수기여도_bp"] = pd.NA
        df["지수기여도_%p"] = pd.NA
    return df


def make_stock_view(df: pd.DataFrame) -> pd.DataFrame:
    df = rename_krx_columns(add_readable_units(df))
    cols = ["기준일자", "단축코드", "종목명", "시장구분", "종가", "전일대비", "등락률", "거래량_만주", "거래대금_억원", "시가총액_조원"]
    cols = [c for c in cols if c in df.columns]
    return add_market_contribution(df[cols].copy())


def make_index_view(df: pd.DataFrame) -> pd.DataFrame:
    df = rename_krx_columns(df.copy())
    if "ACC_TRDVAL" in df.columns:
        df["거래대금_억원"] = df["ACC_TRDVAL"] / 100_000_000
    cols = ["기준일자", "지수분류", "지수명", "종가", "전일대비", "등락률", "시가", "고가", "저가", "거래대금_억원"]
    return df[[c for c in cols if c in df.columns]].copy()


def market_overview(stock_view: pd.DataFrame, market_name: str) -> pd.DataFrame:
    total_count = len(stock_view)
    base = {
        "구분": market_name, "종목 수": 0, "상승": 0, "하락": 0, "보합": 0, "상승비율": 0.0, "하락비율": 0.0,
        "상승/하락비": 0.0, "평균등락률": 0.0, "중간등락률": 0.0, "거래대금_조원": 0.0, "시가총액_조원": 0.0,
        "시총증감_조원": 0.0, "시총기반수익률": 0.0,
    }
    if total_count == 0:
        return pd.DataFrame([base])
    up_count = int((stock_view["등락률"] > 0).sum())
    down_count = int((stock_view["등락률"] < 0).sum())
    flat_count = int((stock_view["등락률"] == 0).sum())
    total_trading_value = stock_view["거래대금_억원"].sum()
    total_market_cap = stock_view["시가총액_조원"].sum()
    market_delta = stock_view["시총증감_조원"].sum() if "시총증감_조원" in stock_view.columns else pd.NA
    prev_cap = stock_view["전일추정시총_조원"].sum() if "전일추정시총_조원" in stock_view.columns else pd.NA
    cap_based_return = market_delta / prev_cap * 100 if pd.notna(prev_cap) and prev_cap != 0 else pd.NA
    return pd.DataFrame([{
        "구분": market_name, "종목 수": total_count, "상승": up_count, "하락": down_count, "보합": flat_count,
        "상승비율": up_count / total_count * 100, "하락비율": down_count / total_count * 100,
        "상승/하락비": up_count / down_count if down_count else pd.NA,
        "평균등락률": stock_view["등락률"].mean(), "중간등락률": stock_view["등락률"].median(),
        "거래대금_조원": total_trading_value / 10_000, "시가총액_조원": total_market_cap,
        "시총증감_조원": market_delta, "시총기반수익률": cap_based_return,
    }])


def filter_main_indices(index_view: pd.DataFrame, keywords: List[str]) -> pd.DataFrame:
    if index_view.empty or "지수명" not in index_view.columns:
        return pd.DataFrame()
    mask = pd.Series(False, index=index_view.index)
    for keyword in keywords:
        mask = mask | index_view["지수명"].astype(str).str.contains(keyword, na=False)
    return index_view[mask].copy()


def get_primary_index_row(index_view: pd.DataFrame, primary_name: str) -> Optional[pd.Series]:
    if index_view.empty or "지수명" not in index_view.columns:
        return None
    exact = index_view[index_view["지수명"].astype(str).str.strip() == primary_name]
    if not exact.empty:
        return exact.iloc[0]
    contains = index_view[index_view["지수명"].astype(str).str.contains(primary_name, na=False)]
    if not contains.empty:
        return contains.iloc[0]
    return None


def top_contributors(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    if df.empty or "지수기여도_bp" not in df.columns:
        return pd.DataFrame()
    cols = ["종목명", "종가", "등락률", "거래대금_억원", "시가총액_조원", "지수기여도_bp", "시총증감_조원"]
    return df.sort_values("지수기여도_bp", ascending=False)[[c for c in cols if c in df.columns]].head(n).copy()


def bottom_contributors(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    if df.empty or "지수기여도_bp" not in df.columns:
        return pd.DataFrame()
    cols = ["종목명", "종가", "등락률", "거래대금_억원", "시가총액_조원", "지수기여도_bp", "시총증감_조원"]
    return df.sort_values("지수기여도_bp", ascending=True)[[c for c in cols if c in df.columns]].head(n).copy()


# ============================================================
# 4. 글로벌 지수 데이터: yfinance 선택 사용
# ============================================================

@st.cache_data(ttl=1800, show_spinner=False)
def get_global_index_data(target_yyyymmdd: str, enabled: bool = True) -> pd.DataFrame:
    if not enabled:
        return pd.DataFrame()
    if not YFINANCE_AVAILABLE:
        return pd.DataFrame([{"시장": "알림", "지수": "yfinance 미설치", "티커": "", "기준일": "", "종가": pd.NA, "전일대비": pd.NA, "등락률": pd.NA}])

    target_dt = datetime.strptime(target_yyyymmdd, "%Y%m%d")
    start = (target_dt - timedelta(days=8)).strftime("%Y-%m-%d")
    end = (target_dt + timedelta(days=4)).strftime("%Y-%m-%d")
    rows = []
    for name, ticker in GLOBAL_INDEX_TICKERS.items():
        try:
            hist = yf.download(ticker, start=start, end=end, progress=False, auto_adjust=False)
            if hist is None or hist.empty:
                continue
            close = hist["Close"].dropna()
            close = close[close.index.date <= target_dt.date()]
            if len(close) < 2:
                continue
            last_date = close.index[-1].strftime("%Y-%m-%d")
            last = float(close.iloc[-1])
            prev = float(close.iloc[-2])
            chg = last - prev
            ret = chg / prev * 100 if prev else pd.NA
            market, idx_name = name.split(":", 1)
            rows.append({"시장": market, "지수": idx_name, "티커": ticker, "기준일": last_date, "종가": last, "전일대비": chg, "등락률": ret})
        except Exception:
            continue
    return pd.DataFrame(rows)


# ============================================================
# 5. 뉴스 수집: RSS + 인포맥스 보조 + 본문 추출
# ============================================================

def clean_html_text(text: str) -> str:
    if not text:
        return ""
    text = html.unescape(str(text))
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_url(url: str) -> str:
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url)
    qs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    qs = [(k, v) for k, v in qs if not k.lower().startswith("utm_")]
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(qs), ""))


def parse_pub_date(pub_date: str) -> Optional[datetime]:
    if not pub_date:
        return None
    try:
        dt = parsedate_to_datetime(pub_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone(timedelta(hours=9))).replace(tzinfo=None)
    except Exception:
        return None


def is_date_near_target(dt: Optional[datetime], target_yyyymmdd: str, day_window: int) -> bool:
    if dt is None:
        return True
    target = datetime.strptime(target_yyyymmdd, "%Y%m%d")
    return abs((dt.date() - target.date()).days) <= day_window


def keyword_score(text: str, keywords: List[str]) -> int:
    text_l = text.lower()
    score = 0
    for kw in keywords:
        if kw.lower() in text_l:
            score += 1
    return score


def make_date_terms(target_yyyymmdd: str) -> List[str]:
    dt = datetime.strptime(target_yyyymmdd, "%Y%m%d")
    return [
        dt.strftime("%Y.%m.%d"),
        dt.strftime("%Y-%m-%d"),
        f"{dt.year}년 {dt.month}월 {dt.day}일",
        f"{dt.month}월 {dt.day}일",
    ]


@st.cache_data(ttl=1800, show_spinner=False)
def search_bing_news_rss(query: str, target_yyyymmdd: str, region: str, day_window: int = 1, max_items: int = 10) -> List[Dict[str, str]]:
    """Bing News RSS는 별도 API 키 없이 RSS 형식으로 뉴스 검색 결과를 반환함."""
    query_encoded = urllib.parse.quote(query)
    rss_url = f"https://www.bing.com/news/search?q={query_encoded}&format=RSS&setlang=ko-KR&cc=KR"
    articles = []
    try:
        response = requests.get(rss_url, headers=REQUEST_HEADERS, timeout=15)
        response.raise_for_status()
        root = ET.fromstring(response.content)
        for item in root.findall(".//item"):
            title = clean_html_text(item.findtext("title", default=""))
            link = item.findtext("link", default="")
            desc = clean_html_text(item.findtext("description", default=""))
            pub_raw = item.findtext("pubDate", default="")
            pub_dt = parse_pub_date(pub_raw)
            if not is_date_near_target(pub_dt, target_yyyymmdd, day_window):
                continue
            if not title or not link:
                continue
            text_for_score = f"{title} {desc}"
            score = keyword_score(text_for_score, REGION_CONFIG[region]["must_keywords"])
            # 검색어가 넓기 때문에 최소 키워드 1개 이상 들어간 기사만 사용
            if score < 1:
                continue
            articles.append({
                "region": region,
                "source_type": "Bing RSS",
                "source": "Bing News",
                "title": title,
                "link": normalize_url(link),
                "published": pub_dt.strftime("%Y-%m-%d %H:%M") if pub_dt else "",
                "query": query,
                "description": desc,
                "content": "",
                "score": score,
            })
            if len(articles) >= max_items:
                break
    except Exception as e:
        articles.append({
            "region": region, "source_type": "Bing RSS", "source": "오류", "title": f"RSS 검색 실패: {e}",
            "link": "", "published": "", "query": query, "description": "", "content": "", "score": 0,
        })
    return articles


def make_driver():
    if not SELENIUM_AVAILABLE:
        raise RuntimeError("Selenium 또는 webdriver-manager가 설치되어 있지 않습니다.")
    chrome_options = Options()
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--window-size=1920,1080")
    chrome_options.add_argument(f"user-agent={REQUEST_HEADERS['User-Agent']}")
    return webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)


@st.cache_data(ttl=1800, show_spinner=False)
def crawl_infomax_korea_articles(target_yyyymmdd: str, max_items: int = 5) -> List[Dict[str, str]]:
    """국내 증시는 인포맥스가 잡히면 우선 반영. 실패해도 전체 뉴스 수집은 Bing RSS로 계속 진행."""
    if not SELENIUM_AVAILABLE:
        return []
    target_date_dot = f"{target_yyyymmdd[:4]}.{target_yyyymmdd[4:6]}.{target_yyyymmdd[6:]}"
    search_queries = [
        "증시-마감 코스피 코스닥",
        "코스피 마감 코스닥",
        "국내증시 마감",
        "최정우 기자 증시-마감",
        "최진우 기자 코스피 마감",
    ]
    driver = None
    found = []
    try:
        driver = make_driver()
        wait = WebDriverWait(driver, 18)
        for query in search_queries:
            if len(found) >= max_items:
                break
            driver.get(INFOMAX_BASE_URL)
            time.sleep(2.0)
            try:
                search_input = wait.until(EC.element_to_be_clickable((By.NAME, "sc_word")))
                search_input.clear()
                for ch in query:
                    search_input.send_keys(ch)
                    time.sleep(0.03 + random.uniform(0, 0.03))
                search_input.send_keys(Keys.ENTER)
                time.sleep(3.0)
                items = driver.find_elements(By.CSS_SELECTOR, "ul.type2 > li, .list-block, .article-list li")
                for item in items:
                    full_text = item.text.strip()
                    if target_date_dot not in full_text:
                        continue
                    if not any(k in full_text for k in ["증시-마감", "코스피", "코스닥", "국내증시", "마감"]):
                        continue
                    links = item.find_elements(By.TAG_NAME, "a")
                    title, link = "", ""
                    for tag in links:
                        txt = (tag.text or tag.get_attribute("innerText") or tag.get_attribute("textContent") or "").strip()
                        href = tag.get_attribute("href")
                        if txt and href and len(txt) >= 5:
                            title, link = txt, href
                            break
                    if not title or not link:
                        continue
                    norm = normalize_url(link)
                    if any(d["link"] == norm for d in found):
                        continue
                    found.append({
                        "region": "한국", "source_type": "Infomax Selenium", "source": "연합인포맥스",
                        "title": title, "link": norm, "published": target_date_dot, "query": query,
                        "description": full_text[:500], "content": "", "score": 4,
                    })
                    if len(found) >= max_items:
                        break
            except Exception:
                continue
    except Exception:
        return found
    finally:
        if driver:
            driver.quit()
    return found


@st.cache_data(ttl=1800, show_spinner=False)
def crawl_infomax_region_articles(region: str, target_yyyymmdd: str, max_items: int = 4) -> List[Dict[str, str]]:
    """
    채권 대시보드의 인포맥스 검색 방식처럼 sc_word 검색창에 지역별 시황 검색어를 넣어
    기준일자 기사 후보를 수집합니다. RSS가 비어도 인포맥스 후보가 잡히도록 보조합니다.
    """
    if not SELENIUM_AVAILABLE:
        return []

    cfg = REGION_CONFIG.get(region, {})
    if not cfg:
        return []

    target_date_dot = f"{target_yyyymmdd[:4]}.{target_yyyymmdd[4:6]}.{target_yyyymmdd[6:]}"
    keywords = cfg.get("must_keywords", [])
    search_queries = cfg.get("queries", [])[:4]

    driver = None
    found: List[Dict[str, str]] = []
    try:
        driver = make_driver()
        wait = WebDriverWait(driver, 18)
        for query in search_queries:
            if len(found) >= max_items:
                break
            driver.get(INFOMAX_BASE_URL)
            time.sleep(2.0)
            try:
                search_input = wait.until(EC.element_to_be_clickable((By.NAME, "sc_word")))
                search_input.clear()
                for ch in query:
                    search_input.send_keys(ch)
                    time.sleep(0.03 + random.uniform(0, 0.03))
                search_input.send_keys(Keys.ENTER)
                time.sleep(3.2)

                items = driver.find_elements(By.CSS_SELECTOR, "ul.type2 > li, .list-block, .article-list li")
                for item in items:
                    full_text = clean_html_text(item.text)
                    if target_date_dot not in full_text:
                        continue
                    if keyword_score(full_text, keywords) <= 0:
                        continue

                    title, link = "", ""
                    for tag in item.find_elements(By.TAG_NAME, "a"):
                        txt = clean_html_text(
                            tag.text
                            or tag.get_attribute("innerText")
                            or tag.get_attribute("textContent")
                            or ""
                        )
                        href = tag.get_attribute("href")
                        if txt and href and len(txt) >= 5:
                            title, link = txt, href
                            break

                    if not title or not link:
                        continue
                    norm = normalize_url(link)
                    if any(d["link"] == norm for d in found):
                        continue

                    found.append({
                        "region": region,
                        "source_type": "Infomax Selenium",
                        "source": "연합인포맥스",
                        "title": title,
                        "link": norm,
                        "published": target_date_dot,
                        "query": query,
                        "description": full_text[:500],
                        "content": "",
                        "score": 5,
                    })
                    if len(found) >= max_items:
                        break
            except Exception:
                continue
    except Exception:
        return found
    finally:
        if driver:
            driver.quit()
    return found


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_article_text(url: str) -> str:
    if not url:
        return ""
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=15)
        resp.raise_for_status()
        raw = resp.text
        if BS4_AVAILABLE:
            soup = BeautifulSoup(raw, "html.parser")
            for bad in soup(["script", "style", "noscript", "iframe"]):
                bad.decompose()
            selectors = [
                "#article-view-content-div", "article", ".article_body", ".article-body", ".newsct_article", "#dic_area", ".view_cont", ".content",
            ]
            parts = []
            for sel in selectors:
                node = soup.select_one(sel)
                if node:
                    parts = [p.get_text(" ", strip=True) for p in node.find_all(["p", "div"]) if len(p.get_text(" ", strip=True)) >= 30]
                    if not parts:
                        parts = [node.get_text(" ", strip=True)]
                    break
            if not parts:
                parts = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(" ", strip=True)) >= 35]
            text = " ".join(parts)
        else:
            text = clean_html_text(raw)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:3500]
    except Exception:
        return ""


def dedupe_articles(articles: List[Dict[str, str]]) -> List[Dict[str, str]]:
    seen = set()
    out = []
    for a in articles:
        if not a.get("link") and a.get("source") == "오류":
            continue
        key = a.get("link") or a.get("title", "")
        key = normalize_url(key).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(a)
    return out


@st.cache_data(ttl=1800, show_spinner=True)
def collect_cross_checked_news(target_yyyymmdd: str, max_per_region: int = 6, use_infomax: bool = True, fetch_full_text: bool = True) -> Dict[str, List[Dict[str, str]]]:
    date_terms = make_date_terms(target_yyyymmdd)
    result: Dict[str, List[Dict[str, str]]] = {region: [] for region in REGION_ORDER}

    if use_infomax:
        # 한국은 기존 주식 시황 기자/제목 검색을 우선 사용합니다.
        result["한국"].extend(crawl_infomax_korea_articles(target_yyyymmdd, max_items=max(3, max_per_region // 2)))
        # 미국·중국·일본은 인포맥스 내 지역별 마감시황 검색어를 보조로 사용합니다.
        for infomax_region in ["미국", "중국", "일본"]:
            result[infomax_region].extend(
                crawl_infomax_region_articles(
                    infomax_region,
                    target_yyyymmdd,
                    max_items=max(2, max_per_region // 2),
                )
            )

    for region, cfg in REGION_CONFIG.items():
        candidates = []
        for base_query in cfg["queries"]:
            # 날짜를 붙인 검색과 날짜 없는 검색을 함께 사용. RSS가 날짜 필터링을 완벽히 지원하지 않기 때문.
            search_queries = [f"{base_query} {date_terms[0]}", f"{base_query} {date_terms[3]}", base_query]
            for q in search_queries:
                day_window = 2 if region in ["미국", "중국", "일본"] else 1
                candidates.extend(search_bing_news_rss(q, target_yyyymmdd, region, day_window=day_window, max_items=5))
        candidates = dedupe_articles(candidates)
        candidates = sorted(candidates, key=lambda x: (x.get("score", 0), len(x.get("description", ""))), reverse=True)
        result[region].extend(candidates)
        result[region] = dedupe_articles(result[region])[:max_per_region]

    if fetch_full_text:
        for region in result:
            for i, article in enumerate(result[region]):
                if not article.get("content"):
                    content = fetch_article_text(article.get("link", ""))
                    if content:
                        article["content"] = content
                # 본문 추출 실패 시 RSS 설명이라도 넣어 Gemini 입력이 비지 않도록 처리
                if not article.get("content"):
                    article["content"] = article.get("description", "")
                result[region][i] = article

    return result


def news_dict_to_df(news_by_region: Dict[str, List[Dict[str, str]]]) -> pd.DataFrame:
    rows = []
    for region, articles in news_by_region.items():
        for a in articles:
            rows.append({
                "지역": region,
                "출처구분": a.get("source_type", ""),
                "매체": a.get("source", ""),
                "발행시각": a.get("published", ""),
                "제목": a.get("title", ""),
                "검색어": a.get("query", ""),
                "링크": a.get("link", ""),
                "설명": a.get("description", ""),
                "본문일부": a.get("content", "")[:900],
                "점수": a.get("score", 0),
            })
    return pd.DataFrame(rows)


def split_sentences_korean(text: str) -> List[str]:
    text = re.sub(r"\s+", " ", str(text)).strip()
    if not text:
        return []
    sentences = re.split(r"(?<=[.!?])\s+|(?<=다\.)\s+|(?<=음\.)\s+|(?<=함\.)\s+|(?<=중\.)\s+", text)
    return [s.strip() for s in sentences if len(s.strip()) >= 18]


def extract_keywords_for_crosscheck(texts: List[str], top_n: int = 8) -> List[Tuple[str, int]]:
    stopwords = set("증시 시장 주식 미국 중국 한국 마감 상승 하락 기록 이날 기사 관련 가운데 것으로 대한 통해 경우 등 및 이 는 가 을 를 에 의 와 과 도 은 는".split())
    tokens = []
    for text in texts:
        for tok in re.findall(r"[가-힣A-Za-z0-9&+.]{2,}", text):
            t = tok.strip()
            if t in stopwords:
                continue
            if len(t) < 2:
                continue
            tokens.append(t)
    if not tokens:
        return []
    s = pd.Series(tokens).value_counts().head(top_n)
    return list(zip(s.index.tolist(), s.values.tolist()))


def make_local_news_summary(news_by_region: Dict[str, List[Dict[str, str]]], target_yyyymmdd: str) -> str:
    dt_fmt = f"{target_yyyymmdd[:4]}-{target_yyyymmdd[4:6]}-{target_yyyymmdd[6:]}"
    lines = [f"### 뉴스 기반 글로벌 증시 요약({dt_fmt})", ""]
    for region in REGION_ORDER:
        articles = news_by_region.get(region, [])
        if not articles:
            lines.append(f"#### {region}")
            lines.append("- 기준일자 주변의 관련 뉴스 후보를 수집하지 못함.")
            lines.append("")
            continue
        texts = [f"{a.get('title','')} {a.get('description','')} {a.get('content','')[:500]}" for a in articles]
        keywords = extract_keywords_for_crosscheck(texts, top_n=6)
        keyword_txt = ", ".join([f"{k}({v})" for k, v in keywords]) if keywords else "키워드 부족"
        lines.append(f"#### {region}")
        lines.append(f"- 기사 후보 {len(articles)}건을 수집함. 반복 키워드는 {keyword_txt} 중심임.")
        for a in articles[:3]:
            preview = clean_html_text(a.get("description") or a.get("content", ""))[:150]
            title = a.get("title", "제목 없음")
            lines.append(f"- {title}: {preview}")
        lines.append("")
    return "\n".join(lines).strip()


# ============================================================
# 6. Gemini 요약: 재시도 + 실패 시 로컬 요약
# ============================================================

def is_retryable_gemini_error(error: Exception) -> bool:
    msg = str(error).lower()
    retry_keywords = ["503", "unavailable", "overloaded", "high demand", "429", "resource_exhausted", "timeout", "deadline", "temporarily"]
    return any(k in msg for k in retry_keywords)


def generate_gemini_with_retry(prompt: str, api_key: str, model_name: str, max_retries: int = 3) -> Tuple[bool, str, str]:
    if not api_key.strip():
        return False, "", "Gemini API Key가 코드에 입력되어 있지 않습니다."
    if not GEMINI_AVAILABLE:
        return False, "", "google-genai 패키지를 불러오지 못했습니다. `pip install -U google-genai` 후 다시 실행하세요."

    candidate_models = []
    for m in [model_name, "gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"]:
        if m and m not in candidate_models:
            candidate_models.append(m)

    try:
        client = genai.Client(api_key=api_key.strip())
        config = types.GenerateContentConfig(
            system_instruction=(
                "당신은 글로벌 주식시장 전략 애널리스트입니다. 제공된 데이터와 뉴스 내용만 사용하고, "
                "확인되지 않은 사실은 확인 불가로 표시합니다. 문체는 '~임', '~중', '~하였음' 중심으로 작성합니다."
            ),
            temperature=0.15,
        )
        last_error = None
        for model in candidate_models:
            for attempt in range(1, max_retries + 1):
                try:
                    response = client.models.generate_content(model=model, contents=prompt, config=config)
                    text = (getattr(response, "text", "") or "").strip()
                    if text:
                        return True, model, text
                    raise RuntimeError("Gemini 응답이 비어 있습니다.")
                except Exception as e:
                    last_error = e
                    if not is_retryable_gemini_error(e):
                        break
                    if attempt < max_retries:
                        time.sleep(min(30, 2 ** attempt + random.uniform(0, 1.5)))
        return False, "", f"Gemini 호출 실패: {last_error}"
    except Exception as e:
        return False, "", f"Gemini 초기화 실패: {e}"


def build_integrated_prompt(data: Dict[str, object]) -> str:
    bas_dd = data["bas_dd"]
    bas_dd_fmt = f"{bas_dd[:4]}-{bas_dd[4:6]}-{bas_dd[6:]}"
    news_df = data.get("news_df", pd.DataFrame())
    global_index_df = data.get("global_index_df", pd.DataFrame())
    kospi_view = data["kospi_view"]
    kosdaq_view = data["kosdaq_view"]

    return f"""
당신은 리서치센터 글로벌 주식시장 전략 애널리스트입니다.
아래 데이터만 사용하여 기준일자 {bas_dd_fmt}의 한국, 미국, 중국, 일본 증시를 요약하세요.

중요 원칙:
- 제공된 KRX 데이터, 글로벌 지수 데이터, 뉴스 후보 외의 사실은 단정하지 마세요.
- 뉴스는 검색 기반 후보이므로, 복수 기사에서 반복 확인되는 내용과 단일 기사 주장으로 보이는 내용을 구분하세요.
- 기사 수집이 부족한 지역은 '뉴스 후보 부족으로 확인 제한'이라고 표시하세요.
- 수급 데이터가 제공되지 않은 경우 투자자별 수급은 확인 불가라고 명시하세요.
- 문체는 '~임', '~중', '~하였음' 중심의 리서치센터 데일리 시황 톤으로 작성하세요.

[국내시장 KRX 요약]
{safe_table_text(data["market_overview_df"], 10)}

[주요 KOSPI 지수]
{safe_table_text(data["main_kospi_indices"], 15)}

[주요 KOSDAQ 지수]
{safe_table_text(data["main_kosdaq_indices"], 15)}

[KOSPI 기여도 상위]
{safe_table_text(top_contributors(kospi_view, 8), 8)}

[KOSPI 기여도 하위]
{safe_table_text(bottom_contributors(kospi_view, 8), 8)}

[KOSDAQ 기여도 상위]
{safe_table_text(top_contributors(kosdaq_view, 8), 8)}

[KOSDAQ 기여도 하위]
{safe_table_text(bottom_contributors(kosdaq_view, 8), 8)}

[글로벌 지수 데이터]
{safe_table_text(global_index_df, 20)}

[한국/미국/중국/일본 뉴스 후보]
{safe_table_text(news_df[["지역", "발행시각", "제목", "설명", "본문일부", "링크"]] if not news_df.empty else news_df, 30)}

작성 형식:
### 1. 글로벌 한 줄 총평
- 한국/미국/중국/일본을 묶어 한 문장으로 작성

### 2. 한국 증시
- KOSPI/KOSDAQ 지수, 시장 폭, 기여도 상하위 종목, 뉴스 이슈를 연결

### 3. 미국 증시
- 글로벌 지수 데이터와 뉴스 후보를 연결
- 지수 데이터가 없으면 뉴스 기반으로만 제한적으로 정리

### 4. 중국 증시
- 중국 본토/홍콩 관련 지수 데이터와 뉴스 후보를 연결
- 지수 데이터가 없으면 뉴스 기반으로만 제한적으로 정리

### 5. 일본 증시
- 일본 닛케이/TOPIX 관련 지수 데이터와 뉴스 후보를 연결
- 지수 데이터가 없으면 뉴스 기반으로만 제한적으로 정리

### 6. 교차검증 포인트
- 복수 기사에서 반복되는 요인과 단일 기사 수준의 요인을 구분

### 7. 다음 거래일 체크포인트
- 확인해야 할 데이터 포인트 4~6개 제시
""".strip()


def make_rule_based_summary(data: Dict[str, object]) -> str:
    bas_dd = data["bas_dd"]
    bas_dd_fmt = f"{bas_dd[:4]}-{bas_dd[4:6]}-{bas_dd[6:]}"
    overview = data["market_overview_df"].copy()
    kospi_row = overview[overview["구분"] == "KOSPI"].iloc[0] if not overview[overview["구분"] == "KOSPI"].empty else None
    kosdaq_row = overview[overview["구분"] == "KOSDAQ"].iloc[0] if not overview[overview["구분"] == "KOSDAQ"].empty else None
    news_summary = make_local_news_summary(data.get("news_by_region", {}), bas_dd)

    lines = [f"### 데이터 기반 기본 브리핑({bas_dd_fmt})", ""]
    if kospi_row is not None:
        lines.append(f"- KOSPI 시장은 상승 {int(kospi_row['상승']):,}개, 하락 {int(kospi_row['하락']):,}개, 상승비율 {kospi_row['상승비율']:.1f}%, 평균등락률 {kospi_row['평균등락률']:.2f}%를 기록함.")
    if kosdaq_row is not None:
        lines.append(f"- KOSDAQ 시장은 상승 {int(kosdaq_row['상승']):,}개, 하락 {int(kosdaq_row['하락']):,}개, 상승비율 {kosdaq_row['상승비율']:.1f}%, 평균등락률 {kosdaq_row['평균등락률']:.2f}%를 기록함.")
    kt = top_contributors(data["kospi_view"], 5)
    kb = bottom_contributors(data["kospi_view"], 5)
    if not kt.empty:
        lines.append("- KOSPI 기여도 상위 종목은 " + ", ".join(kt["종목명"].astype(str).tolist()) + " 중심임.")
    if not kb.empty:
        lines.append("- KOSPI 기여도 하위 종목은 " + ", ".join(kb["종목명"].astype(str).tolist()) + " 중심임.")
    lines.append("")
    lines.append(news_summary)
    return "\n".join(lines)


# ============================================================
# 7. 전체 데이터 로딩 및 엑셀
# ============================================================

@st.cache_data(ttl=600, show_spinner=False)
def load_dashboard_data(
    auth_key: str,
    date_mode: str,
    manual_bas_dd: str,
    include_news: bool,
    max_news_per_region: int,
    use_infomax: bool,
    fetch_full_text: bool,
    include_global_index: bool,
) -> Dict[str, object]:
    if date_mode == "최근 영업일 자동":
        bas_dd = get_latest_available_date(auth_key=auth_key, max_back_days=20)
    else:
        bas_dd = manual_bas_dd

    df_kospi = get_krx_data("/sto/stk_bydd_trd", bas_dd, auth_key)
    df_kosdaq = get_krx_data("/sto/ksq_bydd_trd", bas_dd, auth_key)
    df_kospi_index = get_krx_data("/idx/kospi_dd_trd", bas_dd, auth_key)
    df_kosdaq_index = get_krx_data("/idx/kosdaq_dd_trd", bas_dd, auth_key)

    kospi_view = make_stock_view(df_kospi)
    kosdaq_view = make_stock_view(df_kosdaq)
    kospi_index_view = make_index_view(df_kospi_index)
    kosdaq_index_view = make_index_view(df_kosdaq_index)

    market_overview_df = pd.concat([market_overview(kospi_view, "KOSPI"), market_overview(kosdaq_view, "KOSDAQ")], ignore_index=True)
    main_kospi_indices = filter_main_indices(kospi_index_view, ["코스피", "코스피 200", "KRX 300"])
    main_kosdaq_indices = filter_main_indices(kosdaq_index_view, ["코스닥", "코스닥 150"])

    if include_news:
        news_by_region = collect_cross_checked_news(bas_dd, max_per_region=max_news_per_region, use_infomax=use_infomax, fetch_full_text=fetch_full_text)
        news_df = news_dict_to_df(news_by_region)
    else:
        news_by_region = {region: [] for region in REGION_ORDER}
        news_df = pd.DataFrame()

    global_index_df = get_global_index_data(bas_dd, enabled=include_global_index)

    return {
        "bas_dd": bas_dd,
        "df_kospi": df_kospi,
        "df_kosdaq": df_kosdaq,
        "df_kospi_index": df_kospi_index,
        "df_kosdaq_index": df_kosdaq_index,
        "kospi_view": kospi_view,
        "kosdaq_view": kosdaq_view,
        "kospi_index_view": kospi_index_view,
        "kosdaq_index_view": kosdaq_index_view,
        "market_overview_df": market_overview_df,
        "main_kospi_indices": main_kospi_indices,
        "main_kosdaq_indices": main_kosdaq_indices,
        "news_by_region": news_by_region,
        "news_df": news_df,
        "global_index_df": global_index_df,
    }


def make_excel_bytes(data: Dict[str, object], ai_summary: str) -> bytes:
    output = BytesIO()
    bas_dd = data["bas_dd"]
    ai_df = pd.DataFrame([{"기준일자": bas_dd, "브리핑": ai_summary}])
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        ai_df.to_excel(writer, sheet_name="브리핑", index=False)
        data["market_overview_df"].round(3).to_excel(writer, sheet_name="국내시장요약", index=False)
        data["global_index_df"].round(3).to_excel(writer, sheet_name="글로벌지수", index=False)
        data["news_df"].to_excel(writer, sheet_name="뉴스후보", index=False)
        data["main_kospi_indices"].round(3).to_excel(writer, sheet_name="주요KOSPI지수", index=False)
        data["main_kosdaq_indices"].round(3).to_excel(writer, sheet_name="주요KOSDAQ지수", index=False)
        data["kospi_view"].round(3).to_excel(writer, sheet_name="KOSPI종목", index=False)
        data["kosdaq_view"].round(3).to_excel(writer, sheet_name="KOSDAQ종목", index=False)
        top_contributors(data["kospi_view"], 30).round(3).to_excel(writer, sheet_name="KOSPI기여상위", index=False)
        bottom_contributors(data["kospi_view"], 30).round(3).to_excel(writer, sheet_name="KOSPI기여하위", index=False)
        workbook = writer.book
        wrap_fmt = workbook.add_format({"text_wrap": True, "valign": "top"})
        for sheet_name in ["브리핑", "뉴스후보"]:
            if sheet_name in writer.sheets:
                ws = writer.sheets[sheet_name]
                ws.set_column(0, 0, 14)
                ws.set_column(1, 10, 55, wrap_fmt)
    return output.getvalue()


# ============================================================
# 8. UI 표시 함수
# ============================================================

def show_run_command_box() -> None:
    file_name = Path(__file__).name if "__file__" in globals() else "krx_dashboard_gemini_upgrade_stock_news_fixed.py"
    cwd = Path.cwd()
    st.sidebar.divider()
    st.sidebar.subheader("실행 명령어")
    st.sidebar.code(f'cd "{cwd}"\nstreamlit run {file_name}', language="powershell")


def display_index_metric(index_view: pd.DataFrame, primary_name: str, fallback_row: Optional[pd.Series] = None):
    row = get_primary_index_row(index_view, primary_name)
    if row is not None:
        close = row.get("종가", pd.NA)
        change = row.get("전일대비", pd.NA)
        ret = row.get("등락률", pd.NA)
        value = fmt_num(close, 2)
        delta = f"{fmt_num(change, 2)} / {fmt_pct(ret, 2)}"
        delta_val = ret
    elif fallback_row is not None:
        value = "KRX 지수 없음"
        delta = f"평균등락률 {fmt_pct(fallback_row.get('평균등락률', pd.NA), 2)}"
        delta_val = fallback_row.get("평균등락률", pd.NA)
    else:
        value, delta, delta_val = "-", "데이터 없음", pd.NA
    metric_card(primary_name, value, delta, delta_val)


def show_market_metric_cards(data: Dict[str, object]) -> None:
    overview = data["market_overview_df"]
    kospi_overview = overview[overview["구분"] == "KOSPI"]
    kosdaq_overview = overview[overview["구분"] == "KOSDAQ"]
    kospi_row = kospi_overview.iloc[0] if not kospi_overview.empty else None
    kosdaq_row = kosdaq_overview.iloc[0] if not kosdaq_overview.empty else None

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        display_index_metric(data["kospi_index_view"], "코스피", kospi_row)
    with c2:
        display_index_metric(data["kosdaq_index_view"], "코스닥", kosdaq_row)
    with c3:
        if kospi_row is not None:
            metric_card("KOSPI 시장 폭", f"{int(kospi_row['상승']):,}↑ / {int(kospi_row['하락']):,}↓", f"상승비율 {kospi_row['상승비율']:.1f}%", kospi_row["상승비율"] - 50)
    with c4:
        if kosdaq_row is not None:
            metric_card("KOSDAQ 시장 폭", f"{int(kosdaq_row['상승']):,}↑ / {int(kosdaq_row['하락']):,}↓", f"상승비율 {kosdaq_row['상승비율']:.1f}%", kosdaq_row["상승비율"] - 50)

    c5, c6, c7, c8 = st.columns(4)
    with c5:
        if kospi_row is not None:
            metric_card("KOSPI 거래대금", f"{kospi_row['거래대금_조원']:.2f}조원", f"시총증감 {kospi_row['시총증감_조원']:+.2f}조원", kospi_row["시총증감_조원"])
    with c6:
        if kosdaq_row is not None:
            metric_card("KOSDAQ 거래대금", f"{kosdaq_row['거래대금_조원']:.2f}조원", f"시총증감 {kosdaq_row['시총증감_조원']:+.2f}조원", kosdaq_row["시총증감_조원"])
    with c7:
        news_count = len(data.get("news_df", pd.DataFrame()))
        metric_card("뉴스 후보", f"{news_count:,}건", "한국·미국·중국·일본 합산", news_count)
    with c8:
        gi = data.get("global_index_df", pd.DataFrame())
        metric_card("글로벌 지수", f"{len(gi):,}개", "yfinance 기준" if not gi.empty else "데이터 없음", len(gi) if not gi.empty else pd.NA)


def display_top_table(df: pd.DataFrame, sort_col: str, ascending: bool, n: int) -> pd.DataFrame:
    if df.empty:
        st.info("데이터 없음")
        return pd.DataFrame()
    if sort_col not in df.columns:
        st.warning(f"{sort_col} 컬럼이 없습니다.")
        return pd.DataFrame()
    out = df.sort_values(sort_col, ascending=ascending).head(n).copy()
    st.dataframe(out.round(3), use_container_width=True, hide_index=True)
    return out


# ============================================================
# 9. Streamlit 앱 본문
# ============================================================

inject_custom_css()

with st.sidebar:
    st.header("⚙️ 설정")

    auth_key = KRX_AUTH_KEY_IN_CODE.strip()
    gemini_key = GEMINI_API_KEY_IN_CODE.strip()

    if auth_key:
        st.success("KRX API Key: 코드 내 사용")
    else:
        st.error("KRX API Key가 비어 있음")

    if gemini_key:
        st.success("Gemini API Key: 코드 내 사용")
    else:
        st.warning("Gemini API Key가 비어 있음")

    date_mode = st.radio("기준일자 선택", ["최근 영업일 자동", "직접 입력"], index=0)
    manual_date = st.date_input("직접 입력 기준일자", value=datetime.today(), disabled=(date_mode == "최근 영업일 자동"))
    manual_bas_dd = manual_date.strftime("%Y%m%d")

    top_n = st.slider("상위 종목 표시 개수", min_value=5, max_value=50, value=15, step=5)
    include_news = st.checkbox("한국·미국·중국·일본 뉴스 교차검증", value=True)
    use_infomax = st.checkbox("국내 뉴스에 인포맥스 Selenium 보조 사용", value=True, disabled=not include_news)
    fetch_full_text = st.checkbox("기사 본문 일부 추출", value=True, disabled=not include_news)
    max_news_per_region = st.slider("지역별 뉴스 후보 수", min_value=3, max_value=12, value=6, step=1, disabled=not include_news)
    include_global_index = st.checkbox("미국·중국·일본 주요 지수 데이터 병합(yfinance)", value=True)
    include_gemini = st.checkbox("Gemini 통합 브리핑 생성", value=True)

    st.caption("API 키는 기존 코드 내부 값을 그대로 사용합니다. 뉴스는 RSS/웹페이지 구조 변화에 따라 누락될 수 있어 후보와 링크를 함께 표시합니다.")
    refresh = st.button("데이터 새로고침", type="primary", use_container_width=True)
    if refresh:
        st.cache_data.clear()
        st.rerun()

show_run_command_box()

if not auth_key.strip():
    st.error("코드 상단의 KRX_AUTH_KEY_IN_CODE 값이 비어 있습니다.")
    st.stop()

with st.spinner("KRX 데이터, 글로벌 지수, 한국·미국·중국·일본 뉴스 후보를 수집 중입니다..."):
    try:
        data = load_dashboard_data(
            auth_key=auth_key.strip(),
            date_mode=date_mode,
            manual_bas_dd=manual_bas_dd,
            include_news=include_news,
            max_news_per_region=max_news_per_region,
            use_infomax=use_infomax,
            fetch_full_text=fetch_full_text,
            include_global_index=include_global_index,
        )
    except Exception as e:
        st.error("데이터 수집 중 오류가 발생했습니다.")
        st.exception(e)
        st.stop()

bas_dd = data["bas_dd"]
bas_dd_fmt = f"{bas_dd[:4]}-{bas_dd[4:6]}-{bas_dd[6:]}"
header_box(bas_dd_fmt, include_news, include_gemini)
show_market_metric_cards(data)
st.divider()

# Gemini 또는 로컬 브리핑 생성
default_summary = make_rule_based_summary(data)
ai_summary = default_summary
ai_success = False
used_model = ""

if include_gemini:
    prompt = build_integrated_prompt(data)
    with st.spinner("Gemini가 KRX 데이터와 한국·미국·중국·일본 뉴스 후보를 통합해 브리핑을 생성 중입니다..."):
        ai_success, used_model, ai_text = generate_gemini_with_retry(prompt=prompt, api_key=gemini_key, model_name=GEMINI_MODEL_NAME)
    if ai_success:
        ai_summary = ai_text
    else:
        ai_summary = default_summary + "\n\n---\n" + f"**Gemini 브리핑 생성 실패:** {ai_text}"

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(["통합 브리핑", "국내시장", "글로벌 뉴스", "지수·기여도", "상위 종목", "원자료·다운로드"])

with tab1:
    st.markdown("## 🤖 통합 시황 브리핑")
    if include_gemini and ai_success:
        st.success(f"Gemini 브리핑 생성 완료: {used_model}")
    elif include_gemini and not ai_success:
        st.warning("Gemini 호출이 실패하여 로컬 규칙 기반 브리핑을 표시합니다.")
    else:
        st.info("Gemini 옵션이 꺼져 있어 로컬 규칙 기반 브리핑을 표시합니다.")
    st.markdown('<div class="ai-box">', unsafe_allow_html=True)
    st.markdown(ai_summary)
    st.markdown('</div>', unsafe_allow_html=True)
    st.markdown('<div class="warning-box">뉴스 검색 결과는 수집 후보입니다. 실제 리포트 반영 전 원문 링크와 발행시각을 확인하세요.</div>', unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("### 국내시장 요약")
        st.dataframe(data["market_overview_df"].round(3), use_container_width=True, hide_index=True)
    with col2:
        st.markdown("### 글로벌 지수")
        if data["global_index_df"].empty:
            st.info("글로벌 지수 데이터 없음. yfinance 설치 여부 또는 네트워크를 확인하세요.")
        else:
            st.dataframe(data["global_index_df"].round(3), use_container_width=True, hide_index=True)

with tab2:
    st.markdown("## 📌 국내시장 요약")
    st.dataframe(data["market_overview_df"].round(3), use_container_width=True, hide_index=True)
    c1, c2 = st.columns(2)
    with c1:
        breadth = data["market_overview_df"][["구분", "상승", "하락", "보합"]].copy()
        if PLOTLY_AVAILABLE:
            melted = breadth.melt(id_vars="구분", var_name="분류", value_name="종목 수")
            fig = px.bar(melted, x="구분", y="종목 수", color="분류", barmode="group", title="상승·하락·보합 종목 수")
            fig.update_layout(height=380, margin=dict(l=10, r=20, t=55, b=10))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.bar_chart(breadth.set_index("구분"))
    with c2:
        render_bar_chart(data["market_overview_df"], "구분", "평균등락률", "시장별 평균등락률", orientation="v", height=380)
    c3, c4 = st.columns(2)
    with c3:
        render_bar_chart(data["market_overview_df"], "구분", "거래대금_조원", "시장별 거래대금", orientation="v", height=360)
    with c4:
        render_bar_chart(data["market_overview_df"], "구분", "시총증감_조원", "시장별 시가총액 증감", orientation="v", height=360)

with tab3:
    st.markdown("## 📰 한국·미국·중국·일본 뉴스 교차검증")
    news_df = data["news_df"]
    if news_df.empty:
        st.warning("뉴스 후보가 없습니다. 검색 옵션을 켜거나 기준일자를 조정하세요.")
    else:
        for region in REGION_ORDER:
            st.markdown(f"### {region}")
            sub = news_df[news_df["지역"] == region].copy()
            if sub.empty:
                st.info(f"{region} 뉴스 후보 없음")
                continue
            st.dataframe(sub[["출처구분", "발행시각", "제목", "검색어", "링크", "설명"]], use_container_width=True, hide_index=True)
            with st.expander(f"{region} 기사 본문 일부 보기"):
                for _, row in sub.iterrows():
                    st.markdown(f"**{row['제목']}**")
                    if row.get("링크"):
                        st.markdown(f"[원문 보기]({row['링크']})")
                    st.write(row.get("본문일부", ""))
                    st.divider()
        st.markdown("### 전체 뉴스 후보")
        st.dataframe(news_df, use_container_width=True, hide_index=True)

with tab4:
    st.markdown("## 📈 주요 지수 및 지수 기여도")
    idx_col1, idx_col2 = st.columns(2)
    with idx_col1:
        st.markdown("### KOSPI 계열")
        if data["main_kospi_indices"].empty:
            st.info("주요 KOSPI 지수 데이터 없음")
        else:
            st.dataframe(data["main_kospi_indices"].round(3), use_container_width=True, hide_index=True)
            render_bar_chart(data["main_kospi_indices"], "지수명", "등락률", "KOSPI 계열 등락률", height=420)
    with idx_col2:
        st.markdown("### KOSDAQ 계열")
        if data["main_kosdaq_indices"].empty:
            st.info("주요 KOSDAQ 지수 데이터 없음")
        else:
            st.dataframe(data["main_kosdaq_indices"].round(3), use_container_width=True, hide_index=True)
            render_bar_chart(data["main_kosdaq_indices"], "지수명", "등락률", "KOSDAQ 계열 등락률", height=420)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("### KOSPI 기여도 상위")
        out = top_contributors(data["kospi_view"], top_n)
        st.dataframe(out.round(3), use_container_width=True, hide_index=True)
        render_bar_chart(out, "종목명", "지수기여도_bp", "KOSPI 기여도 상위", height=420)
    with c2:
        st.markdown("### KOSPI 기여도 하위")
        out = bottom_contributors(data["kospi_view"], top_n)
        st.dataframe(out.round(3), use_container_width=True, hide_index=True)
        render_bar_chart(out, "종목명", "지수기여도_bp", "KOSPI 기여도 하위", height=420)

with tab5:
    st.markdown("## 🏆 상위 종목")
    market_choice = st.selectbox("시장 선택", ["KOSPI", "KOSDAQ"], index=0)
    selected_df = data["kospi_view"] if market_choice == "KOSPI" else data["kosdaq_view"]
    subtab1, subtab2, subtab3, subtab4, subtab5 = st.tabs(["상승률 상위", "하락률 상위", "거래대금 상위", "시가총액 상위", "기여도 상위/하위"])
    with subtab1:
        out = display_top_table(selected_df, "등락률", False, top_n)
        render_bar_chart(out, "종목명", "등락률", f"{market_choice} 상승률 상위", height=430)
    with subtab2:
        out = display_top_table(selected_df, "등락률", True, top_n)
        render_bar_chart(out, "종목명", "등락률", f"{market_choice} 하락률 상위", height=430)
    with subtab3:
        out = display_top_table(selected_df, "거래대금_억원", False, top_n)
        render_bar_chart(out, "종목명", "거래대금_억원", f"{market_choice} 거래대금 상위", height=430)
    with subtab4:
        out = display_top_table(selected_df, "시가총액_조원", False, top_n)
        render_bar_chart(out, "종목명", "시가총액_조원", f"{market_choice} 시가총액 상위", height=430)
    with subtab5:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("### 기여도 상위")
            out = top_contributors(selected_df, top_n)
            st.dataframe(out.round(3), use_container_width=True, hide_index=True)
            render_bar_chart(out, "종목명", "지수기여도_bp", f"{market_choice} 기여도 상위", height=430)
        with c2:
            st.markdown("### 기여도 하위")
            out = bottom_contributors(selected_df, top_n)
            st.dataframe(out.round(3), use_container_width=True, hide_index=True)
            render_bar_chart(out, "종목명", "지수기여도_bp", f"{market_choice} 기여도 하위", height=430)

with tab6:
    st.markdown("## 💾 원자료 및 엑셀 다운로드")
    raw_tab1, raw_tab2, raw_tab3, raw_tab4, raw_tab5 = st.tabs(["KOSPI 종목", "KOSDAQ 종목", "KOSPI 지수", "KOSDAQ 지수", "뉴스·글로벌"])
    with raw_tab1:
        st.dataframe(data["kospi_view"].round(3), use_container_width=True, hide_index=True)
    with raw_tab2:
        st.dataframe(data["kosdaq_view"].round(3), use_container_width=True, hide_index=True)
    with raw_tab3:
        st.dataframe(data["kospi_index_view"].round(3), use_container_width=True, hide_index=True)
    with raw_tab4:
        st.dataframe(data["kosdaq_index_view"].round(3), use_container_width=True, hide_index=True)
    with raw_tab5:
        st.markdown("### 글로벌 지수")
        st.dataframe(data["global_index_df"].round(3), use_container_width=True, hide_index=True)
        st.markdown("### 뉴스 후보")
        st.dataframe(data["news_df"], use_container_width=True, hide_index=True)

    excel_bytes = make_excel_bytes(data, ai_summary)
    st.download_button(
        label="엑셀 파일 다운로드",
        data=excel_bytes,
        file_name=f"krx_global_news_market_dashboard_{bas_dd}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )
