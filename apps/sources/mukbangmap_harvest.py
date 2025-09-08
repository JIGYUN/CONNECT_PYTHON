from __future__ import annotations
import httpx, re
from bs4 import BeautifulSoup
from typing import List, Dict

BASE = "https://www.mukbangmap.com"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; kpop-harvester/1.0)"}

def _get(url: str) -> str:
    with httpx.Client(timeout=20, headers=HEADERS, follow_redirects=True) as c:
        r = c.get(url)
        r.raise_for_status()
        return r.text

def _parse_list(html: str) -> List[Dict]:
    soup = BeautifulSoup(html, "lxml")
    rows: List[Dict] = []
    seen = set()

    # 1) 카드 내 place 링크
    for a in soup.select('a[href*="/place/"]'):
        name = (a.get_text(" ").strip() or None)
        href = a.get("href")
        if not name or not href:
            continue
        link = href if href.startswith("http") else f"{BASE}{href}"
        if link in seen:
            continue
        seen.add(link)

        card = a.find_parent(["article","div","li"]) or a
        meta = card.get_text(" ").strip() if card else ""
        region = None
        for tok in ["서울","부산","인천","대구","대전","광주","울산","세종",
                    "경기","강원","충남","충북","전남","전북","경남","경북","제주"]:
            if tok in meta: region = tok; break
        rows.append({"name": name, "source_link": link, "region_hint": region})
    return rows

def harvest_list(slug: str, max_items: int = 500, deep: bool = False) -> List[Dict]:
    """
    slug: 'cjroad'(최자로드) | 'ssg'(성시경)
    returns: [{name, source_link, region_hint, road_addr?, program}]
    """
    # 기본 리스트 URL 시도
    urls = [f"{BASE}/list/kr/{slug}"]
    # 예비: /kr/{slug}/list, /list/{slug}
    urls += [f"{BASE}/kr/{slug}/list", f"{BASE}/list/{slug}"]

    # 최후: 검색 페이지 (구조가 다르면 검색으로 회수)
    search_q = "최자로드" if slug == "cjroad" else "성시경"
    urls += [f"{BASE}/search?q={search_q}"]

    rows: List[Dict] = []
    for u in urls:
        try:
            html = _get(u)
            part = _parse_list(html)
            if part:
                rows.extend(part)
                break
        except Exception:
            continue

    # program 라벨 붙이기
    program = "choizaroad" if slug == "cjroad" else "sungsikyung"
    for r in rows:
        r["program"] = program
        r.setdefault("road_addr", None)
        r.setdefault("category", None)

    # deep 모드: 상세 페이지에서 주소 힌트 더 캐기
    if deep:
        out = []
        addr_pat = re.compile(r"(?:도로명주소|주소)[:\s]*([^\n<]{4,120})")
        for r in rows[:max_items]:
            try:
                dhtml = _get(r["source_link"])
                # 1) 카카오맵 링크 앵커
                s = BeautifulSoup(dhtml, "lxml")
                a = s.select_one("a[href*='map.kakao.com']")
                if a and a.get_text(strip=True):
                    r["road_addr"] = a.get_text(" ").strip()
                else:
                    m = addr_pat.search(s.get_text(" "))
                    if m: r["road_addr"] = m.group(1).strip()
            except Exception:
                pass
            out.append(r)
        rows = out

    return rows[:max_items]