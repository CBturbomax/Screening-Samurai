# -*- coding: utf-8 -*-
# 예약 실행은 .github/workflows/chain.yml 이어달리기로(GitHub schedule 이 이 레포에서 안 돎, 12/03).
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
GSITE = load("guide_site.json", {}) or {}
MON = (load("monthly_nums_jp.json", {}) or {}).get("codes", {})
DESC = merged("desc_ko_ai*.json", "ko")
try:                                                       # 사람이 쓴 한 줄(어닝사무라이 descriptions.py)이 AI 번역을 이긴다 — 어닝사무라이와 같은 순서
    from descriptions import DESC_KO
    DESC.update(DESC_KO)
except Exception:
    pass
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
    if mod and code in getattr(mod, "NAMES", {}):          # 이름만 적어 둔 사전(홍콩 거래소 약칭 -> 한글)
        return mod.NAMES[code]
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
             "us:VRT us:APH us:GLW us:JBL us:WDC us:STX us:NTAP us:PSTG us:P us:GEV us:ETN us:PWR us:CEG us:VST us:TLN "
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


def jp_old():
    """어닝사무라이 data/financials_jp_old.json — JPX 보관소 옛 결산단신의 **누계**를 분기로 되돌린다(어닝사무라이 jp_old_fin 과 같은 셈).
    stockanalysis 가 20분기까지만 줘서 그 앞(2018~)을 메운다."""
    raw = load("financials_jp_old.json", {}) or {}

    def months(a, b):
        return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) + 1
    out = {}
    for key, spans in raw.items():
        by_start = {}
        for span, row in spans.items():
            st, _, en = span.partition("/")
            if st and en and row.get("rev"):
                by_start.setdefault(st, []).append((en, row))
        q = {}
        for st, lst in by_start.items():
            lst.sort()
            prev = None
            for en, row in lst:
                m = months(st, en)
                if m == 3:
                    q[en] = dict(row)
                elif prev and months(st, prev[0]) == m - 3:
                    q[en] = {x: (row.get(x) - prev[1][x]) if row.get(x) is not None and prev[1].get(x) is not None else None
                             for x in ("rev", "opi")}
                prev = (en, row)
        pts = [{"end": en, "rev": q[en]["rev"], "opi": q[en].get("opi")} for en in sorted(q) if q[en].get("rev") and q[en]["rev"] > 0]
        if len(pts) >= 2:
            out[key] = {"points": pts}
    return out


FIN_JPOLD = jp_old()


def series_long(k, main):
    """차트용 긴 시계열: 고른 출처(main)에 다른 출처의 더 옛날 분기를 앞에 이어 붙인다(끝 날짜 ±20일이면 같은 분기)."""
    out = list(main)
    first = date.fromisoformat(out[0]["end"])
    for s_, _ in ((FIN_US.get(k), 3), (FIN_EM.get(k), 2), (FIN_SA.get(k), 1), (FIN_JPOLD.get(k), 0)):
        if not s_ or not s_.get("points"):
            continue
        old = [p for p in s_["points"] if p.get("rev") is not None and p.get("end")
               and (first - date.fromisoformat(p["end"])).days > 20]
        if old:
            have = {p["end"] for p in out}
            out = sorted([p for p in old if p["end"] not in have] + out, key=lambda p: p["end"])
            first = date.fromisoformat(out[0]["end"])
    return out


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
        # 12/14 무렵부터 어닝사무라이 연간 표에 올해 EPS 가 빠진 종목이 많다(stockanalysis 가 열 이름을 바꿈).
        # 그동안 미국 PER 이 통째로 비어 '살 만한 것'에서 미국이 0곳이 됐다(12/21). 올해 EPS 가 없으면
        # 올해 순이익 추정 ÷ 주식 수(같은 응답의 시총 ÷ 주가)로 옮긴다 — 둘 다 같은 자료의 값이라 지어 낸 숫자가 아니다.
        if e1 is None and cy.get("ni") and fc.get("mcap") and fc.get("price") and fc["price"] > 0:
            e1 = cy["ni"] / (fc["mcap"] / fc["price"])   # 주식 수 = 시총 ÷ 주가(둘 다 주가 통화) → 재무 통화 EPS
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
    sh = [(y["ni"] / y["eps"]) for y in act if y.get("ni") and y.get("eps") and y["ni"] > 0 and y["eps"] > 0
          and not y.get("ea")]                             # 조정 EPS(ea)로는 주식 수가 흔들려 자사주 판단에 안 쓴다
    if len(sh) >= 3 and sh[-3] > 0:
        sh2 = (sh[-1] / sh[-3] - 1) * 100

    # 일본: 회사 통기 예상 상향(최초 대비) / 월차 기존점
    # 회사 가이던스: 올해(아직 '실제'가 없는 결산기) 안에서 가장 처음 낸 값 → 가장 최근 값.
    # 영업이익 > EPS > 매출 순으로 있는 것을 쓴다. 한 번밖에 안 냈으면 판단하지 않는다.
    guide = None
    g = GSITE.get(k) or {}
    fys = sorted(x for x in g if not x.startswith("_") and "실제" not in g[x])
    if fys:
        stg = g[fys[-1]]
        seq = [stg[x] for x in ("최초", "1Q", "2Q", "3Q") if x in stg]
        for idx, nm in ((1, "영업이익 가이던스"), (2, "EPS 가이던스"), (0, "매출 가이던스")):
            vals = [v[idx] for v in seq if len(v) > idx and v[idx] is not None]
            if len(vals) >= 2 and vals[0] > 0:
                guide = ((vals[-1] / vals[0] - 1) * 100, nm)
                break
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
         checks=["시장 성장", "1등 체력", "매출 가속", "이익률 개선", "마진 유지"], ab=["성장", "1등", "가속", "이익률", "마진"]),
    dict(id=2, short="브랜드·확장", name="수요 폭발 브랜드 + 지역 확장",
         checks=["꾸준한 성장", "안정성", "가격 전가", "수요 확인", "내년 성장"], ab=["꾸준", "안정", "가격", "수요", "내년"]),
    dict(id=3, short="구조적 개선", name="트렌드·구조적 개선",
         checks=["매출 회복", "이익률 개선", "개선 연속", "이익 급증", "가이던스 상향"], ab=["회복", "이익률", "연속", "이익", "가이던스"]),
    dict(id=4, short="병목 해소", name="유통·공급 병목 해소",
         checks=["전엔 더딤", "1년 가속 폭", "두 분기 연속", "성장 크기", "마진 유지"], ab=["더딤", "가속", "연속", "크기", "마진"]),
    dict(id=5, short="단기 폭발", name="단기 폭발 트렌드",
         checks=["매출 폭발", "이익 폭발", "연속성", "꺾임 없음", "내년 성장"], ab=["매출", "이익", "연속", "안꺾임", "내년"]),
    dict(id=6, short="재평가", name="분사·구조조정·밸류업 재평가",
         checks=["저평가", "자사주(주식 수↓)", "ROE", "내년 이익", "가이던스 상향"], ab=["저평가", "자사주", "ROE", "내년", "가이던스"]),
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


CONS_RX = re.compile(r"소매|매장|의류|패션|화장품|뷰티|식품|음료|외식|레스토랑|식당|커피|장난감|완구|게임|캐릭터|애니메이션|"
                     r"엔터테인먼트|볼링|노래방|외식|신발|운동화|시계|스포츠용품|골프|아웃도어|가구|생활용품|잡화|애완|반려|여행|호텔|크루즈|피트니스|헬스장|"
                     r"retailer|restaurant|apparel|footwear|beverage|snack|cosmetic|skincare|toy|video game|"
                     r"fitness|cruise|hotel|fashion|小売|外食|食品|飲料|化粧品|玩具|ゲーム|衣料|靴|時計", re.I)
