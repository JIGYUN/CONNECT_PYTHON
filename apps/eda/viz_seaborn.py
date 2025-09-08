import os, platform
import pandas as pd
import seaborn as sns
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from sqlalchemy import text
from apps.db.engine import engine

def set_korean_font():
    sysname = platform.system()
    font_path = None
    if sysname == "Windows":
        font_path = r"C:\Windows\Fonts\malgun.ttf"                     # 맑은 고딕
    elif sysname == "Darwin":
        font_path = "/System/Library/Fonts/AppleSDGothicNeo.ttc"       # 애플 SD 고딕
    else:  # Linux
        candidates = [
            "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        ]
        for p in candidates:
            if os.path.exists(p):
                font_path = p
                break

    if font_path and os.path.exists(font_path):
        font_name = fm.FontProperties(fname=font_path).get_name()
        plt.rcParams["font.family"] = font_name
        print(f"[font] Using: {font_name}")
    else:
        print("[warn] 한글 폰트를 찾지 못했습니다. NanumGothic 또는 NotoSansCJK를 설치해 주세요.")

    # 마이너스 기호 깨짐 방지
    plt.rcParams["axes.unicode_minus"] = False

# ---- 메인 ----
set_korean_font()
sns.set_theme(style="whitegrid")

q = """
SELECT district,
       COUNT(*)                            AS poi_cnt,
       SUM(has_intl_card)                  AS intl_cnt,
       SUM(has_multilang_menu)             AS mlang_cnt,
       SUM(good_price_flag)                AS good_cnt
FROM poi
WHERE district IS NOT NULL AND district <> 'Unknown'
GROUP BY district
ORDER BY poi_cnt DESC
LIMIT 10
"""
df = pd.read_sql(text(q), engine)

melted = df.melt(
    id_vars="district",
    value_vars=["intl_cnt", "mlang_cnt", "good_cnt"],
    var_name="signal",
    value_name="count"
)

plt.figure(figsize=(10, 6))
ax = sns.barplot(data=melted, x="district", y="count", hue="signal")
ax.set_xlabel("구")
ax.set_ylabel("건수")
plt.xticks(rotation=30, ha="right")
plt.tight_layout()
os.makedirs("charts", exist_ok=True)
python -m apps.eda.map_foliumplt.savefig("charts/sns_friendliness_top10.png", dpi=150)
print("[chart] charts/sns_friendliness_top10.png")