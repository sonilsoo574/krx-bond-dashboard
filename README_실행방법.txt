통합 Morning Brief 대시보드 실행 방법

1) 이 폴더 안의 파일들을 모두 같은 폴더에 둡니다.
   - app.py
   - krx_dashboard_gemini_update.py
   - 1_stock_brief.py
   - 2_bond_brief.py
   - 채권파트_대시보드.py 또는 bond_market_dashboard.cpython-312.pyc
   - .streamlit/config.toml

2) VS Code 터미널에서 app.py가 있는 폴더로 이동합니다.
   cd "C:\Users\손일수\파이썬 데이터\krx_project\쓸거"

3) 실행합니다.
   streamlit run app.py

4) 왼쪽 메뉴에서 주식/채권을 선택합니다.

주의:
- pages/ 폴더는 필요 없습니다.
- 완성 코드/ 폴더도 필요 없습니다.
- app.py는 주식 파트에서 krx_dashboard_gemini_update.py를 최우선 실행합니다.
- API 키는 krx_dashboard_gemini_update.py 안의 기존 코드 값을 그대로 사용합니다.
- 원본 채권 소스 파일이 있다면 채권파트_대시보드.py라는 이름으로 같은 폴더에 넣는 것이 가장 안정적입니다.
