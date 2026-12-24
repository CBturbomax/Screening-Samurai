# Screening Samurai

쇼군 허브의 사무라이. 어닝사무라이(CBturbomax/Earning-Samurai-Calendar)의 `data/` 를 읽어
여섯 패턴 스크리닝 페이지 `index.html` 하나를 만든다. 설명은 README.md.

- `index.html` 은 직접 고치지 않는다 — `screen.py` 가 `template.html` 로 덮어쓴다.
- 화면 틀(머리·검색칸·메뉴·이어진 단추·각진 카드)은 어닝사무라이·수출사무라이와 같은 값이다(`template.html` 맨 위 CSS).
  배경 #0f1419, 카드 #18212a, 선 #2d3a45, 42dot Sans, 강조색은 여기만 노랑 #FFCB05.
- 차트는 라이브러리 없이 손으로 그린 SVG. 시계열은 꺾은선, 금액은 막대, 다른 지표는 차트를 나눈다.
  마우스를 올리면 같은 분기가 노랗게(매출 막대 ↔ YoY 점). 두 자리 이상 숫자는 소수점 없이.
- 폰(600px 이하)도 PC와 같은 배치. 표는 옆으로 안 밀리게 열을 줄인다. 보내기 전 1280·800·390px 로 확인.
- 표준 라이브러리만. 없는 숫자를 지어 넣지 않는다.
- 회사 상세는 어닝사무라이 상세창을 iframe 으로 그대로 띄운다(template.html 끝 `openCo`). 상세 화면을 여기서 따로 그리지 않는다.
