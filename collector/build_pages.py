"""모집 공고마다 검색엔진이 읽을 수 있는 정적 페이지를 만든다.

  site/n/<출처>-<번호>/index.html   공고 한 건(스크립트 없이 내용이 다 보인다)
  site/n/sitemap.xml                 접수 중·예정 등 살아 있는 공고 주소 목록(robots.txt가 알려 준다)

홈 화면은 주소 뒤 '#id=…'로 상세를 여는데, 검색엔진은 '#' 뒤를 보지 않아 사이트 전체가 한 페이지로 보인다.
그래서 공고마다 진짜 주소를 둔다. build_site.py가 화면 자료를 만들 때 함께 부른다(하루 두 번).

- 마감된 공고는 마감 뒤 CLOSED_KEEP_DAYS일까지 '마감' 표시 + noindex로 남기고(검색해서 들어온 사람이 빈 화면을 보지 않게),
  그 뒤에는 지운다(없는 주소는 Caddy가 404 화면).
- 새 폴더에 다 쓴 다음 한 번에 바꿔 끼운다(만드는 도중의 반쪽 상태가 보이지 않게).
- 여기 글은 모두 html.escape를 거친다(공고 글은 외부 자료).
"""
import datetime
import html
import json
import re
import shutil
from urllib.parse import quote

from common import ROOT

SITE = "https://jiwonmoa.orfa.shop"
PAGES_DIR = ROOT / "site" / "n"
CLOSED_KEEP_DAYS = 30
RELATED_MAX = 6
CSS_VERSION = "1"  # site/page.css를 고치면 올린다(브라우저 캐시)

SRC_NAME = {"bizinfo": "기업마당", "kstartup": "K-Startup", "bojo": "국고보조금", "gov24": "보조금24"}
SRC_LINK = {"bizinfo": "기업마당에서 원문 보기", "kstartup": "K-Startup에서 원문 보기",
            "bojo": "보조금 통합포털에서 원문 보기", "gov24": "정부24에서 자세히 보기"}
# app.js STATUS_BY_TYPE과 같아야 한다
STATUS_BY_TYPE = {"상시": "상시", "소진시": "소진 시까지", "정기": "매년 정기", "주기": "매월·분기 접수",
                  "신청불필요": "신청 불필요", "사유발생": "사유 발생 후 신청", "기관별": "기관별로 다름"}
WEEKDAY = "월화수목금토일"
SLUG_OK = re.compile(r"^[A-Za-z0-9_-]+$")


def slug_of(uid):
    """'bizinfo:PBLN_000…' → 'bizinfo-PBLN_000…'. 주소에 쓸 수 없는 글자가 있으면 None(페이지를 만들지 않는다)."""
    slug = uid.replace(":", "-", 1)
    return slug if SLUG_OK.match(slug) else None


def page_url(uid):
    slug = slug_of(uid)
    return f"{SITE}/n/{slug}/" if slug else None


def esc(text):
    return html.escape(str(text or ""), quote=True)


def safe_url(u):
    """http(s) 주소만 링크로 쓴다(app.js safeUrl과 같음)."""
    u = (u or "").strip()
    if re.match(r"^www\.", u, re.I):
        u = "https://" + u
    return u if re.match(r"^https?://", u, re.I) else None


def fmt_date(iso):
    if not iso:
        return ""
    d = datetime.date.fromisoformat(iso[:10])
    return f"{d.year}.{d.month}.{d.day}({WEEKDAY[d.weekday()]})"


def fmt_stamp(at):
    """'2026-12-15T09:03…' → '12월 15일 09:03'"""
    if not at:
        return ""
    return f"{int(at[5:7])}월 {int(at[8:10])}일 {at[11:16]}"


def status_of(item, today):
    if item.get("py") != "기간":
        return STATUS_BY_TYPE.get(item.get("py"), "확인 필요")
    if item.get("s") and today < item["s"]:
        return "접수 예정"
    if item.get("e") and today > item["e"]:
        return "마감"
    return "접수 중"


