import pandas as pd

def summarize(df: pd.DataFrame):
    return {
        "rows": int(len(df)),
        "programs": int(df["program"].nunique()) if "program" in df.columns else 0,
        "categories": int(df["category"].nunique()) if "category" in df.columns else 0,
    }

def top_counts(df: pd.DataFrame, col: str, n: int = 10):
    if col not in df.columns:
        return df
    return df[col].fillna("미상").value_counts().head(n)