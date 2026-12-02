# -*- coding: utf-8 -*-
"""Screening Samurai — 여섯 가지 승리 패턴 × 미국·일본·홍콩 스크리닝.

어닝사무라이(Earning-Samurai-Calendar)가 매일 모으는 data/ 를 그대로 읽는다.
새로 긁는 것은 없다. 표준 라이브러리만 쓴다.

    python screen.py <어닝사무라이 폴더> [오늘 YYYY-MM-DD]
      -> index.html (화면) + data/history.json (등급 기록, 신규 진입 계산용)

원칙(어닝사무라이와 같다)
- 없는 숫자를 지어 넣지 않는다. 못 구한 체크는 '?' 로 두고 점수에 안 넣는다.
- 통화를 환산하지 않는다(PER 계산에서 주가·EPS 통화가 다를 때만 환율로 맞춘다).
- 등급은 '사업 조건'만 본다. 주가 자리(상대강도·고점 대비)는 따로 둔다.
"""
import glob
import json
import os
import re
import statistics
import sys
from datetime import date, timedelta

ES = sys.argv[1] if len(sys.argv) > 1 else "../earning-samurai-calendar"
TODAY = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date.today()
HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(ES, "data")
sys.path.insert(0, ES)

try:
    import companies, companies_us, companies_hk          # 수기 한글명
    from translit import to_korean                         # 일본어 사명 -> 한글
except Exception:                                          # 없으면 영문명으로 간다
    companies = companies_us = companies_hk = None
    to_korean = None


def load(name, default=None):
    p = os.path.join(D, name)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        print("  ! 못 읽음:", name)
        return default


def merged(pattern, field):
    out = {}
    for p in sorted(glob.glob(os.path.join(D, pattern))):
        try:
            with open(p, encoding="utf-8") as f:
                out.update(json.load(f).get(field, {}))
        except (OSError, ValueError):
            pass
    return out


# ───────────────────────── 원자료 ─────────────────────────
print("읽는 중…")
FIN_US = {"us:" + k: v for k, v in (load("financials.json", {}).get("stocks") or {}).items()}
FIN_SA = load("financials_intl.json", {}).get("stocks") or {}
FIN_EM = load("financials_hk_em.json", {}).get("stocks") or {}
FC = load("forecast.json", {}).get("stocks") or {}
PX = merged("px_s*.json", "px")
WK = merged("px_s*.json", "w")
CAPS = load("caps.json", {})
RATES = CAPS.get("rates", {})
SECT = dict(CAPS.get("sectors", {}))
SURP = {"us:" + k: v.get("s", []) for k, v in merged("surprise_us_s*.json", "stocks").items()}
GUIDE = load("guidance_hist_jp.json", {}) or {}
MON = (load("monthly_nums_jp.json", {}) or {}).get("codes", {})
DESC = merged("desc_ko_ai*.json", "ko")
NAMES_AI = merged("names_ko_ai*.json", "ko")

# 일정·이름·업종(일본)
NEXT, JPNAME, JPSECT, USCAP, HKNAME = {}, {}, {}, {}, {}
for r in (load("earnings_hk.json", {}) or {}).get("rows", []):
    if r.get("name"):
        HKNAME["hk:" + r["code"]] = r["name"]
for r in (load("earnings_us.json", {}) or {}).get("rows", []):
    k = "us:" + r["code"]
    if r.get("cap"):
        USCAP[k] = r["cap"]
    if r["date"] >= TODAY.isoformat():
        NEXT[k] = min(NEXT.get(k, "9999"), r["date"])
for f in ("earnings.json", "earnings_jp_sched.json"):
    for r in (load(f, {}) or {}).get("rows", []):
        k = "jp:" + r["code"]
        JPNAME[k] = r.get("name", JPNAME.get(k, ""))
        if r.get("sector"):
            JPSECT[k] = r["sector"]
        if r["date"] >= TODAY.isoformat():
            NEXT[k] = min(NEXT.get(k, "9999"), r["date"])


def fx(cur):
    """1달러 = ? 현지통화."""
    if cur == "USD":
        return 1.0
    return RATES.get(cur) or RATES.get("USD" + cur)


def ko_name(k):
    mkt, code = k.split(":", 1)
    mod = {"jp": companies, "us": companies_us, "hk": companies_hk}.get(mkt)
    if mod and code in getattr(mod, "NOTABLE", {}):
        return mod.NOTABLE[code][0]
    if k in NAMES_AI:
        return NAMES_AI[k]
    if mkt == "jp" and to_korean and JPNAME.get(k):
        ko, _ = to_korean(JPNAME[k])
        if re.search(r"[가-힣A-Za-z]", ko) and not re.search(r"[぀-ヿ㐀-鿿]", ko):
            return ko
    return (FC.get(k) or {}).get("name") or HKNAME.get(k) or code


