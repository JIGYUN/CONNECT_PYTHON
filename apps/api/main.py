# apps/api/main.py
# Usage:
#   python -m apps.api.main ingest --csv data/places_normalized.csv --geocode
#   python -m apps.api.main viz
#   python -m apps.api.main harvest --source both --max 400 --deep --outfile data/harvested.csv
#   python -m apps.api.main initdb

from __future__ import annotations

import argparse
import os
import re
from typing import List, Optional, Dict

import pandas as pd
import chardet
from dotenv import load_dotenv

from apps.db.engine import engine
from apps.db.repo import bulk_upsert
from apps.eda.quick_eda_db import summarize
from apps.eda.plot_utils import bar_plot
from apps.eda.map_folium import build_map

# harvest helpers (별도 파일)
from apps.sources.mukbangmap_harvest import harvest_list as harvest_mukbang
from apps.sources.youtube_harvest import search_videos_by_query

# Kakao Local (HTTPX)
from apps.scripts.kakao_local import geocode, search_keyword

from apps.eda.dedupe import cluster_by_name_addr

from apps.eda.qa_report import make_qa

load_dotenv()

# ---------------------------------------------------------------------
# 경로 기본값
# ---------------------------------------------------------------------
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
DATA_DIR = os.path.join(ROOT_DIR, "data")
CHART_DIR = os.path.join(ROOT_DIR, "charts")
SQL_DIR = os.path.join(ROOT_DIR, "sql")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(CHART_DIR, exist_ok=True)

# ---------------------------------------------------------------------
# 공통 스키마
# ---------------------------------------------------------------------
REQUIRED_COLS = [
    "name", "road_addr", "jibun_addr", "si", "gu", "dong", "phone", "category",
    "lat", "lng", "program", "season", "episode", "source_link", "note"
]


