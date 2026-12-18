#!/usr/bin/env python3
"""기상청 ASOS 일자료(공공데이터포털 15059093)에서 지점별 일강수량(sumRn)을 모아
site/data/ 에 정적 JSON으로 저장한다. 이미 받은 날짜 다음부터만 받는다(증분 갱신).

인증키는 코드·저장소에 넣지 않는다. 환경변수 ASOS_SERVICE_KEY 로만 읽는다.
공공데이터포털이 보여 주는 키가 인코딩형(%2B, %3D 포함)이든 디코딩형(+, /, = 포함)이든
그대로 넣으면 된다. 인코딩형이면 한 번 디코딩한 뒤 요청할 때 다시 인코딩한다.

사용 예:
  ASOS_SERVICE_KEY=... python3 scripts/fetch_asos.py                 # 전 지점
  ASOS_SERVICE_KEY=... python3 scripts/fetch_asos.py --stations 108  # 서울만
  ASOS_SERVICE_KEY=... python3 scripts/fetch_asos.py --check         # 키 확인용 1건 호출
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import http.client
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ENDPOINT = "https://apis.data.go.kr/1360000/AsosDalyInfoService/getWthrDataList"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / ("data-sample" if os.environ.get("ASOS_MOCK") == "1" else "data")
STATIONS_GUIDE = Path(__file__).resolve().parent / "stations_guide.json"
DEFAULT_START = dt.date(1960, 1, 1)   # 최근 50년 + 여유. 더 길게 받으려면 --start
DEADLINE = [float("inf")]             # --max-minutes로 정함
CHUNK_DAYS = 730                       # 호출 1회당 약 2년 (numOfRows 한도 안)
KST = dt.timezone(dt.timedelta(hours=9))

ERROR_HINT = {
    "03": "해당 기간 자료 없음",
    "10": "요청 파라미터 오류 (날짜·지점 번호 확인)",
    "11": "필수 파라미터 누락",
    "20": "서비스 접근 거부 (활용신청 승인 확인)",
    "22": "일일 호출 한도 초과 (개발계정 10,000회)",
    "30": "등록되지 않은 서비스키 (키 오타, 또는 발급 직후 동기화 대기 1~2시간)",
    "31": "기한 만료된 서비스키",
    "32": "등록되지 않은 IP",
}


class ApiError(Exception):
    pass


MOCK = os.environ.get("ASOS_MOCK") == "1"


def load_key() -> str:
    if MOCK:
        return "MOCK"
    key = os.environ.get("ASOS_SERVICE_KEY", "").strip()
    if not key:
        sys.exit("ASOS_SERVICE_KEY 환경변수가 비어 있습니다. README의 '인증키 넣기'를 보세요.")
    if "%" in key:  # 인코딩형 키 → 원래 문자열로
        key = urllib.parse.unquote(key)
    return key


def call(key: str, stn: int, start: dt.date, end: dt.date, rows: int) -> list:
    params = {
        "serviceKey": key, "numOfRows": str(rows), "pageNo": "1", "dataType": "JSON",
        "dataCd": "ASOS", "dateCd": "DAY",
        "startDt": start.strftime("%Y%m%d"), "endDt": end.strftime("%Y%m%d"),
        "stnIds": str(stn),
    }
    url = ENDPOINT + "?" + urllib.parse.urlencode(params)
    last = None
    for attempt in range(0 if MOCK else 4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                text = r.read().decode("utf-8", "replace")
            break
        except (OSError, http.client.HTTPException) as e:  # URLError·TimeoutError·연결 끊김(RemoteDisconnected) 모두 재시도
            last = e
            time.sleep(2 ** attempt)
    else:
        if not MOCK:
            raise ApiError(f"네트워크 오류: {type(last).__name__}")
        import mock_api
        text = mock_api.response(stn, start, end, rows)

    if text.lstrip().startswith("<"):  # 게이트웨이 오류는 JSON 요청에도 XML로 온다
        root = ET.fromstring(text)
        code = (root.findtext(".//returnReasonCode") or root.findtext(".//resultCode") or "99").strip()
        msg = (root.findtext(".//returnAuthMsg") or root.findtext(".//resultMsg") or "").strip()
        raise ApiError(f"{code} {msg} – {ERROR_HINT.get(code, '')}")
    body = json.loads(text)["response"]
    code = body["header"]["resultCode"]
    if code == "03":
        return []
    if code != "00":
        raise ApiError(f"{code} {body['header'].get('resultMsg','')} – {ERROR_HINT.get(code, '')}")
    items = body["body"]["items"]["item"]
    return items if isinstance(items, list) else [items]


def to_mm(v):
    # 일강수량이 빈 값이면 강수 없음으로 본다. (결측과 구분되지 않음 → README 한계 참조)
    if v is None or str(v).strip() == "":
        return 0.0
    return round(float(v), 1)


def update_station(key: str, st: dict, start_default: dt.date, end: dt.date, budget: list) -> dict:
    path = OUT / "stn" / f"{st['id']}.json"
    if path.exists():
        rec = json.loads(path.read_text(encoding="utf-8"))
    else:
        rec = {"id": st["id"], "name": st["name"], "first": None, "last": None, "rn": []}

    cur = (dt.date.fromisoformat(rec["last"]) + dt.timedelta(days=1)) if rec["last"] else start_default
    got = {}
    while cur <= end:
        if budget[0] <= 0 or time.monotonic() > DEADLINE[0]:
            print("  호출·시간 한도에 닿아 중단 (다음 실행에서 이어 받음)", flush=True)
            break
        stop = min(cur + dt.timedelta(days=CHUNK_DAYS - 1), end)
        items = call(key, st["id"], cur, stop, CHUNK_DAYS + 5)
        budget[0] -= 1
        for it in items:
            got[it["tm"]] = to_mm(it.get("sumRn"))
        cur = stop + dt.timedelta(days=1)
        time.sleep(0.15)

    if not got and not rec["rn"]:
        return rec
    if got:
        if rec["first"] is None:
            rec["first"] = min(got)
            rec["rn"] = []
            day = dt.date.fromisoformat(rec["first"])
        else:
            day = dt.date.fromisoformat(rec["last"]) + dt.timedelta(days=1)
        last_got = dt.date.fromisoformat(max(got))
        while day <= last_got:
            rec["rn"].append(got.get(day.isoformat()))  # 응답에 없는 날 = null(결측)
            day += dt.timedelta(days=1)
        rec["last"] = last_got.isoformat()
    path.write_text(json.dumps(rec, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stations", help="쉼표로 구분한 지점 번호 (기본: 전 지점)")
    ap.add_argument("--start", default=DEFAULT_START.isoformat())
    ap.add_argument("--max-calls", type=int, default=8000, help="이번 실행의 호출 상한")
    ap.add_argument("--max-minutes", type=float, default=0, help="이번 실행의 시간 상한(분). 0이면 제한 없음")
    ap.add_argument("--check", action="store_true", help="서울(108) 하루치만 호출해 키를 확인")
    a = ap.parse_args()

    key = load_key()
    # 전일 자료는 오전 11시(KST) 이후 조회 가능
    now = dt.datetime.now(KST)
    end = now.date() - dt.timedelta(days=1 if now.hour >= 11 else 2)

    if a.check:
        items = call(key, 901 if MOCK else 108, end, end, 1)
        print("키 정상. 서울", items[0]["tm"] if items else end, "일강수량:", items[0].get("sumRn") if items else "자료 없음")
        return

    if MOCK:
        import mock_api
        guide = [{k: s[k] for k in ("id", "name", "office")} for s in mock_api.MOCK_STATIONS]
    else:
        guide = json.loads(STATIONS_GUIDE.read_text(encoding="utf-8"))
    want = {int(s) for s in a.stations.split(",")} if a.stations else None
    (OUT / "stn").mkdir(parents=True, exist_ok=True)
    budget = [a.max_calls]
    if a.max_minutes > 0:
        DEADLINE[0] = time.monotonic() + a.max_minutes * 60
    summary = []
    for st in guide:
        if want and st["id"] not in want:
            continue
        try:
            rec = update_station(key, st, dt.date.fromisoformat(a.start), end, budget)
            print(f"{st['id']:>3} {st['name']}: {rec['first']} ~ {rec['last']}", flush=True)
        except ApiError as e:
            print(f"{st['id']:>3} {st['name']}: 실패 – {e}")
            if str(e).startswith(("22", "30", "31", "20")):
                break  # 키·한도 문제는 다른 지점도 같으므로 중단
            rec = None
        summary.append({**st, "first": rec and rec["first"], "last": rec and rec["last"]})
        if budget[0] <= 0 or time.monotonic() > DEADLINE[0]:
            break

    # 지점 목록: 이번에 못 받은 지점은 기존 파일 정보로 채운다
    stations = []
    for st in guide:
        p = OUT / "stn" / f"{st['id']}.json"
        if p.exists():
            r = json.loads(p.read_text(encoding="utf-8"))
            stations.append({**st, "first": r["first"], "last": r["last"],
                             "days": sum(v is not None for v in r["rn"])})  # 실제 자료가 있는 날 수
    (OUT / "stations.json").write_text(
        json.dumps({"updated": now.isoformat(timespec="minutes"), "synthetic": MOCK, "stations": stations},
                   ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"완료. 지점 {len(stations)}곳, 남은 호출 {budget[0]}")


if __name__ == "__main__":
    main()