JP_CONS = {"小売業", "食品", "食料品", "繊維", "繊維製品", "その他製造", "その他製品"}
HK_CONS = {"Consumer Cyclical", "Consumer Defensive"}


def consumer(f):
    """소비재·브랜드 회사인가. 업종 꼬리표가 시장마다 제각각이라(나스닥이 랄프 로렌을 'Industrials'로 적는다)
    일본·홍콩은 업종, 미국은 회사 설명 낱말로 본다. 일본·홍콩도 설명에 소비재 낱말이 있으면 넣는다(산리오·카시오)."""
    txt = " ".join([DESC.get(f["k"], ""), DESC_RAW.get(f["k"], "")])
    if f["mkt"] == "jp" and f["sect"] in JP_CONS:
        return True
    if f["mkt"] == "hk" and f["sect"] in HK_CONS:
        return True
    return bool(CONS_RX.search(txt))


def screen(f, force=()):
    """패턴별 체크 5개(● ◐ ○ ?)와 숫자 한 토막, 단계.
    문턱(gate)은 '새 후보'를 찾을 때만 쓴다. force 에 든 패턴(자료에 실린 종목)은 문턱 없이 채점한다."""
    out = {}
    yo, om, od, oy = f["yo"], f["om"], f["od"], f["oy"]
    y4, y6 = last(yo, 4), last(yo, 6)
    cy, py = yo[-1], (yo[-2] if len(yo) > 1 else None)
    c4, b4 = clean(y4), clean(yo[-8:-4])
    a4 = statistics.mean(c4) if c4 else None
    a_b4 = statistics.mean(b4) if b4 else None
    commodity = f["sect"] in COMMODITY and not ai_tag(f["k"])
    growth_ok = f["sect"] not in FIN_SECT and not commodity and f["pts"][-1]["rev"] > 0 and not f["stale"]
    cons = consumer(f)
    gd = f["guide"]
    m_guide = mark(gd[0] if gd else None, lambda v: v >= 3, lambda v: v >= 0)
    t_guide = f"{gd[1]} {pct(gd[0])}" if gd else "가이던스 없음"
    run = 0
    for v in reversed(od):
        if v is not None and v > 0:
            run += 1
        else:
            break

    def pack(pid, marks, notes, stage):
        sc = sum(2 if m == F else 1 if m == H else 0 for m in marks)
        out[pid] = dict(sc=sc, m=marks, t=notes, st=stage)

    def on(pid, gate):
        return gate or pid in force

    # ① 커지는 시장을 독·과점
    if on(1, growth_ok and f["cap"] >= 5 and (cy or 0) >= 8):
        lead_cap = 30 if f["mkt"] == "us" else 10
        n10 = sum(1 for v in c4 if v >= 10)
        m1 = mark(n10 if len(c4) >= 4 else None, lambda v: v >= 4, lambda v: v >= 3)
        m2 = F if (f["cap"] >= lead_cap and (om[-1] or 0) >= 25) else H if (f["cap"] >= lead_cap or (om[-1] or 0) >= 25) else N
        prev3 = clean(yo[-4:-1])
        acc = cy - statistics.mean(prev3) if prev3 and cy is not None else None
        m3 = mark(acc, lambda v: v >= 0, lambda v: v >= -3)
        m4 = mark(od[-1], lambda v: v >= 1, lambda v: v >= -1)
        a, b = clean(om[-4:]), clean(om[-8:-4])
        dm = statistics.mean(a) - statistics.mean(b) if len(a) >= 3 and len(b) >= 3 else None
        m5 = mark(dm, lambda v: v >= 1, lambda v: v >= -1)
        pack(1, [m1, m2, m3, m4, m5],
             [" / ".join(pct(v) for v in y4), f"${f['cap']:.0f}B · 이익률 {pct(om[-1], False)}",
              f"{pct(cy)} (앞 평균 {pct(statistics.mean(prev3)) if prev3 else '–'})", pp(od[-1]), pp(dm)],
             stage_growth(yo))

    # ② 수요 폭발 브랜드 + 지역 확장
    if on(2, growth_ok and cons and (cy or 0) > 0):
        c6 = clean(y6)
        n5 = sum(1 for v in c6 if v >= 5)
        m1 = mark(n5 if len(c6) >= 4 else None, lambda v: v >= len(c6), lambda v: v >= len(c6) - 1)
        sd = statistics.pstdev(c6) if len(c6) >= 4 else None
        m2 = mark(sd, lambda v: v <= 5, lambda v: v <= 10)
        a, b = clean(om[-4:]), clean(om[-8:-4])
        dm = statistics.mean(a) - statistics.mean(b) if len(a) >= 3 and len(b) >= 3 else None
        m3 = mark(dm, lambda v: v >= 0, lambda v: v >= -1.5)
        if f["mon"]:
            pos = sum(1 for v in f["mon"]["v"] if v > 0)
            m4 = F if pos == len(f["mon"]["v"]) else H if pos >= len(f["mon"]["v"]) - 2 else N
            t4 = f"{f['mon']['metric']} {len(f['mon']['v'])}달 중 {pos}달 + ({pct(f['mon']['v'][-1])})"
        elif f["surp"]:
            pos = sum(1 for v in f["surp"] if v > 0)
            m4 = F if pos == len(f["surp"]) else H if pos >= len(f["surp"]) - 1 else N
            t4 = f"서프라이즈 {len(f['surp'])}번 중 {pos}번"
        else:
            m4, t4 = U, "–"
        m5 = mark(f["g_rev"], lambda v: v >= 8, lambda v: v >= 4)
        pack(2, [m1, m2, m3, m4, m5],
             [f"{len(c6)}분기 중 {n5}번 +5%↑", f"편차 {sd:.0f}%p" if sd is not None else "–", pp(dm), t4,
              f"내년 매출 {pct(f['g_rev'])}"], stage_growth(yo))

    # ③ 트렌드·구조적 개선 — 이익률이 좋아지는 소비재(재고 정리·정가 판매·인식 개선)
    if on(3, growth_ok and cons and od[-1] is not None and od[-1] >= 1 and (cy or -99) >= -5):
        rec = (cy - a_b4) if (cy is not None and a_b4 is not None) else None
        m1 = mark(rec, lambda v: v >= 3, lambda v: v >= -2)
        m2 = mark(od[-1], lambda v: v >= 3, lambda v: v >= 1)
        m3 = F if run >= 3 else H if run == 2 else N
        m4 = mark(oy[-1], lambda v: v >= 30, lambda v: v >= 10)
        st = "초입" if run <= 2 else "한창"
        if run >= 3 and len(clean(od[-3:])) == 3 and od[-1] < max(clean(od[-3:])) * 0.5:
            st = "후반"
        pack(3, [m1, m2, m3, m4, m_guide],
             [f"1년 전 평균 {pct(a_b4)} → {pct(cy)}", f"{pct(om[-1], False)} ({pp(od[-1])})", f"{run}분기 연속",
              pct(oy[-1]), t_guide], st)

    # ④ 유통·공급 병목 해소 — 더디던(또는 덜 빠르던) 매출이 1년 단위로 빨라짐
    if on(4, growth_ok and cons and (cy or 0) >= 10 and a4 is not None and a_b4 is not None and a4 - a_b4 >= 5):
        m1 = mark(a_b4, lambda v: v < 15, lambda v: v < 25)
        m2 = mark(None if a4 is None or a_b4 is None else a4 - a_b4, lambda v: v >= 15, lambda v: v >= 5)
        last2 = clean(yo[-2:])
        m3 = F if (a_b4 is not None and len(last2) == 2 and min(last2) >= a_b4 + 5) else H if (a_b4 is not None and last2 and last2[-1] >= a_b4 + 5) else N
        m4 = mark(cy, lambda v: v >= 20, lambda v: v >= 12)
        m5 = mark(od[-1], lambda v: v >= 0, lambda v: v >= -2)
        pack(4, [m1, m2, m3, m4, m5],
             [f"1년 전 평균 {pct(a_b4)}", f"{pct(a_b4)} → {pct(a4)}", " / ".join(pct(v) for v in last2), pct(cy), pp(od[-1])],
             "초입" if m3 != F else "한창")

    # ⑤ 단기 폭발 트렌드
    y3 = clean(last(yo, 3))
    if on(5, growth_ok and cons and y3 and max(y3) >= 20 and (om[-1] or -1) > 0):
        m1 = mark(cy, lambda v: v >= 30, lambda v: v >= 15)
        m2 = mark(oy[-1], lambda v: v >= 50, lambda v: v >= 20)
        m3 = mark(py, lambda v: v >= 30, lambda v: v >= 15)
        pk = max(clean(last(yo, 6)) or [0])
        m4 = U if cy is None else F if cy >= pk - 5 else H if cy >= 15 else N
        nx = f["g_eps"] if f["g_eps"] is not None else f["g_rev"]
        m5 = mark(nx, lambda v: v >= 15, lambda v: v >= 0)
        c4_ = clean(last(yo, 4))
        if cy is None or cy < 10 or cy < pk * 0.5:
            st = "꺾임"
        elif cy < pk - 5:
            st = "후반"
        elif sum(1 for v in c4_ if v >= 30) <= 2:
            st = "초입"
        else:
            st = "한창"
        pack(5, [m1, m2, m3, m4, m5],
             [pct(cy), pct(oy[-1]), f"직전 {pct(py)}", f"정점 대비 {pp(None if cy is None else cy - pk)}",
              (f"내년 EPS {pct(f['g_eps'])}" if f["g_eps"] is not None else f"내년 매출 {pct(f['g_rev'])}")], st)

    # ⑥ 분사·구조조정·밸류업 재평가 — 싸거나, 자사주로 주식 수가 줄거나
    cheap = (f["pbr"] is not None and f["pbr"] <= 1.5) or (f["per"] is not None and f["per"] <= 15)
    buyback = f["sh2"] is not None and f["sh2"] <= -4
    if on(6, (cheap or buyback) and f["cap"] >= 1):
        jp = f["mkt"] == "jp"
        m1 = F if ((f["pbr"] or 9) <= 1.0 or (f["per"] or 99) <= 10) else H if cheap else N
        m2 = mark(f["sh2"], lambda v: v <= (-4 if jp else -6), lambda v: v <= -2)
        m3 = mark(f["roe"], lambda v: v >= (8 if jp else 10), lambda v: v >= (5 if jp else 7))
        m4 = mark(f["g_eps"], lambda v: v >= 5, lambda v: v >= 0)
        r12 = f["px"][5]
        st = "" if r12 is None else "초입" if r12 < 10 else "한창" if r12 < 50 else "후반"
        cheap_t = " · ".join(x for x in [f"PBR {f['pbr']:.1f}" if f["pbr"] else "", f"PER {f['per']:.0f}" if f["per"] else ""] if x)
        pack(6, [m1, m2, m3, m4, m_guide],
             [cheap_t or "–", f"주식 수 2년 {pct(f['sh2'])}", f"{pct(f['roe'], False)}" if f["roe"] is not None else "–",
              f"내년 EPS {pct(f['g_eps'])}", t_guide], st)
    return out


