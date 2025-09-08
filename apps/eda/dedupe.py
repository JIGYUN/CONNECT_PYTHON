from rapidfuzz import fuzz, process
import pandas as pd

def cluster_by_name_addr(df: pd.DataFrame, name_col="name", addr_col="road_addr", gu_col="gu", threshold=90):
    """
    이름+주소(또는 구) 유사도로 클러스터링하고 대표 한 건만 남긴다.
    threshold: 0~100 (높을수록 엄격)
    """
    if df.empty: return df, pd.DataFrame()
    work = df.copy()
    work["_key"] = work[name_col].fillna("").str.lower().str.replace(r"\s+", " ", regex=True) + " | " + \
                   work[addr_col].fillna("").str.lower()
    # 주소가 없다면 구/동으로 대체 키
    mask = work[addr_col].isna() | (work[addr_col].str.len() < 4)
    work.loc[mask, "_key"] = work[name_col].fillna("").str.lower().str.replace(r"\s+", " ", regex=True) + " | " + \
                             work[gu_col].fillna("").str.lower()

    taken = set(); groups = []
    for i, row in work.iterrows():
        if i in taken: continue
        key = row["_key"]
        # 후보: 같은 구 또는 같은 첫글자 이름
        cand = work[(work[gu_col] == row[gu_col]) | (work[name_col].str[0] == str(row[name_col])[:1])]
        matches = []
        for j, r2 in cand.iterrows():
            if j in taken: continue
            score = fuzz.token_set_ratio(key, r2["_key"])
            if score >= threshold:
                taken.add(j)
                matches.append((j, score))
        groups.append(matches)

    # 대표 선택: (lat,lng) 존재 + source_link 있는 것 우선
    keep_idx = []
    for g in groups:
        if not g: continue
        sub = work.loc[[idx for idx, _ in g]].copy()
        sub["_prio"] = sub["lat"].notna().astype(int) + sub["lng"].notna().astype(int) + sub["source_link"].notna().astype(int)
        keep_idx.append(int(sub.sort_values(["_prio"], ascending=False).index[0]))
    kept = df.loc[keep_idx].copy()
    removed = df.drop(index=keep_idx).copy()
    return kept, removed