# ---------------------------------------------------------------------
# 정규화/로드
# ---------------------------------------------------------------------
def normalize_name(s: str) -> str:
    if not isinstance(s, str):
        return ""
    s = s.lower().strip()
    s = re.sub(r"\(.*?\)", "", s)
    s = re.sub(r"[^0-9a-z가-힣\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"(본점|[\d]+호점)$", "", s).strip()
    return s


def load_csv(path: str) -> pd.DataFrame:
    if not os.path.exists(path):
        raise FileNotFoundError(f"입력 파일이 없습니다: {path}\n현재 작업폴더: {os.getcwd()}")

    ext = os.path.splitext(path)[1].lower()
    if ext in [".xlsx", ".xls"]:
        df = pd.read_excel(path)  # requires openpyxl (in requirements)
    else:
        try:
            df = pd.read_csv(path)
        except UnicodeDecodeError:
            with open(path, "rb") as f:
                raw = f.read(1_000_000)
            enc = chardet.detect(raw).get("encoding") or "utf-8"
            # 구분자 자동 추정
            df = pd.read_csv(path, encoding=enc, sep=None, engine="python")

    # 필수 컬럼 보정
    for c in REQUIRED_COLS:
        if c not in df.columns:
            df[c] = None

    # 타입/정규화/중복
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lng"] = pd.to_numeric(df["lng"], errors="coerce")
    df["name_norm"] = df["name"].apply(normalize_name)
    df["road_addr_norm"] = df["road_addr"].fillna("").str.strip()
    df["dup_key"] = df["name_norm"] + "|" + df["road_addr_norm"]
    df = df.sort_values(["name_norm", "road_addr_norm"]).drop_duplicates(subset=["dup_key"], keep="first")
    return df


# ---------------------------------------------------------------------
# 지오코딩 보완
# ---------------------------------------------------------------------
def maybe_geocode_row(r):
    """좌표가 없으면 주소→키워드 순으로, 매칭 신뢰도(score) 붙여서 넣는다."""
    if pd.notna(r.get("lat")) and pd.notna(r.get("lng")):
        r["geo_conf"] = 1.0
        return r

    # 1) 주소로 직접 지오코딩
    addr = r.get("road_addr") or r.get("jibun_addr")
    if addr:
        doc = geocode(addr)
        if doc:
            r["lat"] = float(doc.get("y")) if doc.get("y") else None
            r["lng"] = float(doc.get("x")) if doc.get("x") else None
            r["road_addr"] = (doc.get("road_address") or {}).get("address_name") or r.get("road_addr")
            r["geo_conf"] = 0.9
            return r

    # 2) 키워드 + 지역 바이어스
    q = f"{r.get('name','')}".strip()
    if q:
        docs = search_keyword(q, size=5, si=r.get("si"), gu=r.get("gu"))
        if docs:
            cand = docs[0]
            r["lat"] = float(cand.get("y")) if cand.get("y") else None
            r["lng"] = float(cand.get("x")) if cand.get("x") else None
            r["road_addr"] = cand.get("road_address_name") or r.get("road_addr")
            # 이름 유사도 간단 스코어
            name = str(r.get("name") or "")
            cand_name = str(cand.get("place_name") or "")
            sim = 1.0 if name == cand_name else (0.7 if name in cand_name or cand_name in name else 0.5)
            r["geo_conf"] = min(0.85, 0.5 + sim/2 + cand.get("_score",0)/10)
    return r

# ---------------------------------------------------------------------
# ingest: CSV/XLSX -> DB 업서트 + clean CSV 저장
# ---------------------------------------------------------------------
def cmd_ingest(csv_path: str, do_geocode: bool):
    df = load_csv(csv_path)
    if do_geocode:
        df = df.apply(maybe_geocode_row, axis=1)

    # NaN → None
    df = df.where(pd.notna(df), None)

    # 🔥 유사도 기반 중복 제거(엄격도 90~95 권장)
    kept, removed = cluster_by_name_addr(df, threshold=92)
    print(f"[CLEAN] dedupe: kept={len(kept)}, removed={len(removed)}")

    for col in ("lat", "lng"):
        if col in kept.columns:
            kept[col] = kept[col].apply(lambda x: round(float(x), 7) if (x is not None) else None)

    rows = kept.to_dict(orient="records")
    with engine.begin() as conn:
        n = bulk_upsert(conn, rows)
    print(f"[INGEST] upserted rows: {n}")

    out_csv = os.path.join(DATA_DIR, "places_clean.csv")
    kept.to_csv(out_csv, index=False)
    print(f"[SAVE] {out_csv}")


# ---------------------------------------------------------------------
# viz: charts + folium maps (안전 가드 포함)
# ---------------------------------------------------------------------
def cmd_viz():
    csv_path = os.path.join(DATA_DIR, "places_clean.csv")
    if not os.path.exists(csv_path):
        raise RuntimeError(f"먼저 ingest를 실행해 places_clean.csv 를 생성하세요. 찾은 경로: {csv_path}")

    df = pd.read_csv(csv_path)
    for c in ("lat", "lng"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    print("[SUMMARY]", {
        "rows": int(len(df)),
        "programs": int(df["program"].nunique()) if "program" in df.columns else 0,
        "categories": int(df["category"].nunique()) if "category" in df.columns else 0,
    })

    os.makedirs(CHART_DIR, exist_ok=True)

    # 차트: 존재/데이터 있을 때만 생성
    try:
        if "program" in df.columns and df["program"].notna().any():
            prog = df["program"].fillna("unknown").value_counts()
            if len(prog) > 0:
                bar_plot(prog, "프로그램별 장소 수", "program", "count",
                         os.path.join(CHART_DIR, "plot_program_counts.png"))
                print("[VIZ] plot_program_counts.png 생성")
        else:
            print("[SKIP] program 컬럼이 없거나 비어있음")

        if "category" in df.columns and df["category"].notna().any():
            cat = df["category"].fillna("미상").value_counts().head(10)
            if len(cat) > 0:
                bar_plot(cat, "카테고리 TOP10", "category", "count",
                         os.path.join(CHART_DIR, "plot_top_categories.png"))
                print("[VIZ] plot_top_categories.png 생성")
        else:
            print("[SKIP] category 컬럼이 없거나 비어있음")

        if "gu" in df.columns and df["gu"].notna().any():
            gu = df["gu"].fillna("미상").value_counts().head(10)
            if len(gu) > 0:
                bar_plot(gu, "구 TOP10", "gu", "count",
                         os.path.join(CHART_DIR, "plot_top_gu.png"))
                print("[VIZ] plot_top_gu.png 생성")
        else:
            print("[SKIP] gu 컬럼이 없거나 비어있음")
    except Exception as e:
        print(f"[WARN] 차트 생성 중 오류: {e}")

    # 지도
    try:
        has_coords = all(col in df.columns for col in ("lat", "lng")) and df["lat"].notna().any() and df["lng"].notna().any()
        if has_coords:
            sub_all = df.dropna(subset=["lat", "lng"])
            m_all = build_map(sub_all)
            m_all.save(os.path.join(CHART_DIR, "places_map_all.html"))
            print("[VIZ] places_map_all.html 생성")

            if "program" in df.columns:
                for prog in df["program"].dropna().unique():
                    sub = df[(df["program"] == prog) & df["lat"].notna() & df["lng"].notna()]
                    if len(sub) == 0:
                        continue
                    build_map(sub).save(os.path.join(CHART_DIR, f"places_map_{prog}.html"))
                    print(f"[VIZ] places_map_{prog}.html 생성")
        else:
            print("[SKIP] lat/lng 유효값이 없어 지도 생성을 건너뜀")
    except Exception as e:
        print(f"[WARN] 지도 생성 중 오류: {e}")

    print(f"[VIZ] charts 생성 완료: {CHART_DIR}")


# ---------------------------------------------------------------------
# harvest: 웹 소스(최자로드/성시경/유튜브) → CSV 정규화
# ---------------------------------------------------------------------
def _fill_geocode(row: Dict) -> Dict:
    # 좌표/주소 보완(Kakao)
    if row.get("lat") and row.get("lng"):
        return row

    addr = row.get("road_addr")
    if addr:
        try:
            doc = geocode(addr)
            if doc:
                row["lat"] = float(doc.get("y")) if doc.get("y") else None
                row["lng"] = float(doc.get("x")) if doc.get("x") else None
                row["road_addr"] = doc.get("road_address") or row.get("road_addr")
                return row
        except Exception:
            pass

    q = f"{row.get('name','')} {row.get('gu','') or row.get('region_hint','')}".strip()
    if q:
        try:
            docs = search_keyword(q, size=1)
            if docs:
                d = docs[0]
                row["lat"] = float(d.get("y")) if d.get("y") else None
                row["lng"] = float(d.get("x")) if d.get("x") else None
                row["road_addr"] = d.get("road_address_name") or row.get("road_addr")
        except Exception:
            pass
    return row


def cmd_harvest(source: str, max_items: int = 400, deep: bool = False, outfile: Optional[str] = None):
    """
    source: choiza | ssg | both
    """
    rows: List[Dict] = []
    cj = ssg = y_ssg = y_cj = 0

    if source in ("choiza", "cjroad", "both"):
        yt_queries = ["최자로드", "최자 맛집", "최자로드 맛집"]
        for q in yt_queries:
            part = search_videos_by_query(q, max_results=max_items // len(yt_queries), program="choizaroad")
            rows += part
            print(f"[HARVEST] youtube cj '{q}': {len(part)}")

    if source in ("ssg", "sungsikyung", "both"):
        # 유튜브: 여러 쿼리로 확대
        yt_queries = ["성시경 먹을텐데", "성시경 맛집", "먹을텐데 맛집"]
        for q in yt_queries:
            part = search_videos_by_query(q, max_results=max_items // len(yt_queries), program="sungsikyung")
            rows += part
            print(f"[HARVEST] youtube ssg '{q}': {len(part)}")

        # 유튜브: 성시경 먹을텐데
        try:
            part = search_videos_by_query("성시경 먹을텐데", max_results=max_items, program="sungsikyung")
            y_ssg = len(part); rows += part
            print(f"[HARVEST] youtube ssg: {y_ssg}")
        except Exception as e:
            print(f"[HARVEST] youtube ssg error: {e}")

    # 유튜브: 최자로드 키워드도 보조로 추가
    if source in ("choiza", "cjroad", "both"):
        try:
            part = search_videos_by_query("최자로드", max_results=max_items, program="choizaroad")
            y_cj = len(part); rows += part
            print(f"[HARVEST] youtube choiza: {y_cj}")
        except Exception as e:
            print(f"[HARVEST] youtube choiza error: {e}")

    print(f"[HARVEST] total collected: {len(rows)} (cj={cj}, ssg={ssg}, y_ssg={y_ssg}, y_cj={y_cj})")

    if not rows:
        print("[HARVEST] 0건입니다. 가능 원인: (1) 사이트 구조 변경/차단 (2) YOUTUBE_API_KEY 미설정")
        print(" - 유튜브 키 설정 후 다시 실행: setx YOUTUBE_API_KEY \"YOUR_KEY\" (새 창에서 반영)")
        return

    # 스키마 정규화
    norm: List[Dict] = []
    for r in rows[:max_items*3]:
        norm.append({
            "name": r.get("name"),
            "road_addr": r.get("road_addr"),
            "jibun_addr": None,
            "si": None,
            "gu": r.get("region_hint"),
            "dong": None,
            "phone": None,
            "category": r.get("category"),
            "lat": r.get("lat"),
            "lng": r.get("lng"),
            "program": r.get("program"),
            "season": None,
            "episode": None,
            "source_link": r.get("source_link"),
            "note": None,
        })

    # 좌표/주소 보완
    filled = [_fill_geocode(x) for x in norm]

    df = pd.DataFrame(filled).where(pd.notna, None)
    outp = outfile or os.path.join(DATA_DIR, "harvested.csv")
    df.to_csv(outp, index=False, encoding="utf-8")
    print(f"[HARVEST] rows saved: {len(df)} -> {outp}")


# ---------------------------------------------------------------------
# initdb: sql/001_schema.sql 적용 (선택)
# ---------------------------------------------------------------------
def cmd_initdb():
    sql_path = os.path.join(SQL_DIR, "001_schema.sql")
    if not os.path.exists(sql_path):
        raise FileNotFoundError(f"스키마 파일 없음: {sql_path}")

    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        with open(sql_path, "r", encoding="utf-8") as f:
            script = f.read()
        statements = [s.strip() for s in script.split(";") if s.strip()]
        for stmt in statements:
            cur.execute(stmt)
        raw.commit()
        print("[INITDB] schema applied.")
    finally:
        raw.close()


# ---------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")

    ap_ing = sub.add_parser("ingest")
    ap_ing.add_argument("--csv", required=True, help="입력 CSV/XLSX 경로")
    ap_ing.add_argument("--geocode", action="store_true", help="좌표 없을 때 Kakao로 보완")

    sub.add_parser("viz")

    ap_h = sub.add_parser("harvest")
    ap_h.add_argument("--source", required=True, choices=["choiza", "cjroad", "ssg", "sungsikyung", "both"])
    ap_h.add_argument("--max", type=int, default=400)
    ap_h.add_argument("--deep", action="store_true", help="장소 상세 페이지까지 스캔해 주소 추출")
    ap_h.add_argument("--outfile", default=None)

    sub.add_parser("initdb")

    args = ap.parse_args()
    if args.cmd == "ingest":
        cmd_ingest(args.csv, args.geocode)
    elif args.cmd == "viz":
        cmd_viz()
    elif args.cmd == "harvest":
        cmd_harvest(args.source, args.max, args.deep, args.outfile)
    elif args.cmd == "initdb":
        cmd_initdb()
    else:
        ap.print_help()


    qa = make_qa(df)
    qa_out = os.path.join(DATA_DIR, "qa_report.csv")
    qa.to_csv(qa_out, index=False)
    print(f"[QA] 보고서 저장: {qa_out} (결측/낮은 신뢰도 표시)")

if __name__ == "__main__":
    main()