# ───────────────────────── 실행 ─────────────────────────
MIN_CAP = {"us": 2.0, "jp": 0.5, "hk": 1.0}
# 자료(맨 처음 받은 6패턴 정리)에 실린 회사 + 패턴별 사례 — 언제나 따라간다
with open(os.path.join(HERE, "seeds.json"), encoding="utf-8") as fp:
    SEEDS = {int(p): v for p, v in json.load(fp).items()}
SEED_P = {}
for p, lst in SEEDS.items():
    for k, nm, gr in lst:
        SEED_P.setdefault(k, set()).add(p)
keys = sorted(set(PX) & (set(FIN_US) | set(FIN_SA) | set(FIN_EM)))
print("후보", len(keys))
F_ALL, HITS = {}, {p["id"]: [] for p in PATTERNS}
for k in keys:
    f = facts(k)
    if not f or (f["cap"] < MIN_CAP.get(f["mkt"], 1) and k not in SEED_P):
        continue
    F_ALL[k] = f

# 같은 회사 다른 주식(GOOG·GOOGL, HEI·HEI.A) — 하나만 남긴다
_seen = {}
for k in sorted(F_ALL, key=lambda k: (k not in SEED_P, -F_ALL[k]["cap"], len(k), k)):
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
    r3 = sorted((f["px"][3], k) for k, f in F_ALL.items() if f["mkt"] == mkt and f["px"][3] is not None)
    for i, (_, k) in enumerate(r3):                        # 최근 3개월만 본 상대강도 — 바닥에서 막 도는 종목은 RS 보다 이게 먼저 오른다
        F_ALL[k]["rs3"] = int(1 + 98 * i / max(1, len(r3) - 1))

for k, f in F_ALL.items():
    for pid, r in screen(f, SEED_P.get(k, ())).items():
        seed = pid in SEED_P.get(k, ())
        if seed or r["sc"] >= 8:                           # 자료 종목은 늘, 새 후보는 별 4개(10점 중 8점) 이상
            r["seed"] = seed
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


HIST_P = os.path.join(HERE, "data", "history.json")
try:
    with open(HIST_P, encoding="utf-8") as fp:
        HIST = json.load(fp)
except (OSError, ValueError):
    HIST = {}

# ───────────────────────── 특징 꼬리표 (회원님 기준) ─────────────────────────
# 성장 15%+ / 꾸준(4분기 평균 15%+, 최저 10%+) / 가속(1년 평균 +5%p, 또는 최근 분기 +5%p) /
# 턴어라운드(−3% 밑 역성장·적자에서 돌아섬) / 마진 개선·유지 / 주가 강함(RS 70+)
STAGE_KO = {"초입": "초기", "한창": "중기", "후반": "후기", "꺾임": "둔화"}


def traits(f):
    yo, om, od = f["yo"], f["om"], f["od"]
    cy = yo[-1]
    tr = []
    if cy is None:
        return tr
    c4, b4, prev3 = clean(last(yo, 4)), clean(yo[-8:-4]), clean(yo[-4:-1])
    if len(c4) == 4 and statistics.mean(c4) >= 15 and min(c4) >= 10:
        tr.append("꾸준")
    elif cy >= 15:
        tr.append("15%+")
    yr_acc = len(c4) >= 3 and len(b4) >= 3 and statistics.mean(c4) >= 10 and statistics.mean(c4) - statistics.mean(b4) >= 5
    q_acc = cy >= 10 and len(prev3) >= 2 and cy - statistics.mean(prev3) >= 5
    if yr_acc or q_acc:
        tr.append("가속")
    past, old_om = clean(yo[-8:-2]), clean(om[-8:-3])
    if cy >= 5 and (om[-1] or -1) > 0 and ((past and min(past) <= -3) or (old_om and min(old_om) < 0)):
        tr.append("턴어라운드")
    if od[-1] is not None and od[-1] >= -1:
        tr.append("마진 개선" if od[-1] >= 1 else "마진 유지")
    if (f.get("rs") or 0) >= 70:
        tr.append("주가 강함")
    return tr


