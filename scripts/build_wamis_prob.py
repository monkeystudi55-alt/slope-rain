#!/usr/bin/env python3
"""WAMIS '전국 하천유역 홍수량 및 확률강우량 정보'(map.wamis.go.kr > 강우분석)에서 받은
확률강우량(지역빈도해석) 엑셀과 강우관측소 shp의 dbf를 앱용 JSON으로 바꾼다.

결과는 site/data-ref/wamis_prob.json. 이용조건: 공공데이터법 제3조에 따라 영리 포함 누구나 자유 이용 가능
(국민신문고 민원 답변, 2026-12-16 기후에너지환경부 물관리총괄과). 조건은 출처
"기후에너지환경부, 국가수자원관리종합정보시스템(WAMIS)"와 기준년도(2017년) 명시.

사용: python3 scripts/build_wamis_prob.py 확률강우량지역빈도해석.xlsx '강우관측소(지역빈도_북한).dbf'
"""
import json
import struct
import sys
from pathlib import Path

import openpyxl

DURS = [24, 48, 72]  # 시간
OUT = Path(__file__).resolve().parent.parent / "site" / "data-ref" / "wamis_prob.json"


def dms(s):
    try:
        d, m, sec = [float(x) for x in str(s).strip().split("-")]
        return round(d + m / 60 + sec / 3600, 5)
    except Exception:
        return None


def read_dbf(path, enc="cp949"):
    b = Path(path).read_bytes()
    n = struct.unpack("<I", b[4:8])[0]
    hl = struct.unpack("<H", b[8:10])[0]
    rl = struct.unpack("<H", b[10:12])[0]
    fields, o = [], 32
    while b[o] != 0x0D:
        fields.append((b[o:o + 11].split(b"\0")[0].decode(enc), b[o + 16]))
        o += 32
    out = []
    for i in range(n):
        s = hl + i * rl + 1
        rec = {}
        for name, ln in fields:
            rec[name] = b[s:s + ln].decode(enc, "replace").strip()
            s += ln
        out.append(rec)
    return out


def main(xlsx, dbf):
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    idx = list(wb.worksheets[0].iter_rows(values_only=True))[3:]
    years = {int(r[0]): r[10] for r in idx if isinstance(r[0], (int, float))}
    names = {int(r[0]): (r[3] or r[2], r[4]) for r in idx if isinstance(r[0], (int, float))}

    coords = {}
    for r in read_dbf(dbf):
        try:
            code = int(float(r["지점코드"]))
        except ValueError:
            continue
        coords[code] = (dms(r["위도"]), dms(r["경도"]))

    rows = list(wb.worksheets[1].iter_rows(values_only=True))
    head = rows[3]
    col = {h: i for i, h in enumerate(head) if isinstance(h, int)}
    prob, Ts = {}, []
    for r in rows[4:]:
        if not isinstance(r[0], (int, float)):
            continue
        code, T = int(r[0]), int(r[1])
        if T not in Ts:
            Ts.append(T)
        prob.setdefault(code, {})[T] = [round(float(r[col[d]]), 1) for d in DURS]

    stations = []
    for code in sorted(prob):
        name, agency = names.get(code, ("?", "?"))
        lat, lon = coords.get(code, (None, None))
        st = {"code": code, "name": name, "agency": agency, "lat": lat, "lon": lon, "years": years.get(code)}
        if agency == "기상청":
            st["asos"] = code % 1000  # 기상청 지점은 코드 끝 3자리가 ASOS 지점번호
        stations.append(st)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        # 출처 표기: 국민신문고 민원 답변(2026-12-16, 기후에너지환경부 물관리총괄과)이 정한 문구 + 기준년도
        "source": "기후에너지환경부, 국가수자원관리종합정보시스템(WAMIS), 「전국 하천유역 홍수량 및 확률강우량 정보」 "
                  "확률강우량(지역빈도해석), 기준년도 2017년. 「홍수량 산정 표준지침」(2019.7) 지역빈도해석, 임의시간 환산계수 적용값.",
        "terms_confirmed": True,
        "durations_hr": DURS, "return_periods": Ts,
        "stations": stations, "prob": {str(k): {str(t): v for t, v in d.items()} for k, d in prob.items()},
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"지점 {len(stations)}곳 (기상청 {sum('asos' in s for s in stations)}곳), 재현기간 {Ts} → {OUT}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
