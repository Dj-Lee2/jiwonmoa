"""수집 자료를 화면용으로 고르는 규칙(collector/normalize.py, build_site.py) 회귀 테스트.

표준 라이브러리 unittest만 쓴다(이 저장소는 외부 패키지를 설치하지 않는다).
    python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))

import build_site  # noqa: E402
import normalize as n  # noqa: E402


class ParsePeriodTest(unittest.TestCase):
    """신청기간 원문 → (시작, 마감, 종류). 원문에 없는 날짜를 만들지 않는다."""

    def kind(self, text):
        return n.parse_period(text)[2]

    def test_dates_win_over_words(self):
        self.assertEqual(n.parse_period("2026.10.01 ~ 2026.10.15"), ("2026-10-01", "2026-10-15", "기간"))
        self.assertEqual(n.parse_period("~ 2026년 11월 30일 18:00"), (None, "2026-11-30", "기간"))
        # 날짜가 있으면 '상이' 같은 단어가 섞여 있어도 기간으로 본다
        self.assertEqual(self.kind("2026.10.01~2026.10.15 (기관별 상이)"), "기간")

    def test_no_application_needed(self):
        for text in ("신청 불필요", "직권신청", "서비스 신청없이 자동가입", "별도 신청 없음(추천)"):
            self.assertEqual(self.kind(text), "신청불필요", text)

    def test_until_budget_runs_out(self):
        for text in ("예산 소진 시까지", "선착순", "모집규모 충족시", "선순 마감", "출연금 소진 시까지"):
            self.assertEqual(self.kind(text), "소진시", text)

    def test_always_open(self):
        for text in ("상시", "연중 수시 접수"):
            self.assertEqual(self.kind(text), "상시", text)

    def test_deadline_counts_from_an_event(self):
        for text in ("분만일로부터 6개월 이내", "사고일로부터 3년 이내", "혼인신고일로부터 1년 경과 후 ~ 5년 이내",
                     "전입일부터 만 5년이내 신청 가능"):
            self.assertEqual(self.kind(text), "사유발생", text)

    def test_monthly_or_quarterly(self):
        for text in ("매월 10일 18:00까지", "분기별 사전신청", "매주 월요일 오전 10시 예약"):
            self.assertEqual(self.kind(text), "주기", text)

    def test_yearly(self):
        for text in ("매년 3월", "1~2월(모집기간 별도)", "상반기 중"):
            self.assertEqual(self.kind(text), "정기", text)

    def test_differs_by_agency(self):
        for text in ("접수기관 별 상이", "세부사업별 상이", "자세한 날짜는 시군구청에 따라 다를 수 있음"):
            self.assertEqual(self.kind(text), "기관별", text)

    def test_unknown_stays_unknown(self):
        # 해석할 근거가 없는 글은 '확인 필요'로 남긴다(신청 불필요 등으로 추측하지 않는다)
        for text in ("추후 공지", "공고에 따름"):
            self.assertEqual(self.kind(text), "별도", text)
        for text in ("해당없음", "", "-"):
            self.assertEqual(self.kind(text), "미상", repr(text))


class StatusTest(unittest.TestCase):
    def rec(self, ptype, start=None, end=None):
        return {"period_type": ptype, "apply_start": start, "apply_end": end}

    def test_dated_status_by_today(self):
        today = "2026-10-02"
        self.assertEqual(n.status_of(self.rec("기간", "2026-10-05", "2026-10-30"), today), "접수 예정")
        self.assertEqual(n.status_of(self.rec("기간", "2026-09-01", "2026-10-02"), today), "접수 중")
        self.assertEqual(n.status_of(self.rec("기간", "2026-09-01", "2026-10-01"), today), "마감")

    def test_every_period_type_has_a_label(self):
        kinds = {kind for kind, _ in n.PERIOD_RULES} | {"미상"}
        for kind in kinds:
            self.assertTrue(n.status_of(self.rec(kind), "2026-10-02"), kind)
        self.assertEqual(n.status_of(self.rec("기관별"), "2026-10-02"), "기관별로 다름")
        self.assertEqual(n.status_of(self.rec("미상"), "2026-10-02"), "확인 필요")

    def test_app_js_knows_every_label(self):
        """화면(site/app.js)의 상태 목록이 수집기 상태 이름과 어긋나면 필터 칩·정렬이 빠진다."""
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        for label in set(n.STATUS_BY_TYPE.values()) | {"접수 중", "접수 예정"}:
            self.assertIn(f'"{label}"', app, label)


class TextHelpersTest(unittest.TestCase):
    def test_clean_text(self):
        self.assertEqual(n.clean_text("<p>가&amp;나</p><br>다"), "가&나\n다")
        self.assertEqual(n.clean_text(None), "")

    def test_substantive_drops_filler(self):
        self.assertEqual(n.substantive("공고문 참조"), "")
        self.assertEqual(n.substantive("서울시 강남구"), "서울시 강남구")

    def test_money_and_age(self):
        self.assertEqual(n.won(1234567890), "12억 3,456만 원")
        self.assertEqual(n.won(0), "")
        self.assertEqual(n.age_text(19, 39), "19~39세")

    def test_region_from_agency_name(self):
        self.assertEqual(n.regions_from_name("충청북도 청주시"), {"충북"})
        self.assertEqual(n.regions_from_name("(재)경기테크노파크"), {"경기"})
        self.assertEqual(n.regions_from_name("중소벤처기업부"), set())


class TargetPersonaTest(unittest.TestCase):
    """보조금24 지원대상 글에서만 찾는 대상(아동·청소년, 저소득층). 기업 공고에는 붙지 않는다."""

    def pp(self, title, target, person=True):
        return n.personas_for([title, target] if not person else [title], person=person, target=target if person else "")

    def test_low_income_from_target(self):
        self.assertIn("저소득층", self.pp("연탄쿠폰 지원", "기초생활수급자 및 차상위계층"))
        self.assertIn("저소득층", self.pp("희망저축", "기준 중위소득 50% 이하 가구"))
        # 중위소득 150%까지는 저소득층 전용이 아니다
        self.assertNotIn("저소득층", self.pp("산모·신생아 건강관리", "기준중위소득 150% 이하 출산 가정"))

    def test_children_from_target(self):
        self.assertIn("아동·청소년", self.pp("무료 심리검사", "만9세~만24세 청소년"))
        self.assertNotIn("아동·청소년", self.pp("무료 법률상담", "구민 누구나"))

    def test_not_for_company_notices(self):
        self.assertNotIn("아동·청소년", self.pp("아동용품 수출기업 모집", "아동용품 제조 중소기업", person=False))
        self.assertNotIn("저소득층", self.pp("취약계층 고용기업 지원", "취약계층을 고용한 기업", person=False))


class PersonaTest(unittest.TestCase):
    def test_title_words(self):
        self.assertIn("청년", n.personas_for(["2026년 청년 창업 지원사업"]))

    def test_livestock_disease_is_not_a_patient_program(self):
        # '가축질병'·'온열질환 예방'이 질병·질환자로 걸렸던 회귀
        self.assertNotIn("질병·질환자", n.personas_for(["가축질병 예방 지원"]))


class DedupeTest(unittest.TestCase):
    def notice(self, nid, pd, **over):
        base = {"id": nid, "src": "bizinfo", "t": "같은 공고", "ag": "해양수산부", "s": None, "e": "2026-10-30",
                "rg": ["전국"], "pd": pd}
        base.update(over)
        return base

    def test_keeps_latest_of_identical_reposts(self):
        a, b = self.notice("bizinfo:1", "2026-07-14"), self.notice("bizinfo:2", "2026-08-12")
        self.assertEqual(build_site.dedupe_notices([a, b]), [b])

    def test_keeps_both_when_anything_differs(self):
        a = self.notice("bizinfo:1", "2026-07-14")
        for change in ({"e": "2026-12-31"}, {"ag": "경상남도"}, {"rg": ["경남"]}, {"src": "kstartup"}, {"t": "다른 공고"}):
            b = self.notice("bizinfo:2", "2026-08-12", **change)
            self.assertEqual(len(build_site.dedupe_notices([a, b])), 2, change)

    def test_order_is_preserved(self):
        items = [self.notice(f"x:{i}", "2026-01-01", t=f"공고 {i}") for i in range(5)]
        self.assertEqual(build_site.dedupe_notices(items), items)


class NoticeFieldTest(unittest.TestCase):
    """출처별 분류 → 모집 공고 분야. 모르는 분류와 국고보조금은 '기타'."""

    def test_mapping(self):
        f = build_site.notice_field
        self.assertEqual(f("bizinfo", "금융"), "자금·융자")
        self.assertEqual(f("bizinfo", "내수"), "판로·수출")
        self.assertEqual(f("kstartup", "멘토링ㆍ컨설팅ㆍ교육"), "경영·컨설팅·교육")
        self.assertEqual(f("kstartup", "시설ㆍ공간ㆍ보육"), "시설·공간")
        self.assertEqual(f("bojo", "지역급식관리지원센터 운영"), "기타")
        self.assertEqual(f("bizinfo", "새 분류"), "기타")

    def test_every_target_is_listed(self):
        for table in build_site.NOTICE_FIELD_OF.values():
            for v in table.values():
                self.assertIn(v, build_site.NOTICE_FIELDS)


class TwiceADayTest(unittest.TestCase):
    """하루 두 번 수집: 오전에 있다가 오후 수집에서 사라진 공고는 '현재 자료'에서 빠진다"""

    def test_load_by_run_time(self):
        import sqlite3
        import collect
        import report
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(collect.SCHEMA)

        def rec(uid):
            r = {f: "" for f in collect.FIELDS}
            r.update(uid=uid, source="bizinfo", kind="공고", title=uid, regions="[]", agri="0", content_hash=uid)
            return r
        am, pm = "2026-10-03T09:00:01", "2026-10-03T16:00:01"
        collect.upsert(conn, [rec("a"), rec("b")], "2026-10-03", am)
        conn.execute("INSERT INTO runs VALUES (?, 'bizinfo', 1, 2, 2, 2, 1, '')", (am,))
        self.assertEqual(sorted(r["uid"] for r in report.load(conn)[0]), ["a", "b"])
        collect.upsert(conn, [rec("a")], "2026-10-03", pm)
        conn.execute("INSERT INTO runs VALUES (?, 'bizinfo', 1, 1, 1, 1, 1, '')", (pm,))
        self.assertEqual([r["uid"] for r in report.load(conn)[0]], ["a"])
        # 오후 수집이 실패하면 오전 자료를 그대로 쓴다
        conn.execute("INSERT INTO runs VALUES ('2026-10-04T09:00:01', 'bizinfo', 0, 0, 0, 0, 1, 'x')")
        self.assertEqual([r["uid"] for r in report.load(conn)[0]], ["a"])
        # 다시 정리(seen_at 없음)는 수집 시각을 지우지 않는다
        collect.upsert(conn, [rec("a")], "2026-10-03")
        self.assertEqual([r["uid"] for r in report.load(conn)[0]], ["a"])


class SigunguRegionTest(unittest.TestCase):
    """기관 이름 앞 법인 종류를 떼고 시군구로 지역을 찾는다"""

    def test_prefix(self):
        table = {"의령군": "경남", "임실군": "전북"}
        self.assertEqual(n.regions_from_sigungu("농업회사법인의령군토요애유통(주)", table), {"경남"})
        self.assertEqual(n.regions_from_sigungu("(주)임실군치즈", table), {"전북"})
        self.assertEqual(n.regions_from_sigungu("남도장학회", table), set())


class LimitsTest(unittest.TestCase):
    """'내 조건으로 거르기'용 나이·소득·성별 값"""

    def test_age(self):
        f = build_site.age_range
        self.assertEqual(f("19~34세"), [19, 34])
        self.assertEqual(f("만 20세 이상"), [20, 999])
        self.assertEqual(f("17세 이하"), [0, 17])
        self.assertEqual(f("만 20세 미만"), [0, 19])
        self.assertEqual(f("만 20~39세"), [20, 39])
        self.assertIsNone(f("만 20세 미만, 만 40세 이상"))  # 여러 구간은 거르지 않는다
        self.assertIsNone(f(""))

    def test_income(self):
        f = build_site.income_range
        self.assertEqual(f("중위소득 50% 이하"), [0, 50])
        self.assertEqual(f("중위소득 75% 초과"), [76, 999])
        self.assertEqual(f("중위소득 51~100%"), [51, 100])
        self.assertIsNone(f("소득 무관"))

    def test_limits(self):
        cd = [["나이", "19~34세"], ["소득", "중위소득 100% 이하"], ["성별", "여성"], ["개인 특성", "대학생"]]
        self.assertEqual(build_site.limits(cd), {"na": [19, 34], "ic": [0, 100], "sx": "f"})
        self.assertEqual(build_site.limits([["나이", "만 20세 미만, 만 40세 이상"]]), {})


class NoticeTextSplitTest(unittest.TestCase):
    """첫 화면을 가볍게: 공고 목록에서 긴 글만 떼고 검색·목록에 쓰는 칸은 남긴다"""

    def test_split(self):
        items = [{"id": "bizinfo:1", "t": "제목", "ag": "기관", "op": "수행", "sm": "개요", "how": "방법", "u": "https://x", "e": "2026-10-09"},
                 {"id": "bojo:2", "t": "제목2", "ag": "부처"}]
        text = build_site.split_notice_text(items)
        self.assertEqual(text, {"bizinfo:1": {"sm": "개요", "how": "방법", "u": "https://x"}})
        self.assertEqual(items[0], {"id": "bizinfo:1", "t": "제목", "ag": "기관", "op": "수행", "e": "2026-10-09"})
        self.assertEqual(items[1], {"id": "bojo:2", "t": "제목2", "ag": "부처"})


class ServicePeekTest(unittest.TestCase):
    """홈 요약 창의 공공서비스 대상 요약: 전체·지역·전국 칸, 분야·방식 건수, 조회수 상위 3개"""

    def test_cells(self):
        def svc(i, pp, rg, cat, sp, vw):
            return {"id": f"gov24:{i}", "src": "gov24", "k": "s", "t": f"제도{i}", "pp": pp, "rg": rg,
                    "cat": cat, "sp": sp, "vw": vw, "sm": "길게 남기지 않는 글"}
        items = [svc(1, ["청년"], ["전국"], "고용·창업", ["현금"], 50),
                 svc(2, ["청년", "구직자"], ["경기"], "고용·창업", ["현금", "융자"], 30),
                 svc(3, ["청년"], ["경기", "서울"], "주거·자립", ["융자"], 0),
                 svc(4, ["청년"], ["서울"], "생활안정", [], 90),
                 svc(5, ["청년"], ["전국"], "생활안정", ["현물"], 10)]
        p = build_site.service_peek(items)
        self.assertEqual(p["total"]["청년"]["cat"], {"고용·창업": 2, "주거·자립": 1, "생활안정": 2})
        self.assertEqual(p["total"]["청년"]["sp"], {"현금": 2, "융자": 2, "현물": 1})
        self.assertEqual(p["total"]["청년"]["top"], ["gov24:4", "gov24:1", "gov24:2"])  # 조회수 0은 뺀다
        self.assertEqual(p["region"]["경기"]["청년"]["cat"], {"고용·창업": 1, "주거·자립": 1})
        self.assertEqual(p["national"]["청년"]["top"], ["gov24:1", "gov24:5"])
        self.assertNotIn("청년", p["region"]["부산"])  # 없는 대상은 칸을 만들지 않는다
        # 도넛용 분야·방식 칸과 전체 칸
        self.assertEqual(p["total"]["cat:생활안정"]["pp"], {"청년": 2})
        self.assertEqual(p["total"]["sp:융자"]["cat"], {"고용·창업": 1, "주거·자립": 1})
        self.assertEqual(p["region"]["서울"]["all"]["top"], ["gov24:4"])
        self.assertEqual(p["total"]["all"]["pp"], {"청년": 5, "구직자": 1})
        self.assertNotIn("sm", p["items"]["gov24:1"])  # 짧은 항목만
        self.assertEqual(set(p["items"]), {"gov24:1", "gov24:2", "gov24:4", "gov24:5"})


class PersonaHistoryTest(unittest.TestCase):
    """대상별 올해 공고 집계: 끝난 공고(마감·목록에서 사라짐)를 따로 세고, 다른 해·제도·재게시는 빼거나 하나로."""

    def row(self, uid, **over):
        base = {"uid": uid, "source": "bizinfo", "kind": "공고", "title": "공고 " + uid, "agency": "중소벤처기업부",
                "operator": "", "category": "", "target": "", "summary": "", "content": "", "how": "",
                "audience": "[]", "personas": '["중소기업"]', "posted": "2026-09-01", "views": "0", "support": "[]",
                "period_text": "", "period_type": "기간", "apply_start": "2026-09-01", "apply_end": "2026-12-31",
                "regions": ["전국"], "region_basis": "", "agri": 0, "is_private": "0", "url": "", "apply_url": "",
                "contact": "", "source_updated": "", "first_seen": "2026-09-30", "last_seen": "2026-10-02"}
        base.update(over)
        return base

    def test_open_closed_gone_and_skips(self):
        rows = [
            self.row("bizinfo:1"),                                            # 열린 공고
            self.row("bizinfo:2", apply_end="2026-09-15"),                    # 마감일 지남
            self.row("bizinfo:3", last_seen="2026-10-01"),                    # 출처 목록에서 사라짐
            self.row("bizinfo:4", apply_start="2025-03-01", apply_end="2025-04-01"),  # 작년 공고
            self.row("bizinfo:6", apply_start="2025-11-01", apply_end="2026-01-31", title="해 넘긴 공고"),  # 올해 1월까지: 끝남
            self.row("bizinfo:7", apply_start=None, apply_end=None, period_type="상시", posted="2024-05-01",
                     title="상시 공고"),  # 날짜 없는 열린 공고: 열림
            self.row("gov24:1", source="gov24", kind="제도"),                 # 제도는 세지 않음
            self.row("bizinfo:5", title="공고 bizinfo:1", posted="2026-08-01"),  # bizinfo:1 재게시
        ]
        h = build_site.persona_history(rows, {"bizinfo": "2026-10-02", "gov24": "2026-10-02"}, "2026-10-02")
        self.assertEqual(h["year"], 2026)
        self.assertEqual(h["total"]["open"]["중소기업"], 2)
        self.assertEqual(h["total"]["closed"]["중소기업"], 3)
        self.assertEqual(h["bySource"]["bizinfo"]["closed"]["all"], 3)
        self.assertEqual(h["national"]["open"]["all"], 2)
        self.assertNotIn("gov24", h["bySource"])


if __name__ == "__main__":
    unittest.main()


class NewServicesTest(unittest.TestCase):
    """홈 '새로 생긴 공공서비스': 첫 수집 날 것은 빼고, 최근 30일 안에 처음 보인 제도를 새것부터."""

    def test_pick_and_order(self):
        import datetime
        s = [
            {"id": "gov24:1", "src": "gov24", "k": "s", "t": "첫날", "fs": "2026-09-30", "vw": 9},
            {"id": "gov24:2", "src": "gov24", "k": "s", "t": "옛날", "fs": "2026-08-01", "vw": 9},
            {"id": "gov24:3", "src": "gov24", "k": "s", "t": "어제", "fs": "2026-10-02", "vw": 1, "rg": ["서울"]},
            {"id": "gov24:4", "src": "gov24", "k": "s", "t": "오늘", "fs": "2026-10-03", "vw": 0},
        ]
        out = build_site.new_services(s, "2026-09-30", datetime.date(2026, 10, 3))
        self.assertEqual([i["t"] for i in out], ["오늘", "어제"])
        self.assertEqual(out[1]["rg"], ["서울"])
        self.assertEqual(out[0]["fs"], "2026-10-03")


class DueServicesTest(unittest.TestCase):
    """홈 마감 숫자·목록·달력에 함께 넣는 '마감일 있는 공공서비스': 기간형이고 마감이 오늘 이후인 것만, 마감 빠른 순."""

    def test_due_services(self):
        import datetime
        s = [
            {"id": "gov24:1", "src": "gov24", "k": "s", "t": "늦게", "py": "기간", "s": "2026-09-01", "e": "2026-11-30", "rg": ["서울"]},
            {"id": "gov24:2", "src": "gov24", "k": "s", "t": "지남", "py": "기간", "e": "2026-10-02"},
            {"id": "gov24:3", "src": "gov24", "k": "s", "t": "상시", "py": "상시"},
            {"id": "gov24:4", "src": "gov24", "k": "s", "t": "오늘", "py": "기간", "e": "2026-10-03", "cd": [["나이", "만 19세"]],
             "cat": "보육·교육", "pp": ["청년"]},
            {"id": "gov24:5", "src": "gov24", "k": "s", "t": "날짜 없음", "py": "기간"},
        ]
        out = build_site.due_services(s, datetime.date(2026, 10, 3))
        self.assertEqual([i["t"] for i in out], ["오늘", "늦게"])
        self.assertNotIn("cd", out[0])  # 홈에 필요한 짧은 값만(요약 창용 분야·대상은 남김)
        self.assertEqual((out[0]["cat"], out[0]["pp"]), ("보육·교육", ["청년"]))
        self.assertEqual(out[1]["rg"], ["서울"])


class MeIndexTest(unittest.TestCase):
    """홈 '내 조건에 맞는 지원사업' 자료: 나이·소득·성별 조건이 있는 공공서비스만, 번호로 줄이고 조회수 상위에만 제목."""

    def test_me_index(self):
        s = [
            {"id": "gov24:1", "t": "청년", "ag": "가", "na": [19, 34], "rg": ["서울"], "cat": "고용", "pp": ["청년"], "vw": 9},
            {"id": "gov24:2", "t": "조건 없음", "rg": ["전국"], "cat": "고용", "vw": 99},
            {"id": "gov24:3", "t": "여성", "sx": "f", "ic": [0, 100], "rg": ["전국"], "cat": "보건", "vw": 1},
        ]
        out = build_site.me_index(s)
        self.assertEqual(len(out["rows"]), 2)
        first = out["rows"][0]
        self.assertEqual(first[:3], [[19, 34], 0, 0])
        self.assertEqual(out["rgs"][first[3][0]], "서울")
        self.assertEqual(out["pps"][first[5][0]], "청년")
        self.assertEqual(first[7:], ["1", "청년", "가"])
        self.assertEqual(out["rows"][1][:3], [0, [0, 100], "f"])


class SecurityHeaderTest(unittest.TestCase):
    """첫 화면 인라인 스크립트를 고치면 CSP의 sha256도 함께 바꿔야 한다(안 그러면 운영에서 스크립트가 막힌다)."""

    def test_csp_hash_matches_inline_script(self):
        import base64
        import hashlib
        import re
        html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        bodies = re.findall(r"<script>(.*?)</script>", html, re.S)
        self.assertEqual(len(bodies), 1, "인라인 스크립트가 늘면 CSP에 해시를 더해야 한다")
        h = base64.b64encode(hashlib.sha256(bodies[0].encode("utf-8")).digest()).decode()
        hosting = (ROOT / "deploy" / "setup_hosting.sh").read_text(encoding="utf-8")
        self.assertIn("'sha256-" + h + "'", hosting)

    def test_no_inline_handlers(self):
        # CSP가 막으므로 onclick= 같은 인라인 처리기와 javascript: 주소를 쓰지 않는다
        html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        self.assertNotRegex(html, r"\son[a-z]+\s*=")
        self.assertNotIn("javascript:", html + app)

    def test_terms(self):
        # 용어(docs/DEVELOPMENT.md): 지원사업 = 모집 공고 + 공공서비스. 옛 이름·헷갈리는 말은 화면 글에 쓰지 않는다
        # (공공데이터 이름 「국고보조금 공모사업 상세」 같은 고유 이름만 예외)
        for name in ("site/app.js", "site/index.html", "site/style.css", "site/study.js", "README.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            bads = ("상시 제도", "상시 지원제도", "지금 모집 중") + (() if name == "README.md" else ("공모",))
            for bad in bads:
                n = text.replace("공모사업 상세", "").count(bad)
                self.assertEqual(n, 0, name + ": '" + bad + "' " + str(n) + "곳")

    def test_design_rules(self):
        # 디자인 점검(11-08)에서 고친 규칙이 되돌아가지 않게
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "site" / "style.css").read_text(encoding="utf-8")
        self.assertIn('{ k: "soon", label: "마감 임박", n: soon.length, tone: "orange"', app)  # 7일 안에 마감 = 주황(빨강은 D-3·오류)
        self.assertNotIn("#soonToggle[aria-pressed=\"true\"] { background: var(--urgent)", css)
        self.assertRegex(css, r"\.seg-mini button \{[^}]*white-space: nowrap")  # 알약 단추 글자는 꺾지 않는다
        self.assertIn("function syncTrap", app)  # 화면을 덮는 겹침은 뒤를 inert로
        self.assertIn('className: "cnt"', app)  # 도넛 범례 건수
        self.assertIn("function setupHomePick", app)  # 휴대폰 홈: 그래프 넘겨 보기·목록 골라 보기
        self.assertNotIn('badge("아직 없음"', app)
        self.assertNotIn("i < 42", app)  # 마감 달력은 빈 줄 없이
        self.assertIn("function niceBreaks", app)
        # 맨 위 '오늘 볼 공고'(11-19 B안): 탭 셋 + 날짜별 막대 8칸(오늘~7일 뒤 = '7일 안' 숫자와 합이 맞게) + 그날 목록
        self.assertIn("renderBoard(live, at);", app)
        self.assertIn('dayCols(today, SOON_DAYS + 1, "e", soon', app)
        self.assertNotIn("weekStrip", app)
        self.assertNotIn('id="homeStats"', (ROOT / "site" / "index.html").read_text(encoding="utf-8"))
        self.assertIn('id="homeMeRow"', (ROOT / "site" / "index.html").read_text(encoding="utf-8"))  # 내 조건은 검색 상자 아래 '내 조건으로 찾기'로
        self.assertIn("fit: hasMe()", app)  # 내 조건을 넣고 '찾기' = 맞는 것만
        html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<input id="homeMeAge" type="text" inputmode="numeric"', html)  # 나이 = 숫자 입력
        self.assertIn('id="homeMeIncList" role="listbox"', html)  # 소득 = 사이트 모양 펼침 목록(기기 기본 고르기 창 아님)
        self.assertNotIn('<select id="homeMe', html)
        self.assertNotIn("stat-ticks", app)
        # 기본 글자 120%(본문 약 17px, KRDS 기준), '글자 크게'는 130%(11-19)
        self.assertIn("html { font-size: 120%;", css)
        self.assertIn('html[data-size="large"] { font-size: 130%; }', css)
        # 글자 크기 단계(11-19): 15·17·18px 계열(.9375·1.0625·1.125rem)은 글자에 쓰지 않는다(아이콘 .ph 크기는 예외)
        import re as _re
        for line in css.splitlines():
            if _re.search(r"font-size: *(\.9375rem|1\.0625rem|1\.125rem)", line):
                self.assertTrue(".ph" in line or ".peek-close" in line, line[:80])  # 아이콘·아이콘 단추만
        self.assertIn("function groupSameNotices", app)  # 같은 공고 두 줄 → 하나
        html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<noscript>", html)
        page404 = (ROOT / "site" / "404.html").read_text(encoding="utf-8")
        self.assertNotIn("<script", page404)  # CSP: 404 화면은 스크립트 없이
        hosting = (ROOT / "deploy" / "setup_hosting.sh").read_text(encoding="utf-8")
        self.assertIn("handle_errors 404", hosting)
        # 배경을 바꾸는 :hover는 (hover: hover) 안에(터치에서 색이 남지 않게) — 한 줄짜리 규칙만 검사
        for sel in (".peek-item:hover", ".cross-note:hover", ".to-top:hover", ".file:hover"):
            line = next(l for l in css.splitlines() if sel + " {" in l)
            self.assertTrue(line.startswith("@media (hover: hover)"), sel)

    def test_min_assets_fresh(self):
        # index.html은 줄인 파일을 읽는다. 원본을 고치고 deploy/build_assets.sh를 안 돌리면 옛 화면이 나간다
        import hashlib
        html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        for src, out in (("app.js", "app.min.js"), ("style.css", "style.min.css")):
            self.assertIn('"' + out + '"', html)
            digest = hashlib.sha256((ROOT / "site" / src).read_bytes()).hexdigest()
            head = (ROOT / "site" / out).read_text(encoding="utf-8")[:200]
            self.assertIn(src + " sha256:" + digest, head, out + "이 " + src + "와 다릅니다 — bash deploy/build_assets.sh")

    def test_first_visit_light(self):
        # 공고 긴 글(notices-text.js, 첫 방문 무게의 절반)은 홈에서 바로 받지 않는다 — 검색·목록·상세 직전에만(prefetchNoticeText)
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("setTimeout(ensureNoticeText", app)
        self.assertIn("function prefetchNoticeText", app)
        # 공유 그림을 바꾸면 og:image 주소의 ?v= 를 올려 메신저 캐시를 새로 받게 한다
        html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r'og:image" content="https://jiwonmoa\.orfa\.shop/img/og\.png\?v=\d+"')


class AgriFeedTest(unittest.TestCase):
    """ORFA 챗봇이 읽는 site/data/agri-feed.json — 농업 판정(a=1)만, 짧은 키만, 상세 글은 넣지 않는다."""

    def test_only_agri_items_with_short_keys(self):
        notices = [
            {"id": "bizinfo:1", "k": "n", "src": "bizinfo", "t": "유기농 자재 지원", "a": 1, "rg": ["전북"],
             "s": "2026-10-01", "e": "2026-10-20", "ct": "긴 본문", "u": "https://example.org"},
            {"id": "bizinfo:2", "k": "n", "src": "bizinfo", "t": "소프트웨어 창업", "rg": ["서울"]},
        ]
        services = [{"id": "gov24:3", "k": "s", "src": "gov24", "t": "친환경농업 직불", "a": 1, "op": "농관원",
                     "sm": "가" * 400, "how": "방문", "cd": [["나이", "만 20세 이상"]]}]
        feed = build_site.agri_feed(notices, services, "2026-10-06T09:14")
        self.assertEqual(feed["count"], 2)
        self.assertEqual([i["id"] for i in feed["items"]], ["bizinfo:1", "gov24:3"])
        for item in feed["items"]:
            self.assertTrue(set(item) <= set(build_site.AGRI_FEED_KEYS) | {"sm"}, item)
        self.assertEqual(len(feed["items"][1]["sm"]), build_site.AGRI_FEED_SM + 1)  # trim은 '…'을 붙인다
        self.assertEqual(feed["items"][1]["op"], "농관원")
        self.assertEqual(feed["builtAt"], "2026-10-06T09:14")


class CheckPushRetryTest(unittest.TestCase):
    """정기 점검이 점검 기록을 올릴 때: GitLab이 잠깐 끊겨도 다시 시도하고, 끝내 안 될 때만 알린다."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / "deploy"))
        import check
        self.check = check

    def fake(self, codes):
        calls = []

        class R:
            def __init__(self, code):
                self.returncode, self.stderr, self.stdout = code, ("fatal: gnutls_handshake() failed" if code else ""), ""

        def run(cmd, **kw):
            calls.append(cmd)
            return R(codes[len(calls) - 1])
        return run, calls

    def test_retry_then_ok(self):
        run, calls = self.fake([128, 0])
        self.assertEqual(self.check.push("gov", run=run, sleep=lambda s: None), "")
        self.assertEqual(len(calls), 2)

    def test_gives_up_after_tries(self):
        run, calls = self.fake([128] * self.check.PUSH_TRIES)
        err = self.check.push("gov", run=run, sleep=lambda s: None)
        self.assertIn("gnutls", err)
        self.assertEqual(len(calls), self.check.PUSH_TRIES)