STAR_OF = lambda sc: int(round(sc / 2 + 1e-9))           # 10점 → 별 5개(● 한 개 = 별 하나, ◐ 두 개 = 별 하나)
LIST = {}
for pid, lst in HITS.items():
    lst = sorted(lst, key=lambda x: (-x[1]["sc"], -(F_ALL[x[0]].get("rs") or 0)))
    keep, cnt = [], {}
    for k, r in lst:                                       # 새 후보는 패턴·시장마다 30개까지(자료 종목은 다)
        m = k.split(":")[0]
        if r.get("seed") or cnt.get(m, 0) < 30:
            keep.append((k, r))
            if not r.get("seed"):
                cnt[m] = cnt.get(m, 0) + 1
    LIST[pid] = keep

# ───────────────────────── 좋은 회사 한눈에 ─────────────────────────
# 명단(quality.json — 해자·과점이 뚜렷한 회사)에서 성장이 살아 있는 곳만 매일 다시 고른다. 패턴·별과는 따로 논다.
#   지금 성장 = 최근 분기 매출 +10% 이상(또는 4분기 평균 +9% 이상이고 최근 +5% 이상)
#   앞으로 성장 = 지금은 못 미쳐도 내년 매출 추정 +10% 이상(매출이 3% 넘게 줄고 있으면 +15% 이상)
#   주가가 먼저 = 성장은 아직인데 시장이 다시 보기 시작한 곳(명단에 있는 회사만). RS 50 이상이거나, 최근 3개월 주가가 오르면서 시장 상위 40%
# 명단에 없어도 고성장·고마진(4분기 평균·최근 매출 +15%, 영업이익률 20%, RS 60)이면 '새 후보'로 자동 추가한다.
ADJ = {}
if os.path.exists(os.path.join(HERE, "adjust.json")):
    with open(os.path.join(HERE, "adjust.json"), encoding="utf-8") as fp:
        ADJ = json.load(fp)
with open(os.path.join(HERE, "quality.json"), encoding="utf-8") as fp:
    _Q = json.load(fp)
Q_BAN = set(_Q.get("제외", []))
GROUPS = [g for g, v in _Q.items() if isinstance(v, dict)]
Q_LIST = {k: (GROUPS.index(g), why) for g in GROUPS for k, why in _Q[g].items()}
Q_CAP = {"us": 4.0, "jp": 1.0, "hk": 2.0}
Q_SKIP = re.compile("Energy|Basic Mater|Utilities|Real Estate|Financ|銀行|証券|保険|金融|不動産|鉱業|石油|鉄鋼|非鉄|海運|電力|ガス|パルプ|水産")


def growing(f):
    """1 = 지금 성장, 0 = 앞으로 성장, None = 둘 다 아님."""
    c4, cy, nx = clean(last(f["yo"], 4)), f["yo"][-1], f["g_rev"]
    if f["stale"] or cy is None or not c4:
        return None
    if cy >= 10 or (cy >= 5 and statistics.mean(c4) >= 9):
        return 1
    return 0 if nx is not None and nx >= (10 if cy >= -3 else 15) else None


def waking(f):
    """성장이 없어도 주가가 되고 있거나 막 돌아서는 중인가."""
    return not f["stale"] and (f["rs"] >= 50 or ((f["px"][3] or 0) > 0 and f.get("rs3", 0) >= 60))


def auto_group(k, f):
    """새 후보의 분야: 반도체·인프라 → 0, 플랫폼·소프트웨어 → 1, 제약·의료 → 2, 소비재 → 3, 나머지 → 4."""
    if ai_tag(k) in ("반도체", "인프라"):
        return 0
    if re.search("Health|医薬|精密", f["sect"]):
        return 2
    if consumer(f):
        return 3
    return 1 if re.search("Tech|Communication|情報|サービス", f["sect"]) else 4


GOOD = {}
for k, f in F_ALL.items():
    if f.get("rs") is None or f["px"][7] is None:
        continue
    now = growing(f)
    if now is None and k in Q_LIST and waking(f):
        now = 2
    if now is None:
        continue
    if k in Q_LIST:
        GOOD[k] = [*Q_LIST[k], now]
        continue
    c4, m4 = clean(last(f["yo"], 4)), clean(last(f["om"], 4))
    if (k not in Q_BAN and not Q_SKIP.search(f["sect"]) and len(c4) == 4 and len(m4) >= 3 and f["cap"] >= Q_CAP[f["mkt"]]
            and f["rs"] >= 60 and c4[-1] >= 15 and statistics.mean(c4) >= 15 and max(c4) < 200 and statistics.median(m4) >= 20
            and k not in (ADJ.get("인수") or {})):
        GOOD[k] = [auto_group(k, f), "", now]
KEYS = sorted({k for pid, lst in LIST.items() if pid != 6 for k, _ in lst} | set(GOOD))   # ⑥ 재평가는 화면 어디에도 안 쓴다
snap = {}
for pid, lst in LIST.items():
    for k, r in lst:
        cur = snap.get(k, "000000")
        snap[k] = cur[:pid - 1] + str(STAR_OF(r["sc"])) + cur[pid:]
HIST[TODAY.isoformat()] = snap
HIST = {d: HIST[d] for d in sorted(HIST)[-120:]}
os.makedirs(os.path.dirname(HIST_P), exist_ok=True)
with open(HIST_P, "w", encoding="utf-8") as fp:
    json.dump(HIST, fp, ensure_ascii=False, separators=(",", ":"))


def r1(v, nd=1):
    return None if v is None else round(v, nd)


KRW = RATES.get("KRW") or 1350.0


