"""Part 1-5 の完成版ダッシュボード（dashboards/inquiry_triage.dash）を作る

Snowflake Dashboards の .dash ファイル（JSON、version 2）を書き出す。タイルはすべて
ビュー tm_handson.core.inquiry_routes（Part 1-4）を読む。書式は公開されていないため、
Snowsight の CoCo が作った .dash と同じ形に合わせている（2026-12-12 時点）。

使い方:
  python tools/build_dashboard.py                 書き出すだけ
  python tools/build_dashboard.py --check <接続名>  各タイルの SQL を、フィルタと階層の
                                                   置き換えを当てて実行し、件数を表示する
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dashboards" / "inquiry_triage.dash"
SRC = "tm_handson.core.inquiry_routes"

# 振り分け先の色（どのタイルでも同じ色にする）
ROUTES = ["エージェントが回答", "用件を確認", "直ちに有人対応", "手続きの窓口へ", "他商品の窓口へ"]
ROUTE_COLORS = ["#29B5E8", "#F2A93B", "#D45B5B", "#8A96A3", "#B9C3CE"]
ROUTE_SCALE = {"domain": ROUTES, "range": ROUTE_COLORS}

# 区分で絞るフィルタ（すべての照会のタイルに付ける）
F_TYPE = "{{ filter('inquiry_type', 'INQUIRY_TYPE_LABEL') }}"
# 振り分け先 → 区分 → 照会 の階層（棒グラフで掘り下げると、他のタイルもその範囲に絞られる）
H_ROWS = "{{ hierarchy_rows('route_h') }}"
H_KEY = "{{ hierarchy_key('route_h') }}"


def ds(columns: list[tuple[str, str]], sql: str, flt: bool = True, hier: bool = True) -> dict:
    d = {"type": "sql", "columns": [{"name": n, "type": t} for n, t in columns]}
    if flt:
        d["filter_bindings"] = [{"filter_id": "inquiry_type"}]
    if hier:
        d["hierarchy_bindings"] = [{"hierarchy_id": "route_h"}]
    d["sql"] = sql.strip("\n")
    return d


def where(*extra: str) -> str:
    conds = [F_TYPE, H_ROWS, *extra]
    return "WHERE\n    " + "\n    AND ".join(conds)


DATASOURCES = {
    # 今朝の照会: KPI
    "ds-kpi": ds([("TOTAL", "NUMBER"), ("AGENT_PCT", "NUMBER"), ("URGENT", "NUMBER"), ("NEAR", "NUMBER")], f"""
SELECT
    COUNT(*)                                                        AS TOTAL,
    ROUND(100 * COUNT_IF(ROUTE = 'agent') / NULLIF(COUNT(*), 0))   AS AGENT_PCT,
    COUNT_IF(ROUTE = 'human_urgent')                                AS URGENT,
    COUNT_IF(NEAR_THRESHOLD)                                        AS NEAR
FROM {SRC}
{where()}"""),
    # 振り分け先 → 区分 → 照会 の掘り下げ
    "ds-route-drill": ds([("INQUIRIES", "NUMBER"), ("MAX_URGENCY", "NUMBER")], f"""
SELECT
    {H_KEY},
    COUNT(*)           AS INQUIRIES,
    MAX(URGENCY_SCORE) AS MAX_URGENCY
FROM {SRC}
{where()}
GROUP BY
    {H_KEY}
ORDER BY
    INQUIRIES DESC"""),
    # 振り分けルールの地図（照会1件が1点）
    "ds-rule-map": ds([("INQUIRY_ID", "NUMBER"), ("ID_LABEL", "VARCHAR"), ("URGENCY_SCORE", "NUMBER"),
                       ("AGENT_PROBABILITY", "NUMBER"), ("ROUTE_LABEL", "VARCHAR"), ("INQUIRY_TYPE_LABEL", "VARCHAR"),
                       ("INQUIRY_TEXT_DISPLAY", "VARCHAR")], f"""
SELECT
    INQUIRY_ID,
    'ID ' || INQUIRY_ID AS ID_LABEL,
    URGENCY_SCORE,
    AGENT_PROBABILITY,
    ROUTE_LABEL,
    INQUIRY_TYPE_LABEL,
    INQUIRY_TEXT_DISPLAY
