import pandas as pd, plotly.express as px
from sqlalchemy import text
from apps.db.engine import engine

q = """
SELECT name, category, lat, lon, district,
       (has_intl_card + has_multilang_menu + good_price_flag) AS friendliness
FROM poi
WHERE lat IS NOT NULL AND lon IS NOT NULL
LIMIT 5000
"""
df = pd.read_sql(text(q), engine)

fig = px.scatter_mapbox(
    df, lat="lat", lon="lon",
    color="friendliness", color_continuous_scale="Viridis",
    hover_name="name",
    hover_data={'district':True,'category':True,'lat':False,'lon':False},
    zoom=10, height=700, size_max=10,
    mapbox_style="open-street-map"
)
fig.update_layout(margin=dict(l=0,r=0,t=0,b=0))

# HTML로 저장(웹/발표에서 클릭 가능)
fig.write_html("charts/poi_map_plotly.html", include_plotlyjs="cdn")
print("[html] charts/poi_map_plotly.html")

# PNG로도 저장하고 싶으면(위에 kaleido 설치 필요)
# fig.write_image("charts/poi_map_plotly.png", scale=2)