# ───────────────────────── AI 관련 구분 ─────────────────────────
# 수기 테마(어닝사무라이 companies*.py) 먼저, 없으면 회사 설명(한글·원문)·이름에서 낱말로 찾는다.
DESC_RAW = {k: (v.get("t") or "") for k, v in ((load("desc.json", {}) or {}).get("stocks") or {}).items()}
THEME_AI = {"AI·반도체": "반도체", "반도체 장비·소재": "반도체", "반도체 장비": "반도체", "반도체 소재": "반도체",
            "반도체·전자부품": "반도체", "반도체·하드웨어": "반도체", "기판·패키징": "인프라",
            "광통신·전선": "인프라", "하드웨어·네트워크": "인프라"}
AI_RULES = [
    ("반도체", re.compile(r"반도체|메모리 ?반도체|D램|DRAM|낸드|NAND|HBM|웨이퍼|파운드리|노광|식각|증착|EUV|"
                        r"semiconductor|wafer|foundr|lithograph|\bGPU|\bDRAM|\bNAND|\bASIC|"
                        r"半導体|ウエハ|ウェーハ|フォトレジスト", re.I)),
    ("인프라", re.compile(r"데이터 ?센터|data ?cent(er|re)|hyperscal|광통신|광트랜시버|광모듈|광섬유|광케이블|"
                          r"optical (network|transceiver|module|communication|fib)|transceiver|interconnect|"
                          r"AI 서버|AI server|サーバ|データセンタ|光ファイバ|光通信", re.I)),
    ("플랫폼", re.compile(r"인공지능|생성형 ?AI|\bAI ?(플랫폼|모델|소프트웨어|솔루션|에이전트|데이터)|"
                             r"artificial intelligence|machine learning|large language|generative AI|"
                             r"AI[- ](powered|driven|native|platform|infrastructure|data)|accelerated computing|人工知能|生成AI", re.I)),
]
# 설명이 비어 있거나 낱말로 안 잡히는 이름난 AI 투자 사슬 — 손으로 적는다(시장:코드 → 구분)
AI_SEED = {}
for _t, _codes in {
    "인프라": "us:COHR us:LITE us:CIEN us:ANET us:CLS us:FN us:AAOI us:CRDO us:ALAB us:MRVL us:SMCI us:DELL us:HPE "
             "us:VRT us:APH us:GLW us:JBL us:WDC us:STX us:NTAP us:PSTG us:GEV us:ETN us:PWR us:CEG us:VST us:TLN "
             "us:BE us:HUBB us:POWL us:MOD us:NVT us:CRWV us:NBIS us:IREN us:APLD us:EQIX us:DLR "
             "jp:5803 jp:5801 jp:5802 jp:4062 jp:6787 jp:6501 jp:6504 jp:6503 jp:5333 "
             "hk:06869 hk:00285 hk:02382",
    "플랫폼": "us:MSFT us:GOOGL us:GOOG us:META us:AMZN us:ORCL us:PLTR us:SNOW us:NOW us:APP us:TEM us:AI "
             "us:PATH us:SOUN us:DDOG us:MDB jp:9984 jp:3993 hk:09988 hk:09888 hk:00020 hk:02513",
}.items():
    for _k in _codes.split():
        AI_SEED[_k] = _t
NOT_AI = re.compile(r"감자칩|포테이토|chips? (and|&) (snack|salsa)|tortilla", re.I)


def ai_tag(k):
    """'반도체'(칩·장비·소재) / '인프라'(서버·네트워크·광·전력) / '플랫폼'(AI 모델·클라우드·소프트웨어) / '' """
    if k in AI_SEED:
        return AI_SEED[k]
    mkt, code = k.split(":", 1)
    mod = {"jp": companies, "us": companies_us, "hk": companies_hk}.get(mkt)
    if mod and code in getattr(mod, "NOTABLE", {}):
        t = THEME_AI.get(mod.NOTABLE[code][2])
        if t:
            return t
    txt = " ".join([DESC.get(k, ""), DESC_RAW.get(k, ""), (FC.get(k) or {}).get("name", "")])
    if NOT_AI.search(txt):
        return ""
    for tag, rx in AI_RULES:
        if rx.search(txt):
            return tag
    return ""


# ───────────────────────── 업종 ─────────────────────────
FIN_SECT = {"Finance", "Financial Services", "銀行", "証券", "保険", "その他金融", "Real Estate", "不動産"}
# 원자재 가격 따라 매출이 출렁이는 업종 — 성장 패턴(①~⑤)에서 뺀다. 가격 사이클은 구조 변화가 아니다.
COMMODITY = {"Energy", "Basic Materials", "Utilities", "鉱業", "石油", "鉄鋼", "非鉄", "海運", "電力", "ガス",
             "パルプ", "水産"}