FROM {SRC}
{where()}
ORDER BY
    INQUIRY_ID"""),
    # 受付時刻と緊急度
    "ds-timeline": ds([("RECEIVED_AT", "TIMESTAMP_NTZ"), ("ID_LABEL", "VARCHAR"), ("URGENCY_SCORE", "NUMBER"),
                       ("ROUTE_LABEL", "VARCHAR"), ("INQUIRY_TYPE_LABEL", "VARCHAR")], f"""
SELECT
    RECEIVED_AT,
    'ID ' || INQUIRY_ID AS ID_LABEL,
    URGENCY_SCORE,
    ROUTE_LABEL,
    INQUIRY_TYPE_LABEL
FROM {SRC}
{where()}
ORDER BY
    RECEIVED_AT"""),
    # 要対応の一覧（緊急度の高い順。個人情報を含む可能性が高い照会は伏せた文を出す）
    "ds-queue": ds([("受付", "VARCHAR"), ("ID", "NUMBER"), ("振り分け先", "VARCHAR"), ("区分", "VARCHAR"),
                    ("緊急度", "NUMBER"), ("閾値の手前", "VARCHAR"), ("答える確率", "NUMBER"),
                    ("個人情報の確率", "NUMBER"), ("照会", "VARCHAR")], f"""
SELECT
    TO_CHAR(RECEIVED_AT, 'HH24:MI')     AS "受付",
    INQUIRY_ID                          AS "ID",
    ROUTE_LABEL                         AS "振り分け先",
    INQUIRY_TYPE_LABEL                  AS "区分",
    URGENCY_SCORE                       AS "緊急度",
    IFF(NEAR_THRESHOLD, '要注意', '')   AS "閾値の手前",
    AGENT_PROBABILITY                   AS "答える確率",
    PERSONAL_INFO_PROBABILITY           AS "個人情報の確率",
    INQUIRY_TEXT_DISPLAY                AS "照会"
FROM {SRC}
{where()}
ORDER BY
    URGENCY_SCORE DESC"""),
    # 区分のフィルタの選択肢
    "ds-type-options": ds([("INQUIRY_TYPE_LABEL", "VARCHAR")], f"""
SELECT DISTINCT
    INQUIRY_TYPE_LABEL
FROM {SRC}
ORDER BY
    INQUIRY_TYPE_LABEL""", flt=False, hier=False),
    # ルールの検証: 緊急度の閾値を変えたときに、直ちに有人対応へ回る件数
    "ds-sensitivity": ds([("THRESHOLD", "NUMBER"), ("URGENT", "NUMBER"), ("IS_CURRENT", "VARCHAR")], f"""
WITH t AS (
    SELECT ROUND(0.8 + SEQ4() * 0.1, 1)::FLOAT AS THRESHOLD
    FROM TABLE(GENERATOR(ROWCOUNT => 13))   -- 0.8〜2.0
)
SELECT
    t.THRESHOLD,
    COUNT_IF(r.URGENCY_SCORE >= t.THRESHOLD)          AS URGENT,
    IFF(t.THRESHOLD = 1.5, 'いまの閾値', '')          AS IS_CURRENT
FROM t
CROSS JOIN {SRC} r
WHERE
    {F_TYPE}
GROUP BY
    t.THRESHOLD
ORDER BY
    t.THRESHOLD""", hier=False),
    # ルールの検証: 「confidence だけで止める」ルールと、いまのルール（確率の合計で止める）の比較
    "ds-rule-compare": ds([("RULE", "VARCHAR"), ("ROUTE_LABEL", "VARCHAR"), ("INQUIRIES", "NUMBER")], f"""