def fy_table(k, f):
    """어닝사무라이 상세창의 연간 표 — 직전·당해·차기·차차기 매출·영업이익·순이익(억 원 환산)과 PER·PBR·PSR.
    무료 컨센서스가 주는 만큼만 채운다. 없는 칸은 None."""
    fc = f["fc"]
    ys = fc.get("years") or []
    cp, cf = fc.get("curPrice"), fc.get("curFin") or fc.get("curPrice")
    if not ys or not fc.get("mcap") or not cp or not fx(cp) or not fx(cf):
        return None
    act = [dict(y) for y in ys if not y.get("est")]
    est = [dict(y) for y in ys if y.get("est")]
    # 결산은 끝났지만 아직 발표 전인 해는 소스가 실적으로 적는데 숫자는 추정 평균이다 — 천 단위로 안 떨어지면 추정으로 돌린다.
    if act and act[-1]["end"] >= (TODAY - timedelta(days=120)).isoformat():
        r = act[-1].get("rev")
        if r is not None and abs(r - round(r / 1000) * 1000) > 0.5:
            est.insert(0, act.pop())
    if not act:
        return None
    c0 = act[-1]
    c1 = est[0] if est else {"end": None}
    base = c1.get("end") or c0["end"]
    y0 = int(base[:4]) + (0 if c1.get("end") else 1)
    nxt = fc.get("next") or {}
    shares = (c1["ni"] / c1["eps"]) if c1.get("ni") and c1.get("eps") else (fc["mcap"] / fc["price"] if fc.get("price") else None)
    c2 = {"end": f"{y0 + 1}{base[4:]}", "rev": nxt.get("rev"), "opi": None,
          "ni": nxt["eps"] * shares if nxt.get("eps") is not None and shares else None}
    c3 = {"end": f"{y0 + 2}{base[4:]}", "rev": None, "opi": None, "ni": None}
    cols = [c0, c1, c2, c3]
    for yr, rv, op, ni, *_ in (fc.get("by") or []):
        for c in cols[1:]:
            if c.get("end") and int(c["end"][:4]) == yr:
                if c is c1:
                    c.setdefault("opi", None)
                    if c.get("opi") is None:
                        c["opi"] = op
                else:
                    c["rev"] = rv if rv is not None else c.get("rev")
                    c["opi"] = op if op is not None else c.get("opi")
                    c["ni"] = ni if ni is not None else c.get("ni")
    # 일본: 당해 칸이 비면 회사 가이던스로(결산월이 같을 때만)
    g = GSITE.get(k) or {}
    if f["mkt"] == "jp" and c1.get("end"):
        stg = g.get(c1["end"][:7])
        if stg:
            v = next((stg[x] for x in ("3Q", "2Q", "1Q", "최초") if x in stg), None)
            if v:
                for i, key in enumerate(("rev", "opi", "ni")):
                    if c1.get(key) is None and len(v) > i:
                        c1[key] = v[i]
    kr = KRW / fx(cf)                                     # 재무 통화 1단위 = ? 원
    mfin = fc["mcap"] * fx(cf) / fx(cp)                   # 시총을 재무 통화로
    eok = lambda v: None if v is None else round(v * kr / 1e8)
    ratio = lambda a, b: None if not b else ("적자" if b < 0 else round(a / b, 1))
    names = ["직전년도", "당해년도", "차기년도", "차차기년도"]
    return dict(
        cap=round(f["cap"] * 1e9 * KRW),
        c=[dict(n=names[i], e=(c.get("end") or "")[:7], r=eok(c.get("rev")), o=eok(c.get("opi")), ni=eok(c.get("ni")),
                per=ratio(mfin, c.get("ni")), psr=ratio(mfin, c.get("rev")),
                pbr=(ratio(fc["mcap"], fc.get("equity")) if i == 0 and fc.get("equity") else None))
           for i, c in enumerate(cols)])


# 첫머리 회사 이름 떼기 — 어닝사무라이 build.py drop_name_lead 그대로(제목에 이름이 있으니 설명에 또 안 쓴다)
_LEAD = re.compile(r"^([^.。]{1,30})[.。]\s+(?=\S)")
_NAME_SUF = re.compile(r"(홀딩스|그룹|지주|주식회사|㈜|HD|홍콩 상장분|DR|\s|[()（）·\-&.,])")
_LEAD_NOT_NAME = {"철강", "리튬", "페인트", "사모펀드", "사모펀드·보험", "연금(어뉴이티)·생명보험사", "운동화·운동복",
                  "인쇄회로기판(PCB)", "장기요양보험", "하드디스크(HDD)"}


def drop_name_lead(desc, names):
    m = _LEAD.match(desc or "")
    if not m:
        return desc
    first = m.group(1).strip()
    if first in _LEAD_NOT_NAME or len(first) > 24:
        return desc
    rest = desc[m.end():]
    if " " not in first:
        return rest
    a = _NAME_SUF.sub("", re.sub(r"\(.*?\)", "", first)).lower()
    for nm in names:
        b = _NAME_SUF.sub("", nm or "").lower()
        if b and len(a) >= 2 and (a in b or b in a):
            return rest
    return desc