CONSUMER = {"Consumer Discretionary", "Consumer Staples", "Consumer Cyclical", "Consumer Defensive",
            "小売業", "食品", "繊維", "その他製造", "サービス", "化学", "精密機器"}


def sector(k):
    s = SECT.get(k) or JPSECT.get(k) or ""
    for w in ("鉱業", "石油", "鉄鋼", "非鉄", "海運", "電力", "ガス", "パルプ", "水産"):
        if w in s:
            return w if w in COMMODITY else s
    return s


# ───────────────────────── 분기 시계열 ─────────────────────────
def series(k):
    """가장 최근 분기를 가진 출처 하나를 고른다(같으면 SEC > 이스트머니 > stockanalysis)."""
    cands = [(FIN_US.get(k), 3), (FIN_EM.get(k), 2), (FIN_SA.get(k), 1)]
    best = None
    for s, pri in cands:
        if not s or not s.get("points"):
            continue
        pts = [p for p in s["points"] if p.get("rev") is not None and p.get("end")]
        if len(pts) < 6:
            continue
        key = (pts[-1]["end"], pri)
        if best is None or key > best[0]:
            best = (key, pts, s.get("cur") or (FC.get(k) or {}).get("curFin") or "")
    return (best[1], best[2]) if best else (None, None)


def yoy_of(pts, i, field="rev"):
    """날짜로 1년 전 점을 찾는다(분기·반기 섞여도 맞는다)."""
    e = date.fromisoformat(pts[i]["end"])
    for j in range(i - 1, -1, -1):
        d = (e - date.fromisoformat(pts[j]["end"])).days
        if 340 <= d <= 390:
            a, b = pts[i].get(field), pts[j].get(field)
            if a is None or b is None or b <= 0:
                return None
            return (a / b - 1) * 100
        if d > 390:
            break
    return None


def opm(p):
    if p.get("opi") is None or not p.get("rev") or p["rev"] <= 0:
        return None
    return p["opi"] / p["rev"] * 100


def opm_delta(pts, i):
    """영업이익률 전년 같은 분기 대비 %p."""
    e = date.fromisoformat(pts[i]["end"])
    for j in range(i - 1, -1, -1):
        d = (e - date.fromisoformat(pts[j]["end"])).days
        if 340 <= d <= 390:
            a, b = opm(pts[i]), opm(pts[j])
            return None if a is None or b is None else a - b
        if d > 390:
            break
    return None


def qlabel(end):
    """실제 달력 분기(끝 달 기준이 아니라 기간 한가운데 기준)."""
    e = date.fromisoformat(end) - timedelta(days=45)
    return f"{(e.month - 1) // 3 + 1}Q{str(e.year)[2:]}"


# ───────────────────────── 판정 도구 ─────────────────────────
F, H, N, U = "●", "◐", "○", "?"


def mark(v, full, half):
    """v 가 None 이면 '?'. full/half 는 v 를 받는 판정식."""
    if v is None:
        return U
    return F if full(v) else H if half(v) else N


def pct(v, sign=True):
    if v is None:
        return "–"
    v = round(v, 1)                                        # 화면 차트와 같은 반올림
    a = abs(v)
    s = f"{v:+.0f}" if a >= 10 else f"{v:+.1f}"
    return (s if sign else s.lstrip("+")) + "%"


def pp(v):
    v = None if v is None else round(v, 1)
    return "–" if v is None else (f"{v:+.0f}" if abs(v) >= 10 else f"{v:+.1f}") + "%p"


def clean(xs):
    return [x for x in xs if x is not None]


