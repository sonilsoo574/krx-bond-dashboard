from __future__ import annotations

import base64
import importlib.util
import runpy
import sys
import traceback
from pathlib import Path
from typing import Iterable

import streamlit as st


# =========================================================
# 기본 경로 설정: app.py가 있는 폴더를 기준으로 모든 파일을 찾습니다.
# =========================================================
BASE_DIR = Path(__file__).resolve().parent
HERO_IMAGE_CANDIDATES = [
    BASE_DIR / "morning_brief_hero.png",
    BASE_DIR / "assets" / "morning_brief_hero.png",
]

# 같은 폴더에 둘 수 있는 실제 대시보드 파일명 후보입니다.
# 파일명이 다르면 여기에 후보를 하나 더 추가하면 됩니다.
STOCK_SCRIPT_CANDIDATES = [
    # 새로 수정한 주식 파트 파일을 최우선으로 실행합니다.
    # 같은 폴더에 기존 upgrade/stock.py가 있어도 update 파일을 먼저 잡습니다.
    "krx_dashboard_gemini_update.py",
    "krx_dashboard_gemini_update(1).py",
    # 아래는 update 파일이 없을 때만 사용하는 예비 후보입니다.
    "krx_dashboard_gemini_upgrade.py",
    "krx_dashboard_app_with_news.py",
    "krx_dashboard_app_with_news(1).py",
    "integrated_morning_brief_fixed.py",
]

BOND_SCRIPT_CANDIDATES = [
    "채권파트_대시보드.py",
    "채권파트_대시보드(2).py",
    "bond_market_dashboard.py",
    "bond_market_dashboard.cpython-312.pyc",
    "2_bond_brief.py",
    "2_bond_brief.cpython-312.pyc",
]


# =========================================================
# 유틸 함수
# =========================================================
def get_first_existing_path(candidates: Iterable[str | Path]) -> Path | None:
    """후보 파일명 중 BASE_DIR 기준으로 실제 존재하는 첫 번째 파일을 반환합니다."""
    for candidate in candidates:
        path = candidate if isinstance(candidate, Path) else BASE_DIR / candidate
        if path.exists() and path.is_file():
            return path
    return None


def get_image_data_uri(image_path: Path) -> str:
    encoded = base64.b64encode(image_path.read_bytes()).decode("utf-8")
    return f"data:image/png;base64,{encoded}"


def run_python_or_pyc(path: Path) -> None:
    """.py 또는 .pyc 파일을 현재 Streamlit 프로세스 안에서 실행합니다."""
    if str(BASE_DIR) not in sys.path:
        sys.path.insert(0, str(BASE_DIR))

    if path.suffix == ".pyc":
        module_name = f"_dashboard_{path.stem.replace('-', '_').replace('.', '_')}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"pyc 파일을 로드할 수 없습니다: {path.name}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return

    runpy.run_path(str(path), run_name="__main__")


