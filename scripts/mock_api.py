"""가상 ASOS 응답 생성기 (키 없이 시험하기 위한 것).

활용가이드 '응답 메시지 명세'와 같은 JSON 구조를 만든다. 값은 전부 난수로 만든 가상 자료이며
실제 관측값이 아니다. 지점도 실제 지점이 아닌 9xx 번호의 가상 지점만 쓴다.
"""
import datetime as dt
import json
import math
import random

MOCK_STATIONS = [
    {"id": 901, "name": "가상A", "office": "가상 자료 (내륙형)", "since": dt.date(1960, 1, 1), "wet": 1.0},
    {"id": 902, "name": "가상B", "office": "가상 자료 (해안·남부형)", "since": dt.date(1960, 1, 1), "wet": 1.35},
    {"id": 903, "name": "가상C", "office": "가상 자료 (관측 35년, 50년 미만 경고 시험)", "since": dt.date(1991, 1, 1), "wet": 0.9},
]


def _rain(stn: dict, day: dt.date) -> float:
    rnd = random.Random(stn["id"] * 1_000_003 + day.toordinal())
    doy = day.timetuple().tm_yday
    season = 0.5 + 0.5 * math.exp(-((doy - 200) / 35.0) ** 2)  # 7월 중순 장마 정점
    p_wet = 0.18 + 0.35 * season
    if rnd.random() > p_wet:
        return 0.0
    mean = (4 + 26 * season) * stn["wet"]
    v = rnd.gammavariate(0.75, mean / 0.75)
    if rnd.random() < 0.0015 * season:  # 드문 집중호우·태풍
        v += rnd.uniform(90, 230) * stn["wet"]
    return round(v, 1)


def response(stn_id: int, start: dt.date, end: dt.date, rows: int) -> str:
    stn = next((s for s in MOCK_STATIONS if s["id"] == stn_id), None)
    items = []
    if stn:
        d = max(start, stn["since"])
        while d <= end and len(items) < rows:
            v = _rain(stn, d)
            items.append({
                "stnId": str(stn["id"]), "stnNm": stn["name"], "tm": d.isoformat(),
                "sumRn": "" if v == 0 else f"{v}",  # 강수 없는 날은 빈 값으로 온다고 가정
                "hr1MaxRn": "" if v == 0 else f"{round(v * 0.3, 1)}",
            })
            d += dt.timedelta(days=1)
    if not items:
        return json.dumps({"response": {"header": {"resultCode": "03", "resultMsg": "NO_DATA"}}})
    return json.dumps({"response": {
        "header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
        "body": {"dataType": "JSON", "items": {"item": items},
                 "pageNo": 1, "numOfRows": rows, "totalCount": len(items)}}}, ensure_ascii=False)