# ───────────────────────── 종목별 숫자 ─────────────────────────
def facts(k):
    pts, cur = series(k)
    if not pts:
        return None
    px = PX.get(k)
    if not px or px[1] is None:
        return None
    mkt = k.split(":")[0]
    fc = FC.get(k) or {}
    # 시총(십억 달러)
    cap = USCAP.get(k) if mkt == "us" else (CAPS.get("caps") or {}).get(k)
    if not cap and fc.get("mcap") and fx(fc.get("curPrice", "")):
        cap = fc["mcap"] / fx(fc["curPrice"]) / 1e9
    if not cap:
        return None
    n = len(pts)
    idx = list(range(max(0, n - 8), n))
    yo = [yoy_of(pts, i) for i in idx]
    om = [opm(pts[i]) for i in idx]
    od = [opm_delta(pts, i) for i in idx]
    oy = [yoy_of(pts, i, "opi") for i in idx]
    last_end = pts[-1]["end"]
    stale = (TODAY - date.fromisoformat(last_end)).days > 200

    # 컨센서스: 12개월 선행 PER · 내년 증가율 · PBR · 주식 수 변화 · ROE
    per = pbr = g_eps = g_rev = sh2 = roe = None
    close = px[1]
    yrs = fc.get("years") or []
    est = [y for y in yrs if y.get("est") == 1 and y.get("end") and y["end"] >= TODAY.isoformat()]
    act = [y for y in yrs if y.get("est") == 0]
    cp, cf = fc.get("curPrice"), fc.get("curFin")
    conv = 1.0
    adr = mkt == "us" and cp and cf and cp != cf          # ADR 은 1주 비율을 몰라 PER 을 못 낸다
    if cp and cf and cp != cf and fx(cp) and fx(cf):
        conv = fx(cp) / fx(cf)                             # 재무 통화 -> 주가 통화(홍콩 H주처럼 같은 주식일 때만 의미)
    nxt = fc.get("next") or {}
    if est:
        cy = est[0]
        w = max(0.0, min(1.0, (date.fromisoformat(cy["end"]) - TODAY).days / 365))
        e1, e2 = cy.get("eps"), nxt.get("eps")
        if e1 is not None and e2 is not None:
            fwd = (w * e1 + (1 - w) * e2) * conv
            if fwd > 0 and not adr:
                per = close / fwd
        if e1 and e1 > 0 and e2 is not None:
            g_eps = (e2 / e1 - 1) * 100
        if cy.get("rev") and nxt.get("rev"):
            g_rev = (nxt["rev"] / cy["rev"] - 1) * 100
    if fc.get("pb") and fc.get("price") and not adr:
        pbr = fc["pb"] * close / fc["price"]
    if act and fc.get("equity") and fc["equity"] > 0 and act[-1].get("ni") is not None:
        roe = act[-1]["ni"] / fc["equity"] * 100
    sh = [(y["ni"] / y["eps"]) for y in act if y.get("ni") and y.get("eps") and y["ni"] > 0 and y["eps"] > 0]
    if len(sh) >= 3 and sh[-3] > 0:
        sh2 = (sh[-1] / sh[-3] - 1) * 100

    # 일본: 회사 통기 예상 상향(최초 대비) / 월차 기존점
    guide = None
    if mkt == "jp":
        g = GUIDE.get(k.split(":")[1]) or {}
        fys = sorted(f for f in g if "실제" not in g[f])
        if fys:
            st = g[fys[-1]]
            latest = next((st[s] for s in ("3Q", "2Q", "1Q") if s in st), None)
            base = st.get("최초")
            if latest and base and base[1] and latest[1] and base[1] > 0:
                guide = (latest[1] / base[1] - 1) * 100
    mon = None
    m = (MON.get(k.split(":")[1]) or {}).get("months") if mkt == "jp" else None
    if m:
        rows = sorted((p, v) for p, v in m.items() if v.get("yoy") is not None)
        pref = [r for r in rows if r[1].get("metric") == "既存店"] or rows
        last6 = [v["yoy"] - 100 for _, v in pref[-6:]]
        if len(last6) >= 4 and pref[-1][0] >= (TODAY - timedelta(days=150)).isoformat()[:7]:
            mon = {"v": last6, "metric": "기존점" if pref[-1][1].get("metric") == "既存店" else "전점", "last": pref[-1][0]}
    surp = None
    if k in SURP and SURP[k]:
        s4 = [x[2] for x in SURP[k][-4:] if x[2] is not None]
        if len(s4) >= 3:
            surp = s4

    return dict(k=k, mkt=mkt, cap=cap, sect=sector(k), pts=pts, idx=idx, cur=cur, yo=yo, om=om, od=od, oy=oy,
                stale=stale, px=px, per=per, pbr=pbr, g_eps=g_eps, g_rev=g_rev, sh2=sh2, roe=roe,
                guide=guide, mon=mon, surp=surp, fc=fc)


# ───────────────────────── 여섯 패턴 ─────────────────────────
PATTERNS = [
    dict(id=1, short="독·과점", name="커지는 시장을 독·과점",
         checks=["시장 성장", "1등 체력", "새 수요(가속)", "이익 동반", "경쟁 우위 유지"],
         cases="RCL · NVDA · TSMC · 아마존 · 넷플릭스 · 메타 · 카바나 · 도어대시"),
    dict(id=2, short="브랜드·확장", name="수요 폭발 브랜드 + 지역 확장",
         checks=["꾸준한 성장", "안정성", "가격 전가", "기존점·서프라이즈", "내년 성장"],
         cases="삼양식품 · 코카콜라 · 애플 · 치폴레 · 유니클로 · 아리찌아"),
    dict(id=3, short="구조적 개선", name="트렌드·구조적 개선",
         checks=["매출 반전", "이익률 개선", "개선 연속", "이익 증가", "예상 상향"],
         cases="랄프 로렌 · 아베크롬비 · 아리찌아 · 데커스 · 샤크닌자"),
    dict(id=4, short="병목 해소", name="유통·공급 병목 해소",
         checks=["전엔 더뎠다", "가속 폭", "두 분기 연속", "성장 크기", "해소 뒤 마진"],
         cases="셀시어스 · 벨링 · 티앤엘"),
    dict(id=5, short="단기 폭발", name="단기 폭발 트렌드",
         checks=["폭발 크기", "실적 동반", "연속성", "꺾임 없음", "내년도 성장"],
         cases="실리콘투 · 팝마트 · 화장품"),
    dict(id=6, short="재평가", name="분사·구조조정·밸류업 재평가",
         checks=["싸다", "주식 수 감소", "이익 체력(ROE)", "이익 방향", "예상 상향"],
         cases="아멕스 · 무디스 · 버크셔의 애플 · 일본 종합상사 · 메리츠"),
]


