"""행정동 경계(geojson) → 주소 찾기용 읍면동·시군구 대표점 색인(JSON).

원자료: vuski/admdongkor ver*/HangJeongDong_ver*.geojson (WGS84)
  출처: 통계청 SGIS 행정동 경계(공공누리 제1유형) 가공, vuski/admdongkor, CC BY 4.0
대표점: 다각형 안쪽에 반드시 놓이는 점(shapely representative_point). 무게중심은 굽은 읍면에서 밖으로 나갈 수 있어 쓰지 않는다.
사용: python scripts/build_addr_index.py HangJeongDong_ver20261001.geojson site/data-ref/addr_emd.json
"""
import json, re, sys
from shapely.geometry import shape
from shapely.ops import unary_union

src, out = sys.argv[1], sys.argv[2]
ver = re.search(r'ver(\d{8})', src).group(1)
feats = json.load(open(src, encoding='utf-8'))['features']
sido, sgg, emd = [], [], []
sido_i, sgg_i, sgg_geom = {}, {}, {}
r4 = lambda v: round(v, 4)
for f in sorted(feats, key=lambda f: f['properties']['adm_cd2']):
    p = f['properties']
    sd = p['sidonm']
    if sd not in sido_i:
        sido_i[sd] = len(sido); sido.append(sd)
    # '수원시권선구' → '수원시 권선구' (일반구가 있는 시)
    sg = re.sub(r'^(.+?시)(.+[구])$', r'\1 \2', p['sggnm'])
    key = (sd, sg)
    if key not in sgg_i:
        sgg_i[key] = len(sgg); sgg.append([sido_i[sd], sg, 0, 0]); sgg_geom[key] = []
    g = shape(f['geometry'])
    sgg_geom[key].append(g)
    pt = g.representative_point()
    name = p['adm_nm'].split(' ')[-1]
    emd.append([sgg_i[key], name, r4(pt.y), r4(pt.x)])
for key, gs in sgg_geom.items():
    pt = unary_union([g.buffer(0) for g in gs]).representative_point()
    sgg[sgg_i[key]][2:] = [r4(pt.y), r4(pt.x)]
json.dump({
    'ver': ver,
    'src': '행정동 대표점: 통계청 SGIS 행정동 경계(공공누리 제1유형)를 가공한 vuski/admdongkor(CC BY 4.0) ver' + ver + ' 자료로 계산',
    'sido': sido, 'sgg': sgg, 'emd': emd,
}, open(out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print(len(sido), len(sgg), len(emd))