def period_text(item):
    if item.get("py") == "기간":
        if item.get("s") and item.get("e"):
            return f"{fmt_date(item['s'])} ~ {fmt_date(item['e'])}"
        if item.get("e"):
            return f"~ {fmt_date(item['e'])}"
    return (item.get("pt") or "").strip()


def status_badge(item, today):
    """(글, 색 이름). 색 규칙: 빨강 = 3일 이내 마감, 주황 = 7일 이내, 파랑 = 공고, 회색 = 마감."""
    st = status_of(item, today)
    if st == "접수 중" and item.get("e"):
        left = (datetime.date.fromisoformat(item["e"]) - datetime.date.fromisoformat(today)).days
        if left <= 3:
            return st, "red"
        if left <= 7:
            return st, "orange"
    return st, ("gray" if st == "마감" else "blue")


def description(item, today):
    """검색 결과·링크 미리보기에 보일 한두 줄(150자 안팎)."""
    bits = [item.get("ag") or "", status_of(item, today)]
    p = period_text(item)
    if p:
        bits.append(p)
    head = " · ".join(b for b in bits if b)
    body = re.sub(r"\s+", " ", item.get("sm") or item.get("tg") or "").strip()
    text = f"{head}. {body}" if body else head
    return text if len(text) <= 150 else text[:149].rstrip() + "…"


def paragraphs(text):
    """원문 글의 줄바꿈을 살려 문단으로. 빈 줄은 문단 사이."""
    lines = [ln.rstrip() for ln in str(text).replace("\r", "").split("\n")]
    out, cur = [], []
    for ln in lines + [""]:
        if ln.strip():
            cur.append(esc(ln.strip()))
        elif cur:
            out.append("<p>" + "<br>".join(cur) + "</p>")
            cur = []
    return "".join(out)


def section(title, text):
    if not text or not str(text).strip():
        return ""
    return f'<section class="sec"><h2>{esc(title)}</h2>{paragraphs(text)}</section>'


def facts_html(item):
    rows = []

    def fact(label, value, small=None):
        if value:
            rows.append(f"<dt>{esc(label)}</dt><dd>{esc(value)}" + (f"<small>{esc(small)}</small>" if small else "") + "</dd>")

    pt = (item.get("pt") or "").strip()
    fact("신청기간", period_text(item) or "원문 확인",
         f"원문 표기: {pt}" if item.get("py") == "기간" and pt and not re.match(r"^\d", pt) else None)
    fact("지역", ", ".join(item.get("rg") or []),
         "수행기관 소재지 기준" if item.get("rb") == "수행기관 소재지" else None)
    fact("대상", ", ".join(item.get("pp") or item.get("au") or []))
    fact("소관", item.get("ag"))
    fact("수행", item.get("op") if item.get("op") and item.get("op") != item.get("ag") else "")
    fact("분야", item.get("cat"))
    fact("지원 방식", ", ".join(item.get("sp") or []))
    if item.get("a"):
        fact("농업 분야", ", ".join(item.get("tp") or []))
    for c in item.get("cd") or []:
        fact(c[0], c[1], c[2] if len(c) > 2 and c[2] else None)
    return '<dl class="facts">' + "".join(rows) + "</dl>"


def files_html(files):
    items = []
    for f in files or []:
        u = safe_url(f[1] if len(f) > 1 else "")
        if not u:
            continue
        tag = '<span class="badge soft">공고문</span>' if len(f) > 2 and f[2] else ""
        items.append(f'<li><a href="{esc(u)}" rel="nofollow noopener" target="_blank">{tag}{esc(f[0])}</a></li>')
    if not items:
        return ""
    return '<section class="sec"><h2>공고문·첨부 파일</h2><ul class="files">' + "".join(items) + "</ul></section>"