def last(xs, n):
    return xs[-n:] if len(xs) >= n else xs


def stage_growth(yo):
    y = clean(last(yo, 6))
    if len(y) < 3:
        return ""
    peak, cur = max(y), y[-1]
    if cur < 0 or (peak > 0 and cur < peak * 0.5 and peak - cur > 10):
        return "꺾임"
    if cur < peak - 5:
        return "후반"
    early = clean(last(yo, 4))
    if len(early) >= 3 and early[0] < cur - 10:
        return "초입"
    return "한창"


def screen(f):
    """패턴별 (점수, 체크 표시 5개, 체크 설명 5개, 단계)."""
    out = {}
    yo, om, od, oy = f["yo"], f["om"], f["od"], f["oy"]
    y4, y6 = last(yo, 4), last(yo, 6)
    cy, py = yo[-1], (yo[-2] if len(yo) > 1 else None)
    commodity = f["sect"] in COMMODITY and not ai_tag(f["k"])   # 전선(후지쿠라 등)은 비철이어도 AI 인프라
    growth_ok = f["sect"] not in FIN_SECT and not commodity and f["pts"][-1]["rev"] > 0
    big = f["cap"] >= 5

    CORE = {1: 1, 2: 0, 3: 1, 4: 1, 5: 0, 6: 1}           # 패턴의 핵심 체크(●가 아니면 A 못 받음)

    def pack(pid, marks, notes, stage):
        sc = sum(2 if m == F else 1 if m == H else 0 for m in marks)
        nf = marks.count(F)
        g = "A" if nf >= 4 and marks.count(U) <= 1 and marks[CORE[pid]] == F else "B" if sc >= 6 else "C"
        out[pid] = dict(g=g, sc=sc, m=marks, t=notes, st=stage)

    if growth_ok and not f["stale"]:
        # ① 독·과점
        lead_cap = 30 if f["mkt"] == "us" else 10
        if big and cy is not None and cy >= 8 and (om[-1] is None or om[-1] >= 10):
            c4 = clean(y4)
            n10 = sum(1 for v in c4 if v >= 10)
            m1 = mark(n10 if len(c4) >= 4 else None, lambda v: v >= 4, lambda v: v >= 3)
            m2 = F if (f["cap"] >= lead_cap and (om[-1] or 0) >= 25) else H if (f["cap"] >= lead_cap or (om[-1] or 0) >= 25) else N
            prev3 = clean(yo[-4:-1])
            acc = cy - statistics.mean(prev3) if prev3 else None
            m3 = mark(acc, lambda v: v >= 0, lambda v: v >= -3)
            m4 = mark(od[-1], lambda v: v >= 1, lambda v: v >= -1)
            a4, b4 = clean(om[-4:]), clean(om[-8:-4])
            dm = statistics.mean(a4) - statistics.mean(b4) if len(a4) >= 3 and len(b4) >= 3 else None
            m5 = mark(dm, lambda v: v >= 1, lambda v: v >= -1)
            pack(1, [m1, m2, m3, m4, m5],
                 [f"매출 YoY {' / '.join(pct(v) for v in y4)}",
                  f"시총 ${f['cap']:.0f}B · 영업이익률 {pct(om[-1], False)}",
                  f"최근 {pct(cy)} vs 앞 3분기 평균 {pct(statistics.mean(prev3)) if prev3 else '–'}",
                  f"영업이익률 전년비 {pp(od[-1])}",
                  f"최근 4분기 평균 이익률 {pp(dm)} (그 앞 4분기 대비)"],
                 stage_growth(yo))

        # ② 브랜드 + 지역 확장 (소비 업종만)
        if f["sect"] in CONSUMER and cy is not None and cy > 0:
            c6 = clean(y6)
            n5 = sum(1 for v in c6 if v >= 5)
            m1 = mark(n5 if len(c6) >= 5 else None, lambda v: v >= len(c6), lambda v: v >= len(c6) - 1)
            sd = statistics.pstdev(c6) if len(c6) >= 4 else None
            m2 = mark(sd, lambda v: v <= 5, lambda v: v <= 10)
            a4, b4 = clean(om[-4:]), clean(om[-8:-4])
            dm = statistics.mean(a4) - statistics.mean(b4) if len(a4) >= 3 and len(b4) >= 3 else None
            m3 = mark(dm, lambda v: v >= 0, lambda v: v >= -1)
            if f["mon"]:
                pos = sum(1 for v in f["mon"]["v"] if v > 0)
                m4 = F if pos == len(f["mon"]["v"]) else H if pos >= len(f["mon"]["v"]) - 2 else N
                t4 = f"월차 {f['mon']['metric']} 최근 {len(f['mon']['v'])}달 중 {pos}달 플러스 ({pct(f['mon']['v'][-1])}, {f['mon']['last'][2:].replace('-', '.')})"
            elif f["surp"]:
                pos = sum(1 for v in f["surp"] if v > 0)
                m4 = F if pos == len(f["surp"]) else H if pos >= len(f["surp"]) - 1 else N
                t4 = f"EPS 서프라이즈 최근 {len(f['surp'])}번 중 {pos}번 상회"
            else:
                m4, t4 = U, "월차·서프라이즈 자료 없음"
            m5 = mark(f["g_rev"], lambda v: v >= 8, lambda v: v >= 4)
            pack(2, [m1, m2, m3, m4, m5],
                 [f"매출 YoY 최근 {len(c6)}분기 중 {n5}번 +5% 이상",
                  f"성장률 흔들림(표준편차) {sd:.0f}%p" if sd is not None else "–",
                  f"평균 이익률 {pp(dm)} (전년 4분기 대비)",
                  t4,
                  f"내년 매출 컨센 {pct(f['g_rev'])}"],
                 stage_growth(yo))

        # ③ 구조적 개선
        past = clean(yo[-8:-2])
        if past and min(past) <= 0 and cy is not None and cy >= 0 and od[-1] is not None and od[-1] >= 1:
            turned = cy >= 5 and (py or -99) >= 0
            m1 = F if turned else H if cy >= 0 else N
            m2 = mark(od[-1], lambda v: v >= 4, lambda v: v >= 2)
            run = 0
            for v in reversed(od):
                if v is not None and v > 0:
                    run += 1
                else:
                    break
            m3 = F if run >= 3 else H if run == 2 else N
            m4 = mark(oy[-1], lambda v: v >= 40, lambda v: v >= 15)
            if f["mkt"] == "jp" and f["guide"] is not None:
                m5 = mark(f["guide"], lambda v: v >= 5, lambda v: v >= 0)
                t5 = f"회사 통기 영업이익 예상 최초 대비 {pct(f['guide'])}"
            else:
                m5 = mark(f["g_eps"], lambda v: v >= 15, lambda v: v >= 5)
                t5 = f"내년 EPS 컨센 {pct(f['g_eps'])}"
            st = "초입" if run <= 2 else "한창"
            if run >= 3 and len(clean(od[-3:])) == 3 and od[-1] < max(clean(od[-3:])) * 0.5:
                st = "후반"
            pack(3, [m1, m2, m3, m4, m5],
                 [f"매출 YoY 최저 {pct(min(past))} → 최근 {pct(cy)}",
                  f"영업이익률 {pct(om[-1], False)} (전년비 {pp(od[-1])})",
                  f"이익률 개선 {run}분기 연속",
                  f"영업이익 YoY {pct(oy[-1])}",
                  t5], st)

        # ④ 병목 해소 — 더디던 매출이 갑자기 빨라짐
        base = clean(yo[-6:-2])
        if len(base) >= 3 and cy is not None:
            b = statistics.mean(base)
            if 0 <= b < 12 and cy - b >= 8 and cy >= 12:
                m1 = mark(b, lambda v: v < 8, lambda v: v < 12)
                m2 = mark(cy - b, lambda v: v >= 15, lambda v: v >= 8)
                m3 = F if (py is not None and py >= b + 8) else H if (py is not None and py >= b + 3) else N
                m4 = mark(cy, lambda v: v >= 20, lambda v: v >= 12)
                m5 = mark(od[-1], lambda v: v >= 0, lambda v: v >= -2)
                pack(4, [m1, m2, m3, m4, m5],
                     [f"앞 4분기 평균 매출 YoY {pct(b)}",
                      f"최근 {pct(cy)} — {pp(cy - b)} 가속",
                      f"직전 분기 {pct(py)}",
                      f"최근 매출 YoY {pct(cy)}",
                      f"영업이익률 전년비 {pp(od[-1])}"],
                     "초입" if m3 == N else "한창")

        # ⑤ 단기 폭발
        y3 = clean(last(yo, 3))
        if y3 and max(y3) >= 30 and cy is not None and (om[-1] or -1) > 0:
            m1 = mark(cy, lambda v: v >= 40, lambda v: v >= 25)
            m2 = mark(oy[-1], lambda v: v >= 60, lambda v: v >= 25)
            m3 = mark(py, lambda v: v >= 40, lambda v: v >= 25)
            pk = max(clean(last(yo, 6)))
            m4 = F if cy >= pk - 5 else H if cy >= 20 else N
            m5 = mark(f["g_eps"] if f["g_eps"] is not None else f["g_rev"], lambda v: v >= 20, lambda v: v >= 5)
            c4 = clean(last(yo, 4))
            if cy < 20 or cy < pk * 0.5:
                st = "꺾임"
            elif cy < pk - 5:
                st = "후반"
            elif sum(1 for v in c4 if v >= 30) <= 2:
                st = "초입"
            else:
                st = "한창"
            pack(5, [m1, m2, m3, m4, m5],
                 [f"최근 매출 YoY {pct(cy)}",
                  f"영업이익 YoY {pct(oy[-1])}",
                  f"직전 분기 {pct(py)}",
                  f"최근 6분기 최고 {pct(pk)} 대비 {pp(cy - pk)}",
                  f"내년 EPS 컨센 {pct(f['g_eps'])}" if f["g_eps"] is not None else f"내년 매출 컨센 {pct(f['g_rev'])}"],
                 st)

    # ⑥ 재평가 — 금융 포함
    cheap_pbr = f["pbr"] is not None and f["pbr"] <= 1.5
    cheap_per = f["per"] is not None and f["per"] <= 15
    if (cheap_pbr or cheap_per) and f["cap"] >= 1:
        m1 = F if ((f["pbr"] or 9) <= 1.0 or (f["per"] or 99) <= 10) else H
        jp = f["mkt"] == "jp"                                # 일본은 자사주·ROE 문턱이 낮다(밸류업 출발점이 다르다)
        m2 = mark(f["sh2"], lambda v: v <= (-4 if jp else -6), lambda v: v <= -2)
        m3 = mark(f["roe"], lambda v: v >= (8 if jp else 10), lambda v: v >= (5 if jp else 7))
        m4 = mark(f["g_eps"], lambda v: v >= 5, lambda v: v >= 0)
        if f["mkt"] == "jp" and f["guide"] is not None:
            m5 = mark(f["guide"], lambda v: v >= 5, lambda v: v >= 0)
            t5 = f"회사 통기 영업이익 예상 최초 대비 {pct(f['guide'])}"
        else:
            m5 = mark(f["g_rev"], lambda v: v >= 5, lambda v: v >= 0)
            t5 = f"내년 매출 컨센 {pct(f['g_rev'])}"
        r12 = f["px"][5]
        st = "" if r12 is None else "초입" if r12 < 10 else "한창" if r12 < 50 else "후반"
        pack(6, [m1, m2, m3, m4, m5],
             [f"PBR {f['pbr']:.2f}배" if f["pbr"] else "PBR –",
              f"주식 수 2년 {pct(f['sh2'])}",
              f"ROE {pct(f['roe'], False)}" if f["roe"] is not None else "ROE –",
              f"내년 EPS 컨센 {pct(f['g_eps'])}",
              t5], st)
    return out