# 어닝사무라이에 사람이 쓴 한 줄이 없는 종목 — AI 번역은 구구절절해서 여기서 손으로 쓴다(회원님 12/03 "짜치잖아").
# 규칙은 어닝사무라이 descriptions.py 와 같다: 무엇을 파는지 먼저, 한 줄, 아는 것만.
DESC_HERE = {
    "hk:00020": "AI 소프트웨어(얼굴·영상 인식, 대형언어모델)와 AI 연산 클라우드.",
    "hk:00325": "조립 장난감·캐릭터 블록 장난감.",
    "hk:00425": "자동차 외장 부품(트림·배터리 케이스).",
    "hk:00666": "전기차·에너지저장장치(ESS)용 리튬이온 배터리.",
    "hk:01112": "호주 비타민 '스위스(Swisse)'와 분유·반려동물 사료.",
    "hk:01114": "BMW 중국 합작사(화천BMW) 지분이 이익의 대부분.",
    "hk:01626": "전자담배.",
    "hk:01768": "중국 소도시 저가 과자·간식 할인점 체인.",
    "hk:01801": "항암 항체 신약(PD-1 '티비트').",
    "hk:01888": "인쇄회로기판(PCB)용 적층판(CCL).",
    "hk:02269": "바이오 의약품 위탁 개발·생산(CDMO).",
    "hk:06862": "훠궈(중국식 샤브샤브) 식당 체인.",
    "hk:06951": "통신망·데이터센터용 광케이블·전선.",
    "hk:07618": "징둥의 기업 구매(공구·산업용품) 쇼핑몰.",
    "hk:09690": "자동차 정비·타이어 교체 체인(앱 예약).",
    "jp:2220": "쌀과자. 가키노타네·해피턴.",
    "jp:247A": "AI로 기획한 화장품·미용기기를 온라인으로 판다.",
    "jp:2531": "소주·청주(쇼치쿠바이)·미림, 그리고 유전자 연구용 시약.",
    "jp:2585": "PB 생수·차·탄산음료를 싸게 대량 생산해 마트에 납품.",
    "jp:2590": "자판기 캔커피·음료.",
    "jp:2593": "녹차 음료 '오이오차'.",
    "jp:2681": "중고 옷·전자기기 매장 '세컨드 스트리트'.",
    "jp:2705": "일본식 백반 정식집 '오토야'.",
    "jp:2780": "명품 중고 매입·판매(시계·가방·보석).",
    "jp:3046": "안경 체인 'JINS'.",
    "jp:3091": "샐러드바가 있는 스테이크 레스토랑 체인.",
    "jp:3382": "세븐일레븐 편의점.",
    "jp:3549": "드러그스토어 체인(약국 겸업).",
    "jp:3612": "여성복 브랜드(백화점·쇼핑몰 매장).",
    "jp:3660": "화장품 리뷰 사이트 '앳코스메'와 화장품 매장.",
    "jp:3791": "애니메이션 제작(진격의 거인 등)과 판권 수입.",
    "jp:4293": "인터넷 광고 대행.",
    "jp:4343": "쇼핑몰 안 실내 오락실·키즈 놀이터 '몰리판타지'.",
    "jp:5032": "버추얼 유튜버(니지산지) 소속사. 굿즈·공연·광고.",
    "jp:5253": "버추얼 유튜버(홀로라이브) 소속사. 굿즈·공연·광고.",
    "jp:5423": "전기로 철강(H형강·강판).",
    "jp:6036": "자동차 유리막 코팅제와 코팅 시공점.",
    "jp:6238": "스티커 사진기(프리쿠라).",
    "jp:6432": "미니 굴착기·트랙로더. 대부분 미국·유럽에 판다.",
    "jp:7085": "여성 전용 30분 순환운동 헬스장 '커브스'.",
    "jp:7453": "무인양품(MUJI). 생활용품·옷·식품.",
    "jp:7458": "노래방 기계(DAM)와 노래방 매장 '빅에코'.",
    "jp:7532": "할인점 '돈키호테'.",
    "jp:7581": "저가 이탈리안 패밀리 레스토랑 '사이제리야'.",
    "jp:7611": "저가 중화요리·라멘집 '히다카야'.",
    "jp:7731": "카메라와 반도체 노광장비.",
    "jp:7803": "트레이딩 카드 게임과 신일본프로레슬링.",
    "jp:7826": "백금·이리듐 가공품(반도체·유리 공정용 도가니·센서).",
    "jp:7832": "건담·드래곤볼 장난감·게임·캐릭터 상품.",
    "jp:7839": "고급 오토바이 헬멧.",
    "jp:7846": "필기구(지워지는 볼펜 '프릭션', 만년필).",
    "jp:7956": "젖병·육아용품.",
    "jp:7966": "접착 라벨·필름과 반도체 공정용 테이프.",
    "jp:8016": "의류 브랜드(23구·조셉 등).",
    "jp:8267": "대형 마트·쇼핑몰 '이온'과 카드·은행.",
    "jp:8282": "가전 양판점(도쿄 근교).",
    "jp:8591": "리스·보험·부동산·자산운용을 하는 금융 그룹.",
    "jp:9075": "기업 화물 트럭 운송.",
    "jp:9279": "이에케이 라멘 체인 '마치다쇼텐'.",
    "jp:9401": "TV 방송(TBS)과 아카사카 부동산.",
    "jp:9602": "영화 제작·배급(고질라)과 영화관, 부동산.",
    "jp:9627": "조제약국 체인과 화장품 매장 '아인즈&토르페'.",
    "jp:9722": "호텔(워싱턴호텔·친잔소)과 결혼식장.",
    "us:BRBR": "단백질 쉐이크 '프리미어 프로틴'.",
    "us:BRCC": "커피 원두·캔커피 '블랙 라이플'.",
    "us:CBRL": "시골풍 가정식 식당과 기념품 가게 체인.",
    "us:HLF": "단백질 쉐이크·영양제를 다단계로 판다.",
    "us:MAMA": "마트 반찬 코너 조리식품(미트볼 등).",
    "us:SG": "샐러드 패스트푸드 체인.",
    "us:TNDM": "당뇨병 인슐린 펌프.",
    "us:TPB": "니코틴 파우치·말아 피우는 담배 종이(잭잭).",
    "us:WWW": "신발 브랜드(메렐·사코니·울버린).",
}
# 어닝사무라이 한 줄 중에서도 뭘 파는지 안 보이는 것(회사 소개문 투) — 여기서 고쳐 쓴다(이게 이긴다)
DESC_FIX = {
    "hk:06699": "투명 치아교정 장치(중국 1위).",
    "hk:09992": "라부부·몰리 등 아트토이 피규어(블라인드박스).",
    "jp:543A": "트럭·버스(히노자동차·미쓰비시후소).",
    "us:AGYS": "호텔·카지노용 객실관리·계산대 소프트웨어.",
    "us:AEO": "청바지 '아메리칸이글'과 속옷 '에어리'.",
    "us:AMBP": "음료 알루미늄캔.",
    "us:AMP": "자산관리 상담(재무설계사)과 연금·보험.",
    "us:ASO": "미국 남부 스포츠·아웃도어 용품 매장.",
    "us:AXP": "프리미엄 신용카드. 연회비와 결제 수수료로 번다.",
    "us:BAH": "미국 정부·국방 IT 컨설팅.",
    "us:CCK": "음료 알루미늄캔.",
    "us:CELH": "에너지 음료 '셀시어스'. 펩시가 유통.",
    "us:CHA": "중국 프리미엄 밀크티 체인 '차지'.",
    "us:CMCSA": "케이블TV·인터넷과 NBC·유니버설(영화·테마파크).",
    "us:COCO": "코코넛 워터 '비타코코'.",
    "us:COLM": "아웃도어 의류 '컬럼비아'.",
    "us:COTY": "향수(구찌·버버리 등 라이선스)와 색조화장품.",
    "us:DECK": "어그 부츠와 호카 러닝화.",
    "us:EEFT": "ATM 운영과 해외송금(리아).",
    "us:ESTA": "가슴 보형물.",
    "us:FIGS": "의료진 수술복(스크럽) 온라인 직판.",
    "us:FRPT": "냉장 반려동물 사료.",
    "us:GEV": "가스터빈·전력망 장비·풍력터빈.",
    "us:GM": "픽업트럭·SUV.",
    "us:HAS": "보드게임·완구와 카드게임 '매직: 더 개더링'.",
    "us:HAYW": "수영장 펌프·필터 장비.",
    "us:HNI": "사무용 가구와 벽난로.",
    "us:HOG": "오토바이 '할리데이비슨'.",
    "us:KSS": "미국 중저가 백화점 체인.",
    "us:LEVI": "청바지 '리바이스'.",
    "us:LIND": "남극·갈라파고스 탐험 크루즈.",
    "us:MCO": "신용평가와 금융 데이터.",
    "us:MMM": "산업용 테이프·필터·안전장비 등 소재 제품.",
    "us:MOH": "저소득층 공공의료보험(메디케이드) 위탁 운영.",
    "us:NIQ": "소비재 판매 데이터 시장조사(닐슨).",
    "us:PM": "말보로(미국 밖)와 가열담배 '아이코스'·니코틴 파우치 '진'.",
    "us:PTON": "실내 자전거·러닝머신과 온라인 운동 수업 구독.",
    "us:SPNT": "재보험·특수보험.",
    "us:STLD": "전기로 철강.",
    "us:TSM": "반도체 위탁생산(파운드리) 세계 1위.",
    "us:UHS": "미국 종합병원·정신병원 운영.",
    "us:UTZ": "감자칩·프레첼 등 짭짤한 스낵.",
    "us:VIA": "도시·교통기관용 대중교통 배차·운행 소프트웨어.",
    "us:VRSN": ".com·.net 도메인 등록 관리(독점).",
    "us:WEX": "법인 주유카드와 기업 결제.",
    "us:WING": "치킨윙 체인. 대부분 가맹점.",
    "us:YOU": "공항 보안검색 빠른 통과 서비스(신원 인증).",
}
DESC.update(DESC_HERE)
try:
    DESC.update(DESC_KO)
    DESC_KO_SET = set(DESC_KO) - set(DESC_FIX)
except NameError:
    DESC_KO_SET = set()
DESC.update(DESC_FIX)
DESC_HERE = {**DESC_HERE, **DESC_FIX}              # 손으로 쓴 것은 이름 떼기를 안 한다


def short_desc(t, cap=90):
    """한 줄로. 길면 문장 끝(. ) 에서 자르고, 그래도 길면 글자 수로."""
    t = " ".join(t.split())
    if len(t) <= cap:
        return t
    cut = t[:cap].rfind(". ")
    return t[:cut + 1] if cut >= 25 else t[:cap - 1] + "…"