WITH r AS (
    SELECT
        ROUTE_LABEL AS CURRENT_ROUTE,
        CASE
            WHEN URGENCY_SCORE >= 1.5          THEN '直ちに有人対応'
            WHEN INQUIRY_TYPE = 'out_of_scope' THEN '他商品の窓口へ'
            WHEN INQUIRY_TYPE = 'procedure'    THEN '手続きの窓口へ'
            WHEN TYPE_CONFIDENCE < 0.5         THEN '用件を確認'
            ELSE 'エージェントが回答'
        END AS CONFIDENCE_ROUTE
    FROM {SRC}
    WHERE
        {F_TYPE}
)
SELECT 'いまのルール（確率の合計 < 0.6 で確認）' AS RULE, CURRENT_ROUTE AS ROUTE_LABEL, COUNT(*) AS INQUIRIES FROM r GROUP BY 1, 2
UNION ALL
SELECT 'confidence < 0.5 で確認', CONFIDENCE_ROUTE, COUNT(*) FROM r GROUP BY 1, 2
ORDER BY
    1, 3 DESC""", hier=False),
    "ds-rule-diff": ds([("ID", "NUMBER"), ("区分", "VARCHAR"), ("confidence", "NUMBER"), ("答える確率", "NUMBER"),
                        ("いまのルール", "VARCHAR"), ("confidence だけのルール", "VARCHAR"), ("照会", "VARCHAR")], f"""
SELECT
    INQUIRY_ID           AS "ID",
    INQUIRY_TYPE_LABEL   AS "区分",
    TYPE_CONFIDENCE      AS "confidence",
    AGENT_PROBABILITY    AS "答える確率",
    ROUTE_LABEL          AS "いまのルール",
    '用件を確認'         AS "confidence だけのルール",
    INQUIRY_TEXT_DISPLAY AS "照会"
FROM {SRC}
WHERE
    {F_TYPE}
    AND URGENCY_SCORE < 1.5
    AND INQUIRY_TYPE IN ('general', 'individual', 'unclear')
    AND TYPE_CONFIDENCE < 0.5
    AND ROUTE <> 'clarify'
