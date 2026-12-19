#!/usr/bin/env python3
"""기상청 AWS 운고 · 운량(1분)과 AWS 지점정보를 받아 작은 JSON 하나로 만든다 (12-19 더함 — 앱 판 v168 묶음, 설계서 2절 203).

구름 탐지(fetch_cloud.py)와 같은 예약 실행에서 그 다음에 돈다. 이것이 실패해도 구름 탐지는 그대로 올라간다(작업에서 continue-on-error).

출력 (out 폴더):
  aws_cloud.json : 받은 시간 구간 · 칸 이름 · 관측소마다 가장 최근 한 줄
                   {stn, lat, lon, tm, ch_low(m), ca_tot(8분위), v{칸 이름: 값}} — 값이 없으면(−9 · −99 · −999 · 음수) null
  aws_sample.txt : 두 응답의 앞부분(칸 이름 줄 + 몇 줄) — 칸 뜻을 확인하려고. 응답에는 인증키가 없지만, 혹시 섞이면 *** 로 지운다

API (기상청 API허브, 12-19 사용자 화면 확인):
  운고 운량 : typ01/cgi-bin/url/nph-aws2_min_cloud  tm1 · tm2(KST 년월일시분) · stn(0 = 전체) · disp(0 CSV) · help(1 = 칸 설명)
              전체 지점이면 기간 10분까지. 표출 요소 CH_LOW 하층 운고(m) · CA_TOT 전운량(okta)
  지점정보  : typ01/url/stn_inf.php  inf=AWS · tm · help=1 · disp(0 등간격). 출력 STN_ID · …(경도 · 위도 칸 이름은 응답에서 찾음)
응답 모양(칸 차례 · 나누는 글자)은 아직 실제로 보지 못해 칸 이름 줄을 찾아 맞춘다. 처음 몇 번 돌린 뒤 aws_sample.txt로 확인할 것.

인증키는 환경변수 KMA_KEY 에서만 읽고, 주소나 키를 절대 출력하지 않는다.
시험용: --from-file 운고응답.txt 지점응답.txt [출력폴더] (인터넷 없이 변환만)
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request

BASE = "https://apihub.kma.go.kr/api/"
CLOUD_API = BASE + "typ01/cgi-bin/url/nph-aws2_min_cloud?tm1={t1}&tm2={t2}&stn=0&disp=0&help=1&authKey={k}"
STN_API = BASE + "typ01/url/stn_inf.php?inf=AWS&stn=&tm={t}&help=1&authKey={k}"
KST = dt.timezone(dt.timedelta(hours=9))
LAG_MIN = 2         # 1분 자료가 들어오는 여유
SPAN_MIN = 9        # tm1 = tm2 − 9분 → 10분 구간(전체 지점 한도)
SAMPLE_LINES = 40
FORMAT = 1
KEEP_TEXT = {"TM", "YYMMDDHHMI", "TIME", "STN", "STN_ID"}   # 글 그대로 둘 칸 (시각 · 지점)


def fetch(url, key):
    req = urllib.request.Request(url.replace("{k}", key) if "{k}" in url else url,
                                 headers={"User-Agent": "stellarview-cloud"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:      # 주소(키 포함)는 출력하지 않는다
        raise RuntimeError(f"HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"연결 실패 {e.reason}") from None
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def tokens(line):
    """한 줄을 칸으로 — 쉼표가 있으면 쉼표, 없으면 빈칸. 끝의 = 와 빈 칸은 버림"""
    s = line.strip().lstrip("#").strip().rstrip("=").strip()
    parts = s.split(",") if "," in s else s.split()
    return [p.strip() for p in parts if p.strip() != ""]


def find_header(lines, must):
    """# 로 시작하는 줄 중 must(대문자 이름들) 중 하나를 칸으로 가진 마지막 줄"""
    best = None
    for ln in lines:
        if not ln.lstrip().startswith("#"):
            continue
        t = [x.upper() for x in tokens(ln)]
        if any(m in t for m in must):
            best = t
    return best


