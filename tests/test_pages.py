"""공고마다 만드는 정적 페이지(collector/build_pages.py) 테스트. 검색엔진용 주소·noindex·글 이스케이프."""
import datetime
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))

import build_pages as bp  # noqa: E402

TODAY = "2026-12-15"


def notice(uid="bizinfo:PBLN_1", **kw):
    item = {"id": uid, "src": uid.split(":")[0], "k": "n", "t": "공고 <제목>", "ag": "중기부", "py": "기간",
            "s": "2026-12-01", "e": "2026-12-31", "rg": ["전북"], "sm": "첫 줄\n둘째 줄", "u": "https://www.bizinfo.go.kr/x",
            "nf": "자금·융자", "up": "2026-12-10"}
    item.update(kw)
    return item


class PagesTest(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(bp.slug_of("bizinfo:PBLN_000000000126850"), "bizinfo-PBLN_000000000126850")
        self.assertEqual(bp.slug_of("bojo:202621000000017900001B"), "bojo-202621000000017900001B")
        self.assertIsNone(bp.slug_of("bizinfo:../x"))  # 주소에 못 쓰는 글자면 페이지를 만들지 않는다
        self.assertEqual(bp.page_url("kstartup:179302"), "https://jiwonmoa.orfa.shop/n/kstartup-179302/")

    def test_page_escapes_and_indexes(self):
        evil = notice(t="<script>alert(1)</script>", ap="javascript:alert(1)", sm="<img src=x onerror=1>")
        page = bp.render(evil, [evil], TODAY, "2026-12-15T09:03:00")
        self.assertNotIn("<script>alert", page)
        self.assertNotIn("<img src=x", page)
        self.assertNotIn("javascript:", page)  # http(s)만 링크
        self.assertIn('<meta name="robots" content="index, follow">', page)
        self.assertIn('<link rel="canonical" href="https://jiwonmoa.orfa.shop/n/bizinfo-PBLN_1/">', page)
        self.assertIn("12월 15일 09:03 수집", page)
        # 스크립트는 구조화 자료(JSON-LD) 하나뿐(CSP: 실행 스크립트 없음)
        self.assertEqual(re.findall(r"<script[^>]*>", page), ['<script type="application/ld+json">'])

    def test_closed_page_is_noindex(self):
        page = bp.render(notice(e="2026-12-01"), [], TODAY, "", closed=True)
        self.assertIn('content="noindex, follow"', page)
        self.assertIn("접수가 끝났어요", page)
        self.assertNotIn("관심 담기", page)  # 목록에 없는 공고는 앱으로 보내지 않는다

    def test_status_colors(self):
        self.assertEqual(bp.status_badge(notice(e="2026-12-17"), TODAY), ("접수 중", "red"))
        self.assertEqual(bp.status_badge(notice(e="2026-12-21"), TODAY), ("접수 중", "orange"))
        self.assertEqual(bp.status_badge(notice(s="2026-12-20"), TODAY), ("접수 예정", "blue"))
        self.assertEqual(bp.status_badge(notice(py="소진시"), TODAY), ("소진 시까지", "blue"))

    def test_write_pages_swaps_and_sitemap_has_only_live(self):
        live = [notice("bizinfo:PBLN_1"), notice("kstartup:2", rg=["전북"])]
        closed = [notice("bizinfo:PBLN_9", e="2026-12-01")]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "n"
            (out / "bizinfo-PBLN_old").mkdir(parents=True)  # 지난번에 만든 것(이번에 없으면 사라져야 한다)
            made = bp.write_pages(live, closed, TODAY, [{"source": "bizinfo", "run_at": "2026-12-15T09:00:00"}], out)
            self.assertEqual(made, 3)
            self.assertEqual(sorted(p.name for p in out.iterdir()),
                             ["bizinfo-PBLN_1", "bizinfo-PBLN_9", "kstartup-2", "sitemap.xml"])
            sm = (out / "sitemap.xml").read_text(encoding="utf-8")
            self.assertEqual(sm.count("<url>"), 2)
            self.assertNotIn("PBLN_9", sm)
            self.assertIn("<lastmod>2026-12-10</lastmod>", sm)
            # 같은 지역의 다른 공고로 건너가는 링크
            self.assertIn('href="/n/kstartup-2/"', (out / "bizinfo-PBLN_1" / "index.html").read_text(encoding="utf-8"))
            self.assertFalse(Path(d, "n.new").exists() or Path(d, "n.old").exists())

    def test_recently_closed_window(self):
        def row(uid, end):
            return {"uid": uid, "period_type": "기간", "apply_end": end}
        rows = [row("a", "2026-12-14"), row("b", "2026-11-15"), row("c", "2026-11-14"), row("d", "2026-12-20"), row("e", "2026-12-14")]
        got = bp.recently_closed(rows, {"e"}, TODAY, lambda r: {"id": r["uid"]})
        self.assertEqual(sorted(x["id"] for x in got), ["a", "b"])  # 30일 지난 c·아직 접수 중 d·목록에 있는 e는 뺀다
        self.assertEqual((datetime.date(2026, 12, 15) - datetime.date(2026, 11, 15)).days, bp.CLOSED_KEEP_DAYS)


if __name__ == "__main__":
    unittest.main()