ORDER BY
    TYPE_CONFIDENCE""", hier=False),
}


def scorecard(tile_id: str, title: str, field: str, desc: str) -> dict:
    return {"tile_id": tile_id, "type": "chart", "title": title, "description": desc,
            "datasources": ["ds-kpi"], "scope": "route_detail",
            "spec": {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "data": {"name": "values"},
                     "mark": "text", "encoding": {"text": {"field": field, "type": "quantitative"}},
                     "usermeta": {"snowflake": {"chartType": "scorecard"}}}}


def one_row() -> list[dict]:
    """重ねる線や帯を、データの行数に関係なく1回だけ描くための変換"""
    return [{"window": [{"op": "row_number", "as": "_rn"}]}, {"filter": "datum._rn == 1"}]


RULE_MAP = {
    "layer": [
        # 直ちに有人対応の帯（緊急度 1.5 以上）
        {"transform": one_row(), "mark": {"type": "rect", "color": "#D45B5B", "opacity": 0.10},
         "encoding": {"x": {"datum": 1.5}, "x2": {"datum": 2.0}, "y": {"datum": 0}, "y2": {"datum": 1}}},
        # 用件を確認の帯（答える確率 0.6 未満。手続き・他商品は先に窓口へ回る）
        {"transform": one_row(), "mark": {"type": "rect", "color": "#F2A93B", "opacity": 0.10},
         "encoding": {"x": {"datum": 0}, "x2": {"datum": 1.5}, "y": {"datum": 0}, "y2": {"datum": 0.6}}},
        {"transform": one_row(), "mark": {"type": "rule", "color": "#D45B5B", "strokeDash": [6, 4], "strokeWidth": 2},
         "encoding": {"x": {"datum": 1.5}}},
        {"transform": one_row(), "mark": {"type": "rule", "color": "#F2A93B", "strokeDash": [6, 4], "strokeWidth": 2},
         "encoding": {"y": {"datum": 0.6}}},
        {"transform": one_row(), "mark": {"type": "text", "align": "left", "dx": 4, "dy": -6, "color": "#B03A3A",
                                          "fontWeight": "bold"},
         "encoding": {"x": {"datum": 1.5}, "y": {"datum": 1}, "text": {"value": "直ちに有人対応（1.5 以上）"}}},
        {"transform": one_row(), "mark": {"type": "text", "align": "left", "dx": 4, "dy": 12, "color": "#A86B10",
                                          "fontWeight": "bold"},
         "encoding": {"x": {"datum": 0}, "y": {"datum": 0.6}, "text": {"value": "用件を確認（0.6 未満）"}}},
        # 照会1件 = 1点
        {"mark": {"type": "circle", "size": 260, "opacity": 0.9, "stroke": "white", "strokeWidth": 1.5},
         "encoding": {
             "x": {"field": "URGENCY_SCORE", "type": "quantitative", "title": "緊急度（0 後日でよい ・ 1 当日中 ・ 2 直ちに）",
                   "scale": {"domain": [0, 2]}},
             "y": {"field": "AGENT_PROBABILITY", "type": "quantitative", "title": "エージェントが答える区分の確率",
                   "scale": {"domain": [0, 1]}},
             "color": {"field": "ROUTE_LABEL", "type": "nominal", "title": "振り分け先", "scale": ROUTE_SCALE},
             "tooltip": [{"field": "ID_LABEL", "title": "照会"}, {"field": "ROUTE_LABEL", "title": "振り分け先"},
                         {"field": "INQUIRY_TYPE_LABEL", "title": "区分"},
                         {"field": "URGENCY_SCORE", "type": "quantitative", "title": "緊急度", "format": ".2f"},
                         {"field": "AGENT_PROBABILITY", "type": "quantitative", "title": "答える確率", "format": ".2f"},
                         {"field": "INQUIRY_TEXT_DISPLAY", "title": "照会"}]}},
        {"mark": {"type": "text", "dy": -14, "fontSize": 10, "color": "#4A5560"},
         "encoding": {"x": {"field": "URGENCY_SCORE", "type": "quantitative"},
                      "y": {"field": "AGENT_PROBABILITY", "type": "quantitative"},
                      "text": {"field": "ID_LABEL"}}},
    ]
}

TIMELINE = {
    "layer": [
        {"mark": {"type": "bar", "width": 14, "cornerRadiusTopLeft": 3, "cornerRadiusTopRight": 3},
         "encoding": {
             "x": {"field": "RECEIVED_AT", "type": "temporal", "title": "受付時刻（12月15日）",
                   "axis": {"format": "%H:%M", "labelAngle": 0}},
             "y": {"field": "URGENCY_SCORE", "type": "quantitative", "title": "緊急度", "scale": {"domain": [0, 2]}},
             "color": {"field": "ROUTE_LABEL", "type": "nominal", "title": "振り分け先", "scale": ROUTE_SCALE},
             "tooltip": [{"field": "ID_LABEL", "title": "照会"},
                         {"field": "RECEIVED_AT", "type": "temporal", "title": "受付", "format": "%H:%M"},
                         {"field": "URGENCY_SCORE", "type": "quantitative", "title": "緊急度", "format": ".2f"},
                         {"field": "ROUTE_LABEL", "title": "振り分け先"}, {"field": "INQUIRY_TYPE_LABEL", "title": "区分"}]}},
        {"mark": {"type": "text", "dy": -8, "fontSize": 10, "color": "#4A5560"},
         "encoding": {"x": {"field": "RECEIVED_AT", "type": "temporal"},
                      "y": {"field": "URGENCY_SCORE", "type": "quantitative"}, "text": {"field": "ID_LABEL"}}},
        {"transform": one_row(), "mark": {"type": "rule", "color": "#D45B5B", "strokeDash": [6, 4], "strokeWidth": 2},
         "encoding": {"y": {"datum": 1.5}}},
        {"transform": one_row(), "mark": {"type": "rule", "color": "#F2A93B", "strokeDash": [2, 3], "strokeWidth": 1.5},
         "encoding": {"y": {"datum": 1.0}}},
        {"transform": one_row(), "mark": {"type": "text", "align": "right", "dy": -6, "color": "#B03A3A", "fontWeight": "bold"},
         "encoding": {"x": {"value": "width"}, "y": {"datum": 1.5}, "text": {"value": "閾値 1.5：直ちに有人対応"}}},
        {"transform": one_row(), "mark": {"type": "text", "align": "right", "dy": -6, "color": "#A86B10"},
         "encoding": {"x": {"value": "width"}, "y": {"datum": 1.0}, "text": {"value": "1.0〜1.5：閾値の手前（人が見ておく）"}}},
    ]
}

SENSITIVITY = {
    "layer": [
        {"mark": {"type": "line", "point": {"size": 70}, "color": "#29B5E8", "strokeWidth": 3},
         "encoding": {
             "x": {"field": "THRESHOLD", "type": "quantitative", "title": "緊急度の閾値", "scale": {"domain": [0.8, 2.0]}},
             "y": {"field": "URGENT", "type": "quantitative", "title": "直ちに有人対応に回る件数",
                   "axis": {"tickMinStep": 1}},
             "tooltip": [{"field": "THRESHOLD", "type": "quantitative", "title": "閾値", "format": ".1f"},
                         {"field": "URGENT", "type": "quantitative", "title": "件数"}]}},
        {"transform": one_row(), "mark": {"type": "rule", "color": "#D45B5B", "strokeDash": [6, 4], "strokeWidth": 2},
         "encoding": {"x": {"datum": 1.5}}},
        {"transform": one_row(), "mark": {"type": "text", "align": "left", "dx": 4, "dy": 10, "color": "#B03A3A",
                                          "fontWeight": "bold"},
         "encoding": {"x": {"datum": 1.5}, "y": {"value": 0}, "text": {"value": "いまの閾値 1.5"}}},
    ]
}

RULE_COMPARE = {
    "mark": {"type": "bar", "cornerRadiusEnd": 3},
    "encoding": {
        "y": {"field": "RULE", "type": "nominal", "title": None, "axis": {"labelLimit": 260}},
        "x": {"field": "INQUIRIES", "type": "quantitative", "title": "件数", "stack": "zero"},
        "color": {"field": "ROUTE_LABEL", "type": "nominal", "title": "振り分け先", "scale": ROUTE_SCALE},
        "tooltip": [{"field": "RULE", "title": "ルール"}, {"field": "ROUTE_LABEL", "title": "振り分け先"},
                    {"field": "INQUIRIES", "type": "quantitative", "title": "件数"}]},
}

DRILL_INTERACTIONS = [
    {"trigger": "select", "fields": ["LEVEL_KEY"], "operator": "drill_down",
     "targets": [{"scope": "route_drill", "hierarchy": "route_h", "fields": ["LEVEL_KEY"]}]},
    {"trigger": "select_hierarchy_level", "operator": "drill_up",
     "targets": [{"scope": "route_drill", "hierarchy": "route_h"}]},
    {"trigger": "select_hierarchy_level", "operator": "set_hierarchy_level",
     "targets": [{"scope": "route_drill", "hierarchy": "route_h"}]},
]

TAB_TRIAGE = [
    {"tile_id": "note-triage", "type": "text", "text":
        "**12月15日 朝の照会トリアージ** ・ 代理店から届いた照会を、Part 1 の Snowflake Decision の判定（区分・緊急度・個人情報）と閾値で振り分けた結果です。"
        "左の棒を押すと、振り分け先 → 区分 → 照会 と掘り下げ、ほかのタイルもその範囲に絞られます。データはハンズオン用の架空のものです。"},
    scorecard("kpi-total", "今朝の照会", "TOTAL", "代理店向けチャットに届いた照会の件数"),
    scorecard("kpi-agent", "エージェントが回答（%）", "AGENT_PCT", "Part 5 のエージェントに回す照会の割合"),
    scorecard("kpi-urgent", "直ちに有人対応", "URGENT", "緊急度 1.5 以上。エージェントを通さず人が対応する"),
    scorecard("kpi-near", "閾値の手前（要注意）", "NEAR", "緊急度 1.0〜1.5。自動では回すが、人が見ておきたい照会"),
    {"tile_id": "route-drill", "type": "chart", "title": "振り分け先（押すと区分 → 照会へ）",
     "datasources": ["ds-route-drill"], "scope": "route_drill", "interactions": DRILL_INTERACTIONS,
     "spec": {"mark": {"type": "bar", "cornerRadiusEnd": 4, "color": "#29B5E8"},
              "usermeta": {"snowflake": {"chartConfig": {"dataLabels": {"enabled": True}}}},
              "encoding": {"y": {"field": "LEVEL_LABEL", "type": "nominal", "title": None, "sort": "-x"},
                           "x": {"field": "INQUIRIES", "type": "quantitative", "title": "件数", "axis": {"tickMinStep": 1}},
                           "tooltip": [{"field": "LEVEL_LABEL", "title": "項目"},
                                       {"field": "INQUIRIES", "type": "quantitative", "title": "件数"},
                                       {"field": "MAX_URGENCY", "type": "quantitative", "title": "最大の緊急度", "format": ".2f"}]}}},
    {"tile_id": "rule-map", "type": "chart", "title": "振り分けルールの地図（照会1件 = 1点）",
     "description": "横は緊急度、縦はエージェントが答える区分（一般照会・個別契約照会）の確率の合計。破線が Part 1-4 の閾値。",
     "datasources": ["ds-rule-map"], "scope": "route_detail", "spec": RULE_MAP},
    {"tile_id": "timeline", "type": "chart", "title": "受付時刻と緊急度",
     "description": "ID 7（強い苦情）と ID 8（至急の折り返し）は、閾値 1.5 の手前で自動の振り分けに回っている。",
     "datasources": ["ds-timeline"], "scope": "route_detail", "spec": TIMELINE},
    {"tile_id": "queue", "type": "table", "title": "要対応の一覧（緊急度の高い順）",
     "description": "個人情報を含む確率が 0.5 以上の照会は、原文を伏せて表示する（本番ではマスキングポリシーで制御する）。",
     "datasources": ["ds-queue"], "scope": "route_detail",
     "spec": {"columns": [{"field": "受付"}, {"field": "ID"}, {"field": "振り分け先"}, {"field": "区分"},
                          {"field": "緊急度", "format": {"number": {"precision": 2}}}, {"field": "閾値の手前"},
                          {"field": "答える確率", "format": {"number": {"precision": 2}}},
                          {"field": "個人情報の確率", "format": {"number": {"precision": 2}}}, {"field": "照会"}],
              "sort": [{"field": "緊急度", "direction": "desc"}]}},
]

TAB_RULES = [
    {"tile_id": "note-rules", "type": "text", "text":
        "**閾値は業務で決めるルール** ・ 左は、緊急度の閾値を動かしたときに「直ちに有人対応」へ回る件数。"
        "右は、Part 1-2 で見た「選んだ区分の confidence < 0.5 なら確認」というルールと、いまのルール（答える区分の確率の合計 < 0.6）の比較です。"},
    {"tile_id": "sensitivity", "type": "chart", "title": "緊急度の閾値と、有人対応に回る件数",
     "description": "閾値を下げるほど人の負担が増え、上げるほど人に回すべき照会が自動に流れる。",
     "datasources": ["ds-sensitivity"], "spec": SENSITIVITY},
    {"tile_id": "rule-compare", "type": "chart", "title": "confidence だけで止めると",
     "description": "一般照会と個別契約照会で迷っているだけの照会まで「用件を確認」に回る。",
     "datasources": ["ds-rule-compare"], "spec": RULE_COMPARE},
    {"tile_id": "rule-diff", "type": "table", "title": "confidence だけのルールでは止まってしまう照会",
     "datasources": ["ds-rule-diff"],
     "spec": {"columns": [{"field": "ID"}, {"field": "区分"}, {"field": "confidence", "format": {"number": {"precision": 2}}},
                          {"field": "答える確率", "format": {"number": {"precision": 2}}}, {"field": "いまのルール"},
                          {"field": "confidence だけのルール"}, {"field": "照会"}]}},
]

DASH = {
    "version": 2,
    "spec_version": 2,
    "title": "照会トリアージボード（12月15日の朝）",
    "filters": {
        "inquiry_type": {"label": "区分", "mode": "multi_select", "valueType": "STRING", "default_values": [],
                         "options": {"source": "query", "datasources": ["ds-type-options"]}},
    },
    "scopes": {"route_drill": {}, "route_detail": {"parent": "route_drill"}},
    "hierarchies": {
        "route_h": {
            "label": "振り分け先・区分・照会",
            "all_member": {"label": "すべての照会"},
            "levels": [
                {"id": "route", "label": "振り分け先", "key": {"expr": "ROUTE", "type": "STRING"},
                 "display": "ROUTE_LABEL", "group_by": ["ROUTE", "ROUTE_LABEL"]},
                {"id": "type", "label": "区分", "key": {"expr": "ROUTE_TYPE_KEY", "type": "STRING"},
                 "display": "INQUIRY_TYPE_LABEL", "group_by": ["ROUTE_TYPE_KEY", "INQUIRY_TYPE_LABEL"]},
                {"id": "inquiry", "label": "照会", "key": {"expr": "INQUIRY_KEY", "type": "STRING"},
                 "display": "INQUIRY_LABEL", "group_by": ["INQUIRY_KEY", "INQUIRY_LABEL"]},
            ],
            "default_values": [{"depth": 0, "path": []}],
        }
    },
    "datasources": DATASOURCES,
    "layout": {
        "tab-triage": {"meta": {"default": True}, "positions": {
            "note-triage": {"x": 0, "y": 0, "w": 12, "h": 1},
            "kpi-total": {"x": 0, "y": 1, "w": 3, "h": 2},
            "kpi-agent": {"x": 3, "y": 1, "w": 3, "h": 2},
            "kpi-urgent": {"x": 6, "y": 1, "w": 3, "h": 2},
            "kpi-near": {"x": 9, "y": 1, "w": 3, "h": 2},
            "route-drill": {"x": 0, "y": 3, "w": 4, "h": 6},
            "rule-map": {"x": 4, "y": 3, "w": 8, "h": 6},
            "timeline": {"x": 0, "y": 9, "w": 12, "h": 4},
            "queue": {"x": 0, "y": 13, "w": 12, "h": 6},
        }},
        "tab-rules": {"meta": {}, "positions": {
            "note-rules": {"x": 0, "y": 0, "w": 12, "h": 1},
            "sensitivity": {"x": 0, "y": 1, "w": 6, "h": 5},
            "rule-compare": {"x": 6, "y": 1, "w": 6, "h": 5},
            "rule-diff": {"x": 0, "y": 6, "w": 12, "h": 4},
        }},
    },
    "tabs": [
        {"tab_id": "tab-triage", "title": "今朝の照会", "tiles": TAB_TRIAGE},
        {"tab_id": "tab-rules", "title": "ルールの検証", "tiles": TAB_RULES},
    ],
}


def check_sql(sql: str) -> str:
    """フィルタと階層の置き換えを、選択なし・最上位（振り分け先）の状態として当てる"""
    s = sql.replace(F_TYPE, "TRUE").replace(H_ROWS, "TRUE")
    head, sep, tail = s.partition("GROUP BY")
    head = head.replace(H_KEY, "ROUTE AS LEVEL_KEY, ROUTE_LABEL AS LEVEL_LABEL")
    tail = tail.replace(H_KEY, "ROUTE, ROUTE_LABEL")
    s = head + sep + tail
    assert "{{" not in s, s
    return s


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(DASH, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"書き出し: {OUT.relative_to(ROOT)}")
    # タイルが参照するデータソースと配置の抜け漏れを確かめる
    for tab in DASH["tabs"]:
        pos = DASH["layout"][tab["tab_id"]]["positions"]
        for tile in tab["tiles"]:
            assert tile["tile_id"] in pos, f"配置がない: {tile['tile_id']}"
            for d in tile.get("datasources", []):
                assert d in DATASOURCES, f"データソースがない: {d}"
        assert set(pos) == {t["tile_id"] for t in tab["tiles"]}, f"配置だけあるタイル: {tab['tab_id']}"
    if len(sys.argv) >= 3 and sys.argv[1] == "--check":
        conn = sys.argv[2]
        for name, d in DATASOURCES.items():
            r = subprocess.run(["snow", "sql", "-c", conn, "--format", "json", "-q", check_sql(d["sql"])],
                               capture_output=True, text=True, timeout=180)
            if r.returncode != 0:
                print(f"NG {name}: {r.stdout[-800:]} {r.stderr[-800:]}")
                continue
            rows = json.loads(r.stdout)
            cols = [c["name"].upper() for c in d["columns"]]
            missing = [c for c in cols if rows and c not in {k.upper() for k in rows[0]}]
            print(f"OK {name}: {len(rows)} 行" + (f" 列が足りない {missing}" if missing else ""), rows[:3])


if __name__ == "__main__":
    main()