# ───────────────────────── 실행 ─────────────────────────
MIN_CAP = {"us": 2.0, "jp": 0.5, "hk": 1.0}
keys = sorted(set(PX) & (set(FIN_US) | set(FIN_SA) | set(FIN_EM)))
print("후보", len(keys))
F_ALL, HITS = {}, {p["id"]: [] for p in PATTERNS}
for k in keys:
    f = facts(k)
    if not f or f["cap"] < MIN_CAP.get(f["mkt"], 1):
        continue
    F_ALL[k] = f

# 같은 회사 다른 주식(GOOG·GOOGL, HEI·HEI.A) — 하나만 남긴다
_seen = {}
for k in sorted(F_ALL, key=lambda k: (-F_ALL[k]["cap"], len(k), k)):
    nm = (F_ALL[k]["mkt"], tuple(round(p["rev"] or 0) for p in F_ALL[k]["pts"][-4:]))
    if nm in _seen:
        del F_ALL[k]
    else:
        _seen[nm] = k

# 상대강도: 시장 안 백분위 (3·6·12개월 수익률 가중)
for mkt in ("us", "jp", "hk"):
    sc = []
    for k, f in F_ALL.items():
        if f["mkt"] != mkt:
            continue
        r3, r6, r12 = f["px"][3], f["px"][4], f["px"][5]
        parts = [(0.4, r3), (0.3, r6), (0.3, r12)]
        w = sum(a for a, v in parts if v is not None)
        if w >= 0.4:
            sc.append((sum(a * v for a, v in parts if v is not None) / w, k))
    sc.sort()
    for i, (_, k) in enumerate(sc):
        F_ALL[k]["rs"] = int(1 + 98 * i / max(1, len(sc) - 1))