def run_dashboard_script(candidates: list[str], label: str) -> None:
    """같은 폴더에서 대시보드 파일을 찾아 실행합니다."""
    target = get_first_existing_path(candidates)

    if target is None:
        st.error(f"{label} 대시보드 파일을 찾지 못했습니다.")
        st.markdown("아래 후보 파일 중 하나를 `app.py`와 같은 폴더에 넣어주세요.")
        st.code("\n".join(candidates), language="text")
        st.info(f"현재 검색 폴더: {BASE_DIR}")
        return

    st.caption(f"실행 파일: {target.name}")

    # app.py에서 이미 st.set_page_config()를 호출했기 때문에,
    # 불러오는 개별 대시보드 파일 안에 set_page_config가 또 있어도 오류가 나지 않도록 무시 처리합니다.
    original_set_page_config = st.set_page_config

    def _ignore_duplicate_page_config(*args, **kwargs):
        return None

    st.set_page_config = _ignore_duplicate_page_config
    try:
        run_python_or_pyc(target)
    except FileNotFoundError as exc:
        st.error(f"{label} 대시보드 실행 중 추가 파일을 찾지 못했습니다.")
        st.warning("대시보드에서 참조하는 CSV, 이미지, 보조 .py 파일도 app.py와 같은 폴더에 두었는지 확인해주세요.")
        st.exception(exc)
    except Exception as exc:
        st.error(f"{label} 대시보드 실행 중 오류가 발생했습니다.")
        st.exception(exc)
        with st.expander("오류 상세 traceback 보기"):
            st.code("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)), language="text")
    finally:
        st.set_page_config = original_set_page_config


# =========================================================
# Streamlit 기본 설정
# =========================================================
st.set_page_config(
    page_title="ilsoo & Woojin's Morning Brief",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp {
        background:
            radial-gradient(circle at top left, rgba(250, 204, 21, 0.16), transparent 25%),
            linear-gradient(180deg, #f8fbff 0%, #edf4fb 100%);
    }
    .block-container {
        max-width: 1450px;
        padding-top: 1rem;
        padding-bottom: 1.5rem;
    }
    [data-testid="stSidebarNav"] {
        display: none;
    }
    .landing-hero {
        position: relative;
        min-height: 78vh;
        border-radius: 32px;
        overflow: hidden;
        background-size: cover;
        background-position: center;
        box-shadow: 0 28px 60px rgba(8, 18, 37, 0.18);
    }
    .landing-copy {
        position: absolute;
        left: 4.2rem;
        bottom: 4rem;
        max-width: 42rem;
        color: #ffffff;
    }
    .landing-copy h1 {
        margin: 0 0 1rem 0;
        font-size: 3.2rem;
        line-height: 1.03;
        letter-spacing: -0.05em;
        font-weight: 900;
        white-space: nowrap;
        text-shadow: 0 12px 28px rgba(15, 23, 42, 0.28);
    }
    .landing-copy p {
        margin: 0;
        font-size: 1.15rem;
        line-height: 1.8;
        color: #e8f1ff;
        text-shadow: 0 8px 20px rgba(15, 23, 42, 0.22);
    }
    .menu-card {
        padding: 1.1rem 1.2rem;
        border-radius: 18px;
        background: rgba(255,255,255,0.82);
        border: 1px solid rgba(148,163,184,0.28);
        box-shadow: 0 10px 24px rgba(15,23,42,0.06);
    }
    @media (max-width: 900px) {
        .landing-hero { min-height: 62vh; }
        .landing-copy { left: 1.5rem; right: 1.5rem; bottom: 1.8rem; max-width: none; }
        .landing-copy h1 { font-size: 2.05rem; white-space: normal; }
        .landing-copy p { font-size: 1rem; line-height: 1.65; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# 사이드바 메뉴: pages/ 폴더를 사용하지 않고 app.py 안에서 라우팅합니다.
# =========================================================
with st.sidebar:
    st.markdown("### 📊 Morning Brief")
    selected_page = st.radio(
        "메뉴",
        ["홈", "주식", "채권"],
        index=0,
        label_visibility="collapsed",
    )
    st.divider()
    st.caption("모든 .py/.pyc/자료 파일은 app.py와 같은 폴더에 두는 구조입니다.")
    st.caption(f"현재 폴더: {BASE_DIR}")


# =========================================================
# 화면 렌더링
# =========================================================
if selected_page == "홈":
    hero_image = get_first_existing_path(HERO_IMAGE_CANDIDATES)
    hero_image_uri = get_image_data_uri(hero_image) if hero_image else ""

    if hero_image_uri:
        hero_background = (
            "linear-gradient(90deg, rgba(7, 18, 38, 0.80) 0%, "
            "rgba(7, 18, 38, 0.50) 38%, rgba(7, 18, 38, 0.14) 100%), "
            f"url('{hero_image_uri}')"
        )
    else:
        hero_background = "linear-gradient(135deg, #102a43 0%, #184b8a 45%, #0f766e 100%)"

    st.markdown(
        f"""
        <div class="landing-hero" style="background-image: {hero_background};">
            <div class="landing-copy">
                <h1>ilsoo &amp; Woojin's Morning Brief</h1>
                <p>국내 주식과 채권 흐름 분석 대시보드입니다.<br>
                왼쪽 메뉴에서 주식 또는 채권을 선택하면 같은 폴더에 있는 실행 파일을 불러옵니다.</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("\n")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown('<div class="menu-card"><b>📈 주식</b><br>KRX·Gemini·글로벌 뉴스·지수 흐름 확인</div>', unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="menu-card"><b>🏦 채권</b><br>금리·채권시장 뉴스·단기시장 확인</div>', unsafe_allow_html=True)
    with c3:
        st.markdown('<div class="menu-card"><b>📁 단일 폴더 구조</b><br>pages/와 완성 코드/ 폴더 없이 실행</div>', unsafe_allow_html=True)

elif selected_page == "주식":
    run_dashboard_script(STOCK_SCRIPT_CANDIDATES, "주식")

elif selected_page == "채권":
    run_dashboard_script(BOND_SCRIPT_CANDIDATES, "채권")
