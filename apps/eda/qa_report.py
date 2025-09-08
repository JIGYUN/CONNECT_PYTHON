import pandas as pd

def make_qa(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["missing_latlng"] = df["lat"].isna() | df["lng"].isna()
    df["low_conf"] = df.get("geo_conf", 1.0) < 0.6
    df["weak_addr"] = df["road_addr"].isna() | (df["road_addr"].astype(str).str.len() < 6)
    return df[["name","road_addr","si","gu","dong","program","source_link","lat","lng","geo_conf","missing_latlng","low_conf","weak_addr"]]