for k, f in F_ALL.items():
    for pid, r in screen(f).items():
        if r["g"] in ("A", "B"):
            HITS[pid].append((k, r))


def spot(f):
    rs, d = f.get("rs"), f["px"][7]
    if rs is None or d is None:
        return ""
    if rs >= 70 and d <= 15:
        return "주도"
    if 15 < d <= 40 and rs >= 25:
        return "눌림"
    if rs < 25 or d > 40:
        return "소외"
    return "보통"


# 등급 기록 (신규 진입)
HIST_P = os.path.join(HERE, "data", "history.json")
try:
    with open(HIST_P, encoding="utf-8") as fp:
        HIST = json.load(fp)
except (OSError, ValueError):
    HIST = {}
snap = {}
for pid, lst in HITS.items():
    for k, r in lst:
        s = snap.get(k, "......")
        snap[k] = s[:pid - 1] + r["g"] + s[pid:]
older = sorted(d for d in HIST if d <= (TODAY - timedelta(days=6)).isoformat())
prev = HIST.get(older[-1]) if older else None
prev_day = older[-1] if older else None
HIST[TODAY.isoformat()] = snap
HIST = {d: HIST[d] for d in sorted(HIST)[-120:]}
os.makedirs(os.path.dirname(HIST_P), exist_ok=True)
with open(HIST_P, "w", encoding="utf-8") as fp:
    json.dump(HIST, fp, ensure_ascii=False, separators=(",", ":"))