def related_html(item, pool, today):
    """같은 지역(없으면 같은 분야)의 다른 접수 중 공고. 마감이 가까운 순. 검색엔진이 다른 공고 페이지로 건너가는 길도 된다."""
    rg = next((r for r in item.get("rg") or [] if r != "전국"), None)
    if rg:
        same, label = [n for n in pool if rg in (n.get("rg") or [])], f"{rg} 지역의 다른 모집 공고"
    else:  # 전국 대상(또는 지역 미상): 같은 분야의 전국 공고
        same = [n for n in pool if not [r for r in n.get("rg") or [] if r != "전국"] and n.get("nf") == item.get("nf")]
        label = f"전국 대상 {item['nf']} 모집 공고" if item.get("nf") else "전국 대상 다른 모집 공고"
    same = [n for n in same if n["id"] != item["id"] and status_of(n, today) in ("접수 중", "접수 예정")]
    same.sort(key=lambda n: (n.get("e") or "9999", n["id"]))
    links = []
    for n in same[:RELATED_MAX]:
        slug = slug_of(n["id"])
        if not slug:
            continue
        when = f"~ {fmt_date(n['e'])}" if n.get("e") else status_of(n, today)
        links.append(f'<li><a href="/n/{slug}/"><span class="rel-t">{esc(n["t"])}</span>'
                     f'<span class="rel-m">{esc(n.get("ag") or "")} · {esc(when)}</span></a></li>')
    if not links:
        return ""
    more = "/#tab=open" + (f"&rg={quote(rg)}" if rg else "")
    return (f'<section class="sec related"><h2>{esc(label)}</h2><ul>' + "".join(links) + "</ul>"
            f'<p class="more"><a href="{esc(more)}">모집 공고 전체 보기 →</a></p></section>')


def render(item, pool, today, run_at, closed=False):
    url = page_url(item["id"])
    st, color = status_badge(item, today)
    title = item["t"]
    desc = description(item, today)
    src_url = safe_url(item.get("u"))
    apply = safe_url(item.get("ap"))
    app_link = "/#tab=open&id=" + quote(item["id"], safe="")
    badges = [f'<span class="badge {color}">{esc(st)}</span>']
    if item.get("p"):
        badges.append('<span class="badge line">민간 주관</span>')
    badges.append(f'<span class="badge line">{esc(SRC_NAME.get(item["src"], item["src"]))}</span>')
    actions = []
    if src_url:
        actions.append(f'<a class="btn yellow" href="{esc(src_url)}" target="_blank" rel="noopener">{esc(SRC_LINK.get(item["src"], "원문 보기"))} ↗</a>')
    if apply and apply != src_url:
        actions.append(f'<a class="btn dark" href="{esc(apply)}" target="_blank" rel="noopener">신청 페이지 ↗</a>')
    if closed:  # 마감 공고는 지원모아 목록에 없다 → 목록으로
        actions.append('<a class="btn gray" href="/#tab=open">지원모아에서 다른 공고 찾기</a>')
    else:
        actions.append(f'<a class="btn gray" href="{esc(app_link)}">지원모아에서 열기 · 관심 담기</a>')
    crumbs = [("지원모아", SITE + "/"), ("모집 공고", SITE + "/#tab=open"), (title, url)]
    ld = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(crumbs)]}
    # script 안에서 태그로 읽힐 수 있는 글자는 \u 이스케이프(제목은 외부 자료)
    ld_text = json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    closed_note = ('<p class="closed-note">이 공고는 접수가 끝났어요. 비슷한 공고는 아래와 지원모아 목록에서 찾아보세요.</p>'
                   if closed else "")
    body = "".join([
        section("지원 대상", item.get("tg")),
        section("사업 개요", item.get("sm")),
        section("지원 내용", item.get("ct")),
        section("신청 방법", item.get("how")),
        "".join(section(d[0], d[1]) for d in item.get("dt") or []),
        files_html(item.get("fl")),
        section("문의", item.get("cn")),
    ])
    stamp = fmt_stamp(run_at)
    return f"""<!doctype html>
<html lang="ko" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} | 지원모아</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(url)}">
<meta name="robots" content="{'noindex, follow' if closed else 'index, follow'}">
<meta name="color-scheme" content="only light">
<meta name="theme-color" content="#ffffff">
<meta property="og:type" content="article">
<meta property="og:site_name" content="지원모아">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{SITE}/img/og.png?v=2">
<meta property="og:locale" content="ko_KR">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{ld_text}</script>
<link rel="icon" type="image/png" href="/img/favicon.png">
<link rel="apple-touch-icon" href="/img/apple-touch-icon.png">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="/page.css?v={CSS_VERSION}">
</head>
<body>
<header class="top"><div class="wrap">
  <a class="brand" href="/"><img src="/img/mascot-still.webp" alt="" width="36" height="36">지원모아</a>
  <a class="top-link" href="/#tab=open">모집 공고 전체</a>
</div></header>
<main class="wrap">
  <nav class="crumbs" aria-label="현재 위치"><a href="/">홈</a><span aria-hidden="true">›</span><a href="/#tab=open">모집 공고</a></nav>
  <article>
    <div class="tags">{''.join(badges)}</div>
    <h1>{esc(title)}</h1>
    {closed_note}
    {facts_html(item)}
    <div class="actions">{''.join(actions)}</div>
    {body}
    <p class="caution">{esc(stamp)} 수집, 원문 일부 발췌. 신청 전에 꼭 원문 공고를 확인하세요.</p>
  </article>
  {related_html(item, pool, today)}
</main>
<footer class="foot"><div class="wrap">
  <p><a href="/">지원모아</a> · 정부·지자체·공공기관 지원사업을 한곳에서 찾아보는 개인 학습용 사이트(정부 공식 사이트 아님)</p>
  <p>자료 출처: 공공데이터포털 — 중소벤처기업부 「중소기업 지원사업 공고 조회 서비스」(기업마당, 공공누리 제3유형), 창업진흥원 「K-Startup 조회서비스」, 기획예산처 「국고보조금 공모사업 상세」</p>
</div></footer>
</body>
</html>
"""


