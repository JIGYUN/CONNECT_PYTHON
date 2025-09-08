from typing import Optional, Dict, Any, Iterable
from sqlalchemy import text
import math

UPSERT_PLACE_SQL = text("""
INSERT INTO place
(name, road_addr, jibun_addr, si, gu, dong, phone, category, lat, lng)
VALUES (:name, :road_addr, :jibun_addr, :si, :gu, :dong, :phone, :category, :lat, :lng)
ON DUPLICATE KEY UPDATE
  phone=VALUES(phone),
  category=VALUES(category),
  lat=VALUES(lat),
  lng=VALUES(lng),
  updated_at=NOW();
""")

INSERT_SOURCE_SQL = text("""
INSERT INTO program_source (program, season, episode, source_link)
VALUES (:program, :season, :episode, :source_link);
""")

FIND_PLACE_ID_SQL = text("""
SELECT id FROM place WHERE name = :name AND road_addr <=> :road_addr LIMIT 1;
""")

FIND_SOURCE_ID_SQL = text("""
SELECT id FROM program_source
WHERE program=:program AND (episode <=> :episode) AND (source_link <=> :source_link)
ORDER BY id DESC LIMIT 1;
""")

LINK_SQL = text("""
INSERT IGNORE INTO place_source_map (place_id, source_id, note)
VALUES (:place_id, :source_id, :note);
""")

def _none_if_nan(v):
    try:
        if isinstance(v, float) and math.isnan(v):
            return None
    except Exception:
        pass
    return v

def upsert_place(conn, row: Dict[str, Any]) -> int:
    safe = {k: _none_if_nan(v) for k, v in row.items()}
    conn.execute(UPSERT_PLACE_SQL, safe)
    place_id = conn.execute(FIND_PLACE_ID_SQL, {
        "name": safe["name"], "road_addr": safe.get("road_addr")
    }).scalar()
    return int(place_id)

def get_or_create_source(conn, program: str, season: Optional[int], episode: Optional[str], source_link: Optional[str]) -> int:
    season = _none_if_nan(season)
    episode = _none_if_nan(episode)
    source_link = _none_if_nan(source_link)

    sid = conn.execute(FIND_SOURCE_ID_SQL, {
        "program": program, "episode": episode, "source_link": source_link
    }).scalar()
    if sid:
        return int(sid)
    res = conn.execute(INSERT_SOURCE_SQL, {
        "program": program, "season": season, "episode": episode, "source_link": source_link
    })
    return int(res.lastrowid)

def link_place_source(conn, place_id: int, source_id: int, note: Optional[str] = None):
    conn.execute(LINK_SQL, {"place_id": place_id, "source_id": source_id, "note": note})

def bulk_upsert(conn, rows: Iterable[Dict[str, Any]]) -> int:
    count = 0
    for r in rows:
        pid = upsert_place(conn, r)
        if r.get("program") or r.get("episode") or r.get("source_link"):
            sid = get_or_create_source(conn, r.get("program"), r.get("season"), r.get("episode"), r.get("source_link"))
            link_place_source(conn, pid, sid, r.get("note"))
        count += 1
    return count