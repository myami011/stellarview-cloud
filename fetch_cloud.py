#!/usr/bin/env python3
"""기상청 천리안위성 2A호 구름 탐지(CLD) 한반도 자료를 받아 작은 파일 하나로 만든다.

출력 (out 폴더):
  cld.bin.gz  : 헤더 32바이트 + 칸마다 1바이트(0 구름, 1 구름 가능성, 2 맑음, 255 자료 없음), gzip
  meta.json   : 관측 시각, 받은 시각, 값별 칸 수 (사람이 확인용)

헤더(32바이트, little-endian):
  0  4  매직 b"SVCL"
  4  1  판 번호 1
  5  12 관측 시각 KST 'YYYYMMDDHHMM' (ASCII)
  17 2  xdim (320)
  19 2  ydim (397)
  21 11 예비(0)
칸 순서: index = y*xdim + x, 첫 줄이 남쪽 끝 (기상청 자료 순서 그대로).

인증키는 환경변수 KMA_KEY 에서만 읽고, 주소나 키를 절대 출력하지 않는다.
시험용: --from-file 기상청응답.xml 로 주면 인터넷 없이 변환만 한다.
"""
import datetime as dt
import gzip
import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request

API = ("https://apihub.kma.go.kr/api/typ02/openApi/CloudSatlitInfoService/getGk2acldAll"
       "?pageNo=1&numOfRows=10&dataType=XML&dateTime={t}&resultType=cld&authKey={k}")
XDIM, YDIM = 320, 397
NCELL = XDIM * YDIM
KST = dt.timezone(dt.timedelta(hours=9))
LAG_MIN = 10      # 위성 자료가 만들어지는 데 걸리는 시간 여유
TRIES = 6         # 자료가 없으면 2분씩 앞으로 당겨 다시 시도
NODATA = 255


class Skip(Exception):
    """이 시각엔 자료가 없음 → 더 이른 시각으로 재시도."""


def parse(xml_text, want_time=None):
    code = re.search(r"<resultCode>\s*(\w+)\s*</resultCode>", xml_text)
    code = code.group(1) if code else "??"
    if code == "03":
        raise Skip("NODATA")
    if code != "00":
        msg = re.search(r"<resultMsg>\s*([^<]*)</resultMsg>", xml_text)
        raise RuntimeError(f"기상청 오류 {code} {msg.group(1) if msg else ''}".strip())
    m = re.search(r"<value>(.*?)</value>", xml_text, re.S)
    if not m:
        raise Skip("value 없음")
    t = re.search(r"<dateTime>\s*(\d{12})\s*</dateTime>", xml_text)
    obs = t.group(1) if t else want_time
    if not obs:
        raise RuntimeError("관측 시각을 알 수 없음")
    xd = int(float(re.search(r"<xdim>\s*([\d.]+)", xml_text).group(1)))
    yd = int(float(re.search(r"<ydim>\s*([\d.]+)", xml_text).group(1)))
    if (xd, yd) != (XDIM, YDIM):
        raise RuntimeError(f"격자 크기가 바뀜 {xd}x{yd}")
    raw = m.group(1).split(",")
    if len(raw) != NCELL:
        raise RuntimeError(f"칸 수가 다름 {len(raw)}")
    out = bytearray(NCELL)
    good = 0
    for i, s in enumerate(raw):
        v = int(float(s))
        if v in (0, 1, 2):
            out[i] = v
            good += 1
        else:
            out[i] = NODATA
    if good == 0:
        raise Skip("전부 -9999")
    return obs, bytes(out)


def fetch(t, key):
    req = urllib.request.Request(API.format(t=t, k=key), headers={"User-Agent": "stellarview-cloud"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:      # 주소(키 포함)는 출력하지 않는다
        raise RuntimeError(f"HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"연결 실패 {e.reason}") from None


def candidates(now_kst):
    t = now_kst - dt.timedelta(minutes=LAG_MIN)
    t = t.replace(second=0, microsecond=0, minute=t.minute - t.minute % 2)
    for i in range(TRIES):
        yield (t - dt.timedelta(minutes=2 * i)).strftime("%Y%m%d%H%M")


def write(outdir, obs, cells):
    os.makedirs(outdir, exist_ok=True)
    head = b"SVCL" + bytes([1]) + obs.encode("ascii") + struct.pack("<HH", XDIM, YDIM)
    head += bytes(32 - len(head))
    with open(os.path.join(outdir, "cld.bin.gz"), "wb") as f:
        # mtime=0 → 같은 자료면 같은 파일
        f.write(gzip.compress(head + cells, compresslevel=9, mtime=0))
    counts = {k: cells.count(v) for k, v in (("cloud", 0), ("maybe", 1), ("clear", 2), ("nodata", NODATA))}
    meta = {
        "obs_kst": obs,
        "made_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "counts": counts,
        "source": "기상청 천리안위성 2A호 구름 탐지(CLD)",
    }
    with open(os.path.join(outdir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return meta


def main():
    args = sys.argv[1:]
    outdir = "out"
    if "--from-file" in args:
        i = args.index("--from-file")
        src = args[i + 1]
        del args[i:i + 2]
        if args:
            outdir = args[0]
        obs, cells = parse(open(src, encoding="utf-8").read())
        print(json.dumps(write(outdir, obs, cells), ensure_ascii=False))
        return 0
    if args:
        outdir = args[0]
    key = os.environ.get("KMA_KEY", "").strip()
    if not key:
        print("KMA_KEY 비밀값이 없음", file=sys.stderr)
        return 2
    last = None
    for t in candidates(dt.datetime.now(KST)):
        try:
            obs, cells = parse(fetch(t, key), want_time=t)
            meta = write(outdir, obs, cells)
            print(json.dumps(meta, ensure_ascii=False))
            return 0
        except Skip as e:
            print(f"{t}: {e} → 2분 앞 시도")
            last = e
        except RuntimeError as e:
            print(f"{t}: {e}", file=sys.stderr)
            last = e
            time.sleep(3)
    print(f"실패: {last}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
