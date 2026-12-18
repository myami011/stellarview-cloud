# stellarview-cloud

별바라기(StellarView)용 구름 자료. 30분마다 기상청 천리안위성 2A호 **구름 탐지(CLD)** 한반도 자료를 받아
`data` 줄기에 작은 파일로 덮어쓴다.

출처: 기상청 천리안위성 2A호 (기상청 API허브)

## 받는 주소 (앱용)

- 자료: `https://raw.githubusercontent.com/myami011/stellarview-cloud/data/cld.bin.gz`
- 확인용: `https://raw.githubusercontent.com/myami011/stellarview-cloud/data/meta.json`

## 파일 모양 (cld.bin.gz, gzip 풀면 127,072바이트)

| 위치 | 크기 | 내용 |
|---|---|---|
| 0 | 4 | `SVCL` |
| 4 | 1 | 판 번호 1 |
| 5 | 12 | 관측 시각 KST `YYYYMMDDHHMM` |
| 17 | 2+2 | 가로 320, 세로 397 (little-endian) |
| 21 | 11 | 예비 |
| 32 | 127,040 | 칸마다 1바이트 |

칸 값: 0 구름 · 1 구름 가능성 · 2 맑음 · 255 자료 없음
칸 번호 = y×320 + x, 첫 줄이 남쪽 끝. 위경도 → x, y 는 기상청 LCC 변환(2km, 기준점 63, 333).

## 처음 설정

1. 이 저장소를 **Public** 으로 만든다.
2. Settings → Secrets and variables → Actions → New repository secret
   이름 `KMA_KEY`, 값에 기상청 인증키.
3. Actions 탭 → kma-cloud → Run workflow 로 한 번 돌린다.
4. 위 `meta.json` 주소가 열리면 끝.

## 멈췄을 때

- 앱에 "자료 오래됨"이 뜨면 Actions 탭에서 작업이 꺼졌는지 확인하고 다시 켠다.
- 공개 저장소는 60일간 활동이 없으면 예약 작업이 꺼질 수 있다.