def sitemap(items):
    rows = []
    for n in items:
        u = page_url(n["id"])
        if not u:
            continue
        last = (n.get("up") or n.get("pd") or n.get("fs") or "")[:10]
        rows.append(f"  <url><loc>{esc(u)}</loc>" + (f"<lastmod>{last}</lastmod>" if re.match(r"^\d{4}-\d\d-\d\d$", last) else "") + "</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


def write_pages(live, closed, today, runs, out_dir=PAGES_DIR):
    """live = 목록에 있는 공고(상세 글을 떼기 전, compact 결과), closed = 최근 마감 공고. 만든 페이지 수를 돌려준다."""
    run_of = {r["source"]: r["run_at"] for r in runs}
    tmp = out_dir.with_name(out_dir.name + ".new")
    old = out_dir.with_name(out_dir.name + ".old")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    made = 0
    for items, is_closed in ((live, False), (closed, True)):
        for item in items:
            slug = slug_of(item["id"])
            if not slug:
                continue
            d = tmp / slug
            d.mkdir(exist_ok=True)
            (d / "index.html").write_text(render(item, live, today, run_of.get(item["src"], ""), is_closed), encoding="utf-8")
            made += 1
    (tmp / "sitemap.xml").write_text(sitemap(live), encoding="utf-8")
    shutil.rmtree(old, ignore_errors=True)
    if out_dir.exists():
        out_dir.rename(old)
    tmp.rename(out_dir)
    shutil.rmtree(old, ignore_errors=True)
    return made


def recently_closed(all_rows, live_ids, today, compact):
    """마감 뒤 CLOSED_KEEP_DAYS일이 지나지 않은 공고(목록에는 없는 것)."""
    since = (datetime.date.fromisoformat(today) - datetime.timedelta(days=CLOSED_KEEP_DAYS)).isoformat()
    out = {}
    for r in all_rows:
        if r["uid"] in live_ids or r.get("period_type") != "기간" or not r.get("apply_end"):
            continue
        if since <= r["apply_end"] < today:
            out[r["uid"]] = compact(r)
    return list(out.values())