STOCKS = {}
if True:
    for k in KEYS:
        f = F_ALL[k]
        pts = f["pts"]
        # 어닝사무라이 실적 차트와 같은 모양: 1Q18 부터 최대 36분기(전년비 계산용으로 앞 4개 더)
        # 1Q18 부터 전부. YoY 는 전체 시계열에서 1년 전 같은 분기를 날짜로 찾아 미리 계산해 둔다(첫 칸이 비지 않게)
        lp = series_long(k, pts)
        fp = [[qlabel(p["end"]), p["rev"], p.get("opi"), p["end"], r1(yoy_of(lp, i))]
              for i, p in enumerate(lp) if p["end"] >= "2018-01-15"]
        gaps = [(date.fromisoformat(pts[i]["end"]) - date.fromisoformat(pts[i - 1]["end"])).days for i in range(max(1, len(pts) - 6), len(pts))]
        freq = "H" if gaps and statistics.median(gaps) > 150 else "Q"
        src = "sec" if k in FIN_US and FIN_US[k].get("points") and FIN_US[k]["points"][-1]["end"] == pts[-1]["end"] else ("em" if k in FIN_EM else "sa")
        w = WK.get(k)
        STOCKS[k] = dict(
            n=ko_name(k), d=short_desc(DESC.get(k) if k in DESC_HERE and k not in DESC_KO_SET else drop_name_lead(DESC.get(k) or "", (ko_name(k),))), m=f["mkt"], sec=f["sect"], cap=round(f["cap"], 1),
            cur=f["cur"], pc=f["fc"].get("curPrice") or "",
            px=[f["px"][0], f["px"][1]] + [r1(v) for v in f["px"][2:8]],
            rs=f.get("rs"), spot=spot(f), ai=ai_tag(k), per=r1(f["per"]), pbr=r1(f["pbr"], 2), nx=NEXT.get(k, "")[:10] if NEXT.get(k, "9999") != "9999" else "",
            tr=traits(f))
        if k in GOOD:                                      # [분야 번호, 왜 좋은 회사, 지금 성장 1/앞으로 0/주가가 먼저 2, 최근 분기 매출 YoY, 영업이익률, 내년 매출 증가율]
            STOCKS[k]["q"] = GOOD[k] + [r1(f["yo"][-1]), r1(f["om"][-1]), r1(f["g_rev"])]

# ── 살 만한 것: 시장 안에서 상대 비교한 매력도(0~100) ──
# 별 4개 이상 패턴이 하나라도 있고, 이익이 나고(PER 이 있고), 최근 매출이 늘고 있는 종목만 줄 세운다.
# 주가 힘(RS − 고점 대비 낙폭) 40 · 성장 20 · 싸다(PER ÷ 성장률) 15 · 마진 10 · 패턴 별 15 — 각 항목은 같은 시장 안 순위(백분위).
# 주가가 센 종목 위주로 매일 갈아 끼운다(RS 60 미만·고점 대비 −25% 넘게 빠진 종목은 아예 뺀다).
# 거품 거르기: 인수로 부푼 매출 성장은 인수 뒤끼리 비교한 성장만 쓰고, 이익률은 최근 4분기 평균으로 본다(한 분기 일회성 무시).
# ⑥ 재평가 별은 세지 않는다(회원님 2026-12-25 — 가치주는 안 산다).
BEST = {}
for pid, lst in LIST.items():
    if pid == 6:
        continue
    for k, r in lst:
        BEST.setdefault(k, []).append(STAR_OF(r["sc"]))


def m_and_a(k, f):
    """인수 합병 의심: 매출이 한 분기에 계단처럼 뛰고(작년 같은 분기보다 20%p 넘게 더 뛰고)
    그 뒤 YoY 가 계속 높게 붙어 있는데(전부 20% 이상, 계단 전 평균보다 25%p 이상 높음)
    이익률은 오르지 않았다(계단 뒤 평균 − 계단 전 평균 < 2%p) = 남의 매출을 사 온 것.
    이익률까지 오른 급성장(메모리·AI 등)은 본업 성장으로 보고 건드리지 않는다.
    손으로 적은 adjust.json '인수' 목록도 같이 본다.
    돌려주는 값: (계단 위치(pts 번호) 또는 None, 1년 전 간격 — 분기 4 · 반기 2)."""
    pts = f["pts"]
    n = len(pts)
    lag = 2 if n >= 2 and (date.fromisoformat(pts[-1]["end"]) - date.fromisoformat(pts[-2]["end"])).days > 150 else 4
    a_ = (ADJ.get("인수") or {}).get(k)
    if a_:                                                 # 공시로 확인한 인수: 처음 합쳐진 분기부터 계단으로 본다
        q0 = a_["분기"] if isinstance(a_, dict) else ""
        return next((i for i, p in enumerate(pts) if p["end"][:7] >= q0), max(0, n - lag)), lag
    rv = [p.get("rev") for p in pts]
    q = lambda i: (rv[i] / rv[i - 1] - 1) * 100 if i >= 1 and rv[i] and rv[i - 1] and rv[i - 1] > 0 else None
    for i in range(max(lag + 1, n - 6), n):
        a, b = q(i), q(i - lag)
        if a is None or b is None or a - b < (20 if i < n - 1 else 35):   # 가장 최근 분기 한 번뿐이면 더 크게 뛰어야 인수로 본다
            continue
        post_y = [yoy_of(pts, j) for j in range(i, n)]
        pre_y = clean([yoy_of(pts, j) for j in range(max(0, i - lag), i)])
        post_m = clean([opm(pts[j]) for j in range(i, n)])
        pre_m = clean([opm(pts[j]) for j in range(max(0, i - lag), i)])
        if None in post_y or not pre_y or not post_m or not pre_m:
            continue
        if min(post_y) >= 20 and statistics.mean(post_y) - statistics.mean(pre_y) >= 25 \
                and statistics.mean(post_m) - statistics.mean(pre_m) < 2:
            return i, lag
    return None, lag




def pctl(vals, hi=True):
    ks = [k for k, v in vals.items() if v is not None]
    ks.sort(key=lambda k: vals[k] if hi else -vals[k])
    n = len(ks)
    return {k: int(round(100 * i / max(1, n - 1))) for i, k in enumerate(ks)}