def data_rows(lines):
    return [tokens(ln) for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def num(s):
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return v


def good(v):
    """결측(−9 · −99 · −999 등 음수)이면 None"""
    return None if v is None or v < 0 else v


def pick(head, names):
    for n in names:
        if n in head:
            return head.index(n)
    return None


def parse_stations(text):
    """지점정보 → {지점번호: (위도, 경도)}"""
    lines = text.splitlines()
    head = find_header(lines, ["STN_ID", "STN"])
    if not head:
        raise RuntimeError("지점정보 칸 이름 줄 없음")
    i_stn = pick(head, ["STN_ID", "STN"])
    i_lat = pick(head, ["LAT", "LAT_DEG"])
    i_lon = pick(head, ["LON", "LON_DEG"])
    if None in (i_stn, i_lat, i_lon):
        raise RuntimeError(f"지점정보 칸 이름 다름 {head[:12]}")
    out = {}
    for r in data_rows(lines):
        if len(r) <= max(i_stn, i_lat, i_lon):
            continue
        lat, lon = num(r[i_lat]), num(r[i_lon])
        if lat is None or lon is None or not (30 < lat < 45 and 120 < lon < 135):
            continue
        out[r[i_stn]] = (lat, lon)
    if not out:
        raise RuntimeError("지점정보 줄 없음")
    return out


def parse_cloud(text, stations):
    """운고 운량 → (칸 이름, 관측소마다 가장 최근 한 줄)"""
    lines = text.splitlines()
    head = find_header(lines, ["CH_LOW", "CA_TOT", "STN"])
    if not head:
        raise RuntimeError("운고 운량 칸 이름 줄 없음")
    i_stn = pick(head, ["STN", "STN_ID"])
    i_tm = pick(head, ["TM", "YYMMDDHHMI", "TIME"])
    i_ch = pick(head, ["CH_LOW", "CH_MIN", "CH1"])
    i_ca = pick(head, ["CA_TOT", "CA"])
    if i_stn is None:
        raise RuntimeError(f"운고 운량 지점 칸 없음 {head[:12]}")
    latest = {}
    for r in data_rows(lines):
        if len(r) != len(head):
            continue
        stn = r[i_stn]
        tm = r[i_tm] if i_tm is not None else ""
        if stn in latest and latest[stn][0] >= tm:
            continue
        latest[stn] = (tm, r)
    out = []
    for stn, (tm, r) in sorted(latest.items(), key=lambda kv: kv[0]):
        ch = good(num(r[i_ch])) if i_ch is not None else None
        ca = good(num(r[i_ca])) if i_ca is not None else None
        if (i_ch is not None or i_ca is not None) and ch is None and ca is None:
            continue   # 운고 장비가 없거나 결측인 곳은 뺀다
        ll = stations.get(stn)
        out.append({
            "stn": stn, "lat": ll[0] if ll else None, "lon": ll[1] if ll else None, "tm": tm,
            "ch_low": ch, "ca_tot": ca,
            "v": {h: (x if h in KEEP_TEXT or num(x) is None else num(x)) for h, x in zip(head, r)},
        })
    return head, out


def scrub(text, key):
    return text.replace(key, "***") if key else text


def sample(name, text, key):
    lines = text.splitlines()
    body = "\n".join(lines[:SAMPLE_LINES])
    return f"==== {name} (모두 {len(lines)}줄, 앞 {min(len(lines), SAMPLE_LINES)}줄) ====\n{scrub(body, key)}\n"


def window(now_kst):
    t2 = (now_kst - dt.timedelta(minutes=LAG_MIN)).replace(second=0, microsecond=0)
    t1 = t2 - dt.timedelta(minutes=SPAN_MIN)
    return t1.strftime("%Y%m%d%H%M"), t2.strftime("%Y%m%d%H%M")


def build(cloud_text, stn_text, t1, t2, key=""):
    result = {"format": FORMAT, "source": "기상청 AWS 운고 운량(1분) · AWS 지점정보",
              "made_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
              "tm1": t1, "tm2": t2, "status": "ok", "errors": [], "columns": [], "stations": []}
    stations = {}
    if stn_text is not None:
        try:
            stations = parse_stations(stn_text)
            result["stationCount"] = len(stations)
        except RuntimeError as e:
            result["errors"].append(f"지점정보: {e}")
    if cloud_text is not None:
        try:
            head, rows = parse_cloud(cloud_text, stations)
            result["columns"] = head
            result["stations"] = rows
        except RuntimeError as e:
            result["errors"].append(f"운고 운량: {e}")
    if result["errors"]:
        result["status"] = "partial" if result["stations"] else "failed"
    result["errors"] = [scrub(e, key) for e in result["errors"]]
    return result


def write(outdir, result, samples):
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "aws_cloud.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(outdir, "aws_sample.txt"), "w", encoding="utf-8") as f:
        f.write("".join(samples))


def main():
    args = sys.argv[1:]
    outdir = "out"
    if "--from-file" in args:
        i = args.index("--from-file")
        cpath, spath = args[i + 1], args[i + 2]
        del args[i:i + 3]
        if args:
            outdir = args[0]
        ct = open(cpath, encoding="utf-8").read()
        st = open(spath, encoding="utf-8").read()
        res = build(ct, st, "", "")
        write(outdir, res, [sample("운고 운량", ct, ""), sample("지점정보", st, "")])
        print(json.dumps({k: res[k] for k in ("status", "errors", "columns")}, ensure_ascii=False), len(res["stations"]), "지점")
        return 0 if res["status"] != "failed" else 1
    if args:
        outdir = args[0]
    key = os.environ.get("KMA_KEY", "").strip()
    if not key:
        print("KMA_KEY 비밀값이 없음", file=sys.stderr)
        return 2
    now = dt.datetime.now(KST)
    t1, t2 = window(now)
    samples, ct, st = [], None, None
    try:
        st = fetch(STN_API.format(t=t2, k="{k}"), key)
        samples.append(sample("지점정보", st, key))
    except RuntimeError as e:
        samples.append(f"==== 지점정보 받기 실패: {e} ====\n")
    try:
        ct = fetch(CLOUD_API.format(t1=t1, t2=t2, k="{k}"), key)
        samples.append(sample("운고 운량", ct, key))
    except RuntimeError as e:
        samples.append(f"==== 운고 운량 받기 실패: {e} ====\n")
    res = build(ct, st, t1, t2, key)
    if ct is None:
        res["errors"].append("운고 운량: 받기 실패")
        res["status"] = "failed"
    write(outdir, res, samples)
    print(json.dumps({k: res[k] for k in ("tm1", "tm2", "status", "errors", "columns")}, ensure_ascii=False),
          len(res["stations"]), "지점")
    return 0 if res["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