# 화면에 실을 종목: A 전부 + B 는 시장·패턴별 점수 상위 40
LIST = {}
for pid in HITS:
    lst = HITS[pid]
    lst.sort(key=lambda x: (-(x[1]["g"] == "A"), -x[1]["sc"], -(F_ALL[x[0]].get("rs") or 0)))
    keep, cnt = [], {}
    for k, r in lst:
        m = k.split(":")[0]
        if r["g"] == "A" or cnt.get(m, 0) < 40:
            keep.append((k, r))
            if r["g"] == "B":
                cnt[m] = cnt.get(m, 0) + 1
    LIST[pid] = keep


def r1(v, nd=1):
    return None if v is None else round(v, nd)


STOCKS = {}
for pid, lst in LIST.items():
    for k, _ in lst:
        if k in STOCKS:
            continue
        f = F_ALL[k]
        pts = f["pts"]
        q = [dict(l=qlabel(pts[i]["end"]), e=pts[i]["end"], r=pts[i]["rev"], o=pts[i].get("opi")) for i in f["idx"]]
        w = WK.get(k)
        STOCKS[k] = dict(
            n=ko_name(k), d=(DESC.get(k) or "")[:90], m=f["mkt"], sec=f["sect"], cap=round(f["cap"], 1),
            cur=f["cur"], pc=f["fc"].get("curPrice") or "",
            px=[f["px"][0], f["px"][1]] + [r1(v) for v in f["px"][2:8]],
            rs=f.get("rs"), spot=spot(f), ai=ai_tag(k), per=r1(f["per"]), pbr=r1(f["pbr"], 2), nx=NEXT.get(k, "")[:10] if NEXT.get(k, "9999") != "9999" else "",
            q=q, y=[r1(v) for v in f["yo"]], om=[r1(v) for v in f["om"]],
            w=[w[0], [round(x, 2) for x in w[1]]] if w else None,
            pv=(prev or {}).get(k, "......") if prev is not None else None)

HITS_OUT = {pid: [dict(k=k, g=r["g"], sc=r["sc"], m="".join(r["m"]), t=r["t"], st=r["st"]) for k, r in lst]
            for pid, lst in LIST.items()}
UNIV = {m: sum(1 for f in F_ALL.values() if f["mkt"] == m) for m in ("us", "jp", "hk")}
ALLCOUNT = {pid: {m: {"A": 0, "B": 0, "aA": 0, "aB": 0} for m in ("us", "jp", "hk")} for pid in HITS}
for pid, lst in HITS.items():
    for k, r in lst:
        c = ALLCOUNT[pid][k.split(":")[0]]
        c[r["g"]] += 1
        if ai_tag(k):
            c["a" + r["g"]] += 1
asof = max((f["px"][0] for f in F_ALL.values()), default=TODAY.isoformat())

DATA = dict(asof=asof, today=TODAY.isoformat(), prev=prev_day, univ=UNIV, counts=ALLCOUNT,
            patterns=PATTERNS, hits=HITS_OUT, stocks=STOCKS)
with open(os.path.join(HERE, "template.html"), encoding="utf-8") as fp:
    tpl = fp.read()
blob = json.dumps(DATA, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
html = tpl.replace("/*__DATA__*/null", blob)
with open(os.path.join(HERE, "index.html"), "w", encoding="utf-8") as fp:
    fp.write(html)
print("대상", UNIV, "· 화면 종목", len(STOCKS), "· index.html", len(html) // 1024, "KB")
for p in PATTERNS:
    c = ALLCOUNT[p["id"]]
    print(f"  {p['id']} {p['short']:<6}", {m: f"A{c[m]['A']}/B{c[m]['B']}" for m in c})