RS_MIN, DD_MAX = 60, 25
for m in ("us", "jp", "hk"):
    pool = {}
    for k, S in STOCKS.items():
        f = F_ALL[k]
        st4 = [x for x in BEST.get(k, []) if x >= 4]
        c4 = clean(last(f["yo"], 4))
        if S["m"] != m or not st4 or not f["per"] or f["per"] <= 0 or len(c4) < 3 or (f["yo"][-1] or -99) < 5:
            continue
        # 주가가 센 종목만: RS 60 이상이고 52주 고점에서 25% 넘게 빠지지 않은 것. 주가가 바뀌면 목록도 매일 갈아 끼워진다.
        if (f.get("rs") or 0) < RS_MIN or abs(f["px"][7] or 0) > DD_MAX:
            continue
        g4 = statistics.mean(c4)
        gr = f["g_eps"] if f["g_eps"] is not None else g4
        # 인수로 부푼 성장: 인수 전·후가 섞인 YoY 는 버리고, 양쪽 다 인수 뒤인 분기만 쓴다. 2개 미만이면 줄 세우지 않는다.
        step, lag = m_and_a(k, f)
        if step is not None:
            n_ = len(f["pts"])
            ok = clean([y for i, y in zip(range(n_ - len(f["yo"]), n_), f["yo"]) if i - lag >= step])
            if len(ok) < 2:
                S["ma"] = 1
                continue
            g4 = statistics.mean(ok)
            gr = min(gr, g4)
            S["ma"] = 1
        # 일회성 이익: 한 분기만 튄 이익률이 점수를 끌어올리지 않게 최근 4분기 평균·중앙값으로 본다.
        # 공시로 확인한 일회성 분기(adjust.json)는 이익률 계산에서 아예 뺀다(그 분기와 1년 뒤 분기의 '전년 대비 변화'도).
        n_ = len(f["pts"])
        ends = [p["end"][:7] for p in f["pts"]]
        o_ = (ADJ.get("일회성") or {}).get(k) or {}
        amt = o_.get("금액") or {}                          # 금액을 아는 일회성: 그 분기 영업이익에서 빼고(손실이면 더하고) 다시 잰다
        bad = set(o_.get("분기", [])) - set(amt)            # 금액을 모르는 일회성: 그 분기를 통째로 뺀다
        badi = {i for i, e in enumerate(ends) if e in bad}
        om_l, od_l = f["om"], f["od"]
        if amt:
            pa = [dict(p) for p in f["pts"]]
            for p_ in pa:
                v_ = amt.get(p_["end"][:7])
                # 이익이 그 분기 영업이익보다 크면 데이터 쪽 영업이익엔 애초에 안 들어간 것 -> 손대지 않는다
                if v_ is not None and p_.get("opi") is not None and not (v_ > 0 and v_ >= p_["opi"]):
                    p_["opi"] = p_["opi"] - v_
            om_l = [opm(pa[i]) for i in range(n_ - len(f["om"]), n_)]
            od_l = [opm_delta(pa, i) for i in range(n_ - len(f["od"]), n_)]
        keep = lambda xs, yr=False: [x for i, x in zip(range(n_ - len(xs), n_), xs)
                                     if x is not None and i not in badi and not (yr and i - lag in badi)]
        od4, om4 = keep(od_l, True)[-4:], keep(om_l)[-4:]
        if o_.get("매출") and badi:                          # 일회성이 매출로 잡혔으면 성장률에서도 뺀다
            g_ok = keep(f["yo"], True)[-4:]
            if len(g_ok) >= 2:
                g4 = statistics.mean(g_ok)
        mg = (statistics.mean(od4) if od4 else 0) + 0.2 * (statistics.median(om4) if om4 else 0)
        pool[k] = dict(g=min(g4, 50) + (0 if step is not None else (8 if "꾸준" in S["tr"] else 0) + (5 if "가속" in S["tr"] else 0)) + (3 if f["guide"] and f["guide"][0] > 0 else 0),
                       peg=f["per"] / max(5.0, min(gr, 60.0)), rs=(f.get("rs") or 0) - 0.8 * abs(f["px"][7] or 0),   # 주가 힘: RS 에서 52주 고점 대비 낙폭을 뺀다
                       mg=mg,
                       pt=max(st4) + 0.5 * (len(st4) - 1), g4=g4, om=f["om"][-1], gr=gr)
    G, V, R, M, P = (pctl({k: v[x] for k, v in pool.items()}, hi) for x, hi in
                     (("g", True), ("peg", False), ("rs", True), ("mg", True), ("pt", True)))
    for k, v in pool.items():
        sc = round(.20 * G[k] + .15 * V[k] + .40 * R[k] + .10 * M[k] + .15 * P[k])
        STOCKS[k]["b"] = [sc, G[k], V[k], R[k], M[k], P[k], r1(v["g4"]), r1(v["om"]), r1(v["gr"])]

# 살 만한 것 카드의 1년 주가 선: 주간 종가 53개(52주 전 ~ 최근 종가). 처음과 끝의 비율이 화면에 적는 1년 수익률(px[5])과 같다.
# 그림용이라 그 사이 최저 0 · 최고 100 으로 맞춰 싣는다. 1년이 안 된 종목은 있는 주만.
for k, S in STOCKS.items():
    c = clean(WK[k][1][-53:]) if S.get("b") and WK.get(k) else []
    if len(c) > 1 and max(c) > min(c):
        S["w"] = [round(100 * (v - min(c)) / (max(c) - min(c))) for v in c]

# 살 만한 것: 손으로 적은 '사야 하는 이유' 한 줄 (reasons.json)
_RP = os.path.join(HERE, "reasons.json")
if os.path.exists(_RP):
    with open(_RP, encoding="utf-8") as fp:
        REASON = json.load(fp)
    for k in STOCKS:
        if REASON.get(k):
            STOCKS[k]["y"] = REASON[k]

# 살 만한 것 목록(화면과 같은 규칙: 시장·AI 구분별 30개, '전체'에선 AI 10개까지)을 날짜별로 남겨 어제와 비교한다.
BEST4 = {k for k, v in BEST.items() if max(v) >= 4}
_wp = sorted((k for k, S in STOCKS.items() if S.get("b") and k in BEST4), key=lambda k: -STOCKS[k]["b"][0])
W_TODAY = set()
for _m in ("all", "us", "jp", "hk"):
    for _a in ("all", "ai", "non"):
        _na, _ks = 0, []
        for k in _wp:
            S = STOCKS[k]
            if (_m != "all" and S["m"] != _m) or (_a == "ai" and not S.get("ai")) or (_a == "non" and S.get("ai")):
                continue
            if len(_ks) >= 30:
                break
            if _a == "all" and S.get("ai"):
                _na += 1
                if _na > 10:
                    continue
            _ks.append(k)
        W_TODAY |= set(_ks)
W_P = os.path.join(HERE, "data", "watch.json")
WH = {}
if os.path.exists(W_P):
    with open(W_P, encoding="utf-8") as fp:
        WH = json.load(fp)
_wd = sorted(d for d in WH if d < TODAY.isoformat())
W_PREV_DAY = _wd[-1] if _wd else None
W_PREV = WH.get(W_PREV_DAY) if W_PREV_DAY else None
WH[TODAY.isoformat()] = sorted(W_TODAY)
WH = {d: WH[d] for d in sorted(WH)[-60:]}
with open(W_P, "w", encoding="utf-8") as fp:
    json.dump(WH, fp, ensure_ascii=False, separators=(",", ":"))

UNIV = {m: sum(1 for f in F_ALL.values() if f["mkt"] == m) for m in ("us", "jp", "hk")}
asof = max((f["px"][0] for f in F_ALL.values()), default=TODAY.isoformat())

HITS_OUT = {pid: [dict(k=k, s=STAR_OF(r["sc"])) for k, r in lst] for pid, lst in LIST.items() if pid != 6}
# 위 검색칸이 찾는 종목: 실적이 있는 세 시장 종목 전부, 시총 큰 순. 한 줄 = 시장 첫 글자+코드|이름|영문 이름
_nm = lambda t: " ".join((t or "").replace("|", " ").split())
FIND = []
for k in sorted(F_ALL, key=lambda k: -F_ALL[k]["cap"]):
    ko, en = _nm(ko_name(k)), _nm((FC.get(k) or {}).get("name"))
    FIND.append(k[0] + k[3:] + "|" + ko + ("|" + en if en and en != ko else ""))
DATA = dict(asof=asof, today=TODAY.isoformat(), groups=GROUPS, wprev=W_PREV, wprevd=W_PREV_DAY,
            patterns=[dict(id=p["id"], short=p["short"]) for p in PATTERNS if p["id"] != 6],
            hits=HITS_OUT, stocks=STOCKS, names="\n".join(FIND))
with open(os.path.join(HERE, "template.html"), encoding="utf-8") as fp:
    tpl = fp.read()
blob = json.dumps(DATA, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
html = tpl.replace("/*__DATA__*/null", blob)
with open(os.path.join(HERE, "index.html"), "w", encoding="utf-8") as fp:
    fp.write(html)
from collections import Counter
print("대상", UNIV, "· 화면 종목", len(STOCKS), "· index.html", len(html) // 1024, "KB")
print("좋은 회사", len(GOOD), {g: sum(1 for v in GOOD.values() if v[0] == i) for i, g in enumerate(GROUPS)},
      "· 새 후보", [ko_name(k) for k, v in GOOD.items() if not v[1]])
print("주가가 먼저", [ko_name(k) for k, v in GOOD.items() if v[2] == 2])
print("명단에서 쉬는 곳", [ko_name(k) for k in Q_LIST if k not in GOOD])
for p in DATA["patterns"]:
    print(f"  {p['id']} {p['short']:<6}", dict(sorted(Counter(x["s"] for x in HITS_OUT[p["id"]]).items(), reverse=True)))
