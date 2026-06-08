from __future__ import annotations

import importlib.util
import runpy
import sys
from pathlib import Path

import streamlit as st


BASE_DIR = Path(__file__).resolve().parent

# app.py와 같은 폴더에서 실제 채권 대시보드 파일을 찾습니다.
# 파일명이 다르면 아래 후보에 추가하면 됩니다.
CANDIDATES = [
    "채권파트_대시보드.py",
    "채권파트_대시보드(2).py",
    "bond_market_dashboard.py",
    "bond_market_dashboard.cpython-312.pyc",
]


def find_target() -> Path | None:
    for name in CANDIDATES:
        path = BASE_DIR / name
        if path.exists() and path.is_file():
            return path
    return None


def run_target(path: Path) -> None:
    if str(BASE_DIR) not in sys.path:
        sys.path.insert(0, str(BASE_DIR))

    if path.suffix == ".pyc":
        module_name = f"_bond_dashboard_{path.stem.replace('-', '_').replace('.', '_')}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"pyc 파일을 로드할 수 없습니다: {path.name}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return

    runpy.run_path(str(path), run_name="__main__")


def main() -> None:
    target = find_target()
    if target is None:
        st.error("채권 대시보드 원본 파일을 찾지 못했습니다.")
        st.markdown("아래 후보 파일 중 하나를 `app.py`와 같은 폴더에 넣어주세요.")
        st.code("\n".join(CANDIDATES), language="text")
        st.info(f"현재 검색 폴더: {BASE_DIR}")
        return

    run_target(target)


if __name__ == "__main__":
    main()
