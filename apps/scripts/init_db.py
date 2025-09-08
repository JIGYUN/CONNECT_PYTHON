# scripts/init_db.py
# 1) Create schema from sql/001_schema.sql
# 2) Insert a few sample POIs and print top list
import sys, pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parents[1]))

from pathlib import Path
from sqlalchemy import text
from apps.db.engine import engine
from apps.db.repo import upsert_poi, top_goodstay

def run_sql_file(path: Path):
    sql = path.read_text(encoding="utf-8")
    with engine.connect() as conn:
        for stmt in [s.strip() for s in sql.split(';') if s.strip()]:
            conn.execute(text(stmt))
        conn.commit()

def seed_sample():
    rows = [
        {"source":"sample","ext_id":"md_rest_1","name":"Myeongdong K-BBQ","category":"restaurant","lat":37.563,"lon":126.982,"district":"Jung-gu","has_intl_card":1,"has_multilang_menu":1,"good_price_flag":1},
        {"source":"sample","ext_id":"hd_cafe_2","name":"Hongdae Sweet Cafe","category":"cafe","lat":37.555,"lon":126.923,"district":"Mapo-gu","has_intl_card":1,"has_multilang_menu":1,"good_price_flag":0},
        {"source":"sample","ext_id":"js_stay_3","name":"Jamsil GoodStay","category":"stay","lat":37.514,"lon":127.103,"district":"Songpa-gu","has_intl_card":1,"has_multilang_menu":0,"good_price_flag":1},
    ]
    with engine.begin() as conn:
        upsert_poi(conn, rows)
        out = top_goodstay(conn, district=None, limit=10)
        print("Top GoodStay/GoodEat:", out)

if __name__ == "__main__":
    schema_path = Path(__file__).parent.parent / "sql" / "001_schema.sql"
    run_sql_file(schema_path)
    seed_sample()
    print("Done.")