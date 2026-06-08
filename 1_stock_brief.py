from __future__ import annotations

import runpy
import sys
from pathlib import Path

import streamlit as st


BASE_DIR = Path(__file__).resolve().parent

# app.py와 같은 폴더에서 실제 주식 대시보드 파일을 찾습니다.
# 파일명이 다르면 아래 후보에 추가하면 됩니다.
CANDIDATES = [
    # 새로 수정한 주식 파트 파일을 최우선으로 실행합니다.
    "krx_dashboard_gemini_update.py",
    "krx_dashboard_gemini_update(1).py",
    # update 파일이 없을 때만 사용하는 예비 후보입니다.
    "krx_dashboard_gemini_upgrade.py",
    "krx_dashboard_app_with_news.py",
    "krx_dashboard_app_with_news(1).py",
    "integrated_morning_brief_fixed.py",
]


def find_target() -> Path | None:
    for name in CANDIDATES:
        path = BASE_DIR / name
        if path.exists() and path.is_file():
            return path
    return None


def main() -> None:
    target = find_target()
    if target is None:
        st.error("주식 대시보드 원본 파일을 찾지 못했습니다.")
        st.markdown("아래 후보 파일 중 하나를 `app.py`와 같은 폴더에 넣어주세요.")
        st.code("\n".join(CANDIDATES), language="text")
        st.info(f"현재 검색 폴더: {BASE_DIR}")
        return

    if str(BASE_DIR) not in sys.path:
        sys.path.insert(0, str(BASE_DIR))

    runpy.run_path(str(target), run_name="__main__")


if __name__ == "__main__":
    main()
