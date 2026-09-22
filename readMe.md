# WAS Monitor

WAS(WebLogic) · Oracle DB · OOM 통합 운영 모니터링 대시보드

React + Vite 프론트엔드 / Flask 백엔드 구성이며, **로컬 PC에서 직접 실행**합니다.
(Docker 실행은 비활성화되어 있습니다 — 아래 [로컬 PC 실행](#-로컬-pc-실행-docker-미사용) 참고)

---

## 🖥️ 로컬 PC 실행 (Docker 미사용)

> 이 프로젝트는 더 이상 Docker 로 구동하지 않습니다. 백엔드는 Python, 프론트엔드는 Node.js 로
> 각각 로컬 PC에서 직접 실행합니다.

### 사전 요구사항

| 구성 | 필요 도구 | 확인 |
|------|-----------|------|
| 백엔드 | **Python 3.11+** | `python --version` |
| 프론트엔드 | **Node.js LTS (18/20+)** | `node --version` — 미설치 시 https://nodejs.org 에서 설치 |
| DB(선택) | **Oracle Instant Client** (Windows용) | `backend/.env` 의 `ORACLE_CLIENT_PATH` 경로에 존재 |

### 가장 빠른 실행 (배치 스크립트)

프로젝트 루트에서 아래 두 스크립트를 **각각 별도 창**으로 실행합니다.

```bat
run-local-backend.bat     REM 백엔드  → http://localhost:8088
run-local-frontend.bat    REM 프론트  → http://localhost:5173
```

브라우저에서 **http://localhost:5173** 접속 → 대시보드가 열립니다.
(`/api/*` 요청은 `frontend/vite.config.js` 프록시가 백엔드 8088 로 자동 전달)

### 수동 실행 (직접 명령)

**① 백엔드 (Flask)** — 새 터미널

```bash
cd backend
python -m pip install -r requirements.txt
python app.py
# → http://localhost:8088 에서 API 서버 구동
```

**② 프론트엔드 (React + Vite)** — 또 다른 새 터미널

```bash
cd frontend
npm install          # 최초 1회
npm run dev
# → http://localhost:5173 에서 대시보드 오픈
```

### 로컬 실행 시 환경 변수 (`backend/.env`)

로컬 실행에 맞춰 아래 두 값이 **Windows 실제 경로**로 설정되어 있어야 합니다.
(Docker 실행 시에는 `/erp_src` 볼륨과 Linux Instant Client 경로를 썼습니다)

```dotenv
# ERP 소스 실제 경로 (lineage 분석에 사용)
ERP_BASE=C:/eclipse_indongfn/workspace/IND_ERP

# Windows용 Oracle Instant Client (Thick mode)
ORACLE_CLIENT_PATH=C:\oracle\instantclient_23_7
```

> **참고**
> - Oracle 11g 는 `oracledb` thin mode 를 지원하지 않으므로 **Thick mode(Instant Client)** 가 필요합니다.
>   지정한 `ORACLE_CLIENT_PATH` 로딩에 실패하면 자동으로 thin mode 로 폴백하며, 이 경우 11g 연결이 실패할 수 있습니다.
> - `ERP_BASE` 경로가 없으면 lineage(SQL 계보) 관련 기능만 제한되고 나머지 모니터링은 정상 동작합니다.

### 종료

각 실행 창에서 **Ctrl + C**.

---

## 목차

1. [🖥️ 로컬 PC 실행 (Docker 미사용)](#-로컬-pc-실행-docker-미사용)
2. [프로젝트 구조](#프로젝트-구조)
3. [아키텍처 개요](#아키텍처-개요)
4. [~~빠른 시작 (Docker)~~ (비활성화)](#빠른-시작-docker)
5. [개발 모드](#개발-모드)
6. [환경 변수 참조](#환경-변수-참조)
7. [API 엔드포인트](#api-엔드포인트)
8. [주요 기능](#주요-기능)
9. [Oracle 클라이언트 모드](#oracle-클라이언트-모드)
10. [자주 묻는 사항](#자주-묻는-사항)
11. [변경 이력](#변경-이력)

---

## 프로젝트 구조

```
WAS_Monitor/
├── backend/
│   ├── app.py                 # Flask REST API (메인 서버)
│   ├── requirements.txt       # Python 패키지
│   ├── Dockerfile
│   ├── .env                   # 실제 환경변수 (git 제외, 직접 생성)
│   └── .env.example           # 환경변수 템플릿
│
├── frontend/
│   ├── src/
│   │   ├── main.jsx
│   │   ├── App.jsx            # 레이아웃, 탭, 모달 상태 관리
│   │   ├── index.css          # 디자인 시스템 (CSS 커스텀 프로퍼티)
│   │   └── components/
│   │       ├── Dashboard.jsx      # 메인 대시보드 (WAS · OOM · Top SQL)
│   │       ├── LogViewer.jsx      # SSH 로그 뷰어 + 오류 분석
│   │       ├── SqlModal.jsx       # SQL 상세 모달
│   │       ├── WasModal.jsx       # WAS 제어 터미널 모달
│   │       ├── HistoryPanel.jsx   # 이벤트 이력 (SQLite 조회 + CSV 내보내기)
│   │       ├── ResourcePanel.jsx  # 시스템 리소스 게이지 (Load · Memory · Disk)
│   │       └── SessionPanel.jsx   # Oracle 세션 · Lock 모니터링
│   ├── index.html
│   ├── vite.config.js
│   ├── package.json
│   ├── nginx.conf             # SPA 라우팅 + API 리버스 프록시
│   └── Dockerfile             # 멀티 스테이지 빌드 (node → nginx)
│
├── docker-compose.yml
├── .dockerignore
├── readMe.md
└── (backend/monitor.db)    # 컨테이너 실행 중 자동 생성 (SQLite 이벤트 이력)
```

---

## 아키텍처 개요

```
브라우저
  │
  │  HTTP / SSE
  ▼
┌─────────────────────────────┐
│  frontend  (nginx:alpine)   │  :80
│  - React SPA (정적 빌드)    │
│  - /api/* → backend 프록시  │
└──────────────┬──────────────┘
               │ proxy_pass  (Docker 내부 네트워크)
               ▼
┌─────────────────────────────┐
│  backend  (python:3.11)     │  :8088
│  - Flask REST API           │
│  - SSE 스트림 (WAS 제어)    │
│  - oracledb (Oracle 연결)   │
│  - paramiko (SSH -> WAS)    │
└──────────────┬──────────────┘
               │
       ┌───────┴───────┐
       ▼               ▼
  Oracle DB        WAS 서버 (SSH)
  (Top SQL 수집)   (상태 · 로그 · 제어)
```

nginx 는 `/api/` 경로 요청을 백엔드로 프록시하며, SSE 스트림을 위해
`proxy_buffering off` / `proxy_cache off` 설정이 적용되어 있습니다.

---

## 빠른 시작 (Docker)

> ⚠️ **이 방식은 현재 비활성화되어 있습니다.**
> 로컬 PC 직접 실행으로 전환하면서 `docker-compose.yml` 은 `docker-compose.yml.disabled` 로
> 이름이 변경되었습니다. 로컬 실행은 상단의 [🖥️ 로컬 PC 실행](#-로컬-pc-실행-docker-미사용) 을 참고하세요.
>
> Docker 로 다시 운영하려면: `docker-compose.yml.disabled` → `docker-compose.yml` 로 되돌린 뒤
> `docker compose up -d --build` 를 실행하고, `backend/.env` 의 `ERP_BASE` / `ORACLE_CLIENT_PATH` 를
> 다시 Linux 컨테이너 경로로 복원하세요. 아래 내용은 참고용으로 보존합니다.

### 사전 요구사항

- Docker Desktop (또는 Docker Engine + Compose Plugin)
- WAS 서버 SSH 접근 가능 네트워크 환경
- Oracle DB 접근 가능 네트워크 환경

### 1. 환경변수 파일 생성

```bash
cp backend/.env.example backend/.env
```

`backend/.env` 를 열어 실제 값으로 수정합니다.

```env
DB_HOST=192.168.x.x
DB_PASSWORD=실제비밀번호
SSH_HOST_WAS1=121.x.x.x
SSH_PASSWORD1=WAS1_SSH비밀번호
SSH_PASSWORD2=WAS2_SSH비밀번호
```

### 2. 빌드 및 실행

```bash
docker compose up -d --build
```

### 3. 접속

브라우저에서 `http://localhost` 로 접속합니다.

### 유용한 명령

```bash
# 실시간 로그 확인
docker compose logs -f

# 백엔드 로그만
docker compose logs -f backend

# 컨테이너 재시작
docker compose restart

# 중지 및 컨테이너 제거
docker compose down

# 이미지까지 삭제
docker compose down --rmi all
```

---

## 개발 모드

Docker 없이 로컬에서 백엔드와 프론트엔드를 각각 실행하는 방법입니다.

### 백엔드 (Flask)

```bash
cd backend

# 가상환경 생성 (선택, 권장)
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 패키지 설치
pip install -r requirements.txt

# 환경변수 설정
cp .env.example .env
# .env 파일 편집 후

# 서버 실행
python app.py
# -> http://localhost:8088 에서 실행
```

### 프론트엔드 (React + Vite)

```bash
cd frontend

# 패키지 설치
npm install

# 개발 서버 실행
npm run dev
# -> http://localhost:5173 에서 실행
```

`vite.config.js` 에 `/api` -> `http://localhost:8088` 프록시가 설정되어 있어
백엔드와 프론트엔드를 별도로 실행해도 API 통신이 정상 동작합니다.

### 프론트엔드 빌드 (선택)

```bash
cd frontend
npm run build      # dist/ 폴더에 정적 파일 생성
npm run preview    # 빌드 결과물 로컬 미리보기
```

---

## 환경 변수 참조

`backend/.env` 파일에서 설정합니다. 전체 항목은 `backend/.env.example` 참조.

| 변수 | 기본값 | 설명 |
|------|--------|------|
| `APP_PORT` | `8088` | Flask 서버 포트 |
| `DB_HOST` | — | Oracle DB 호스트 |
| `DB_PORT` | `1534` | Oracle DB 포트 |
| `DB_SID` | — | Oracle SID |
| `DB_USER` | — | DB 사용자 |
| `DB_PASSWORD` | — | DB 비밀번호 |
| `ORACLE_CLIENT_PATH` | (미설정) | Thick mode 사용 시 Instant Client 경로 |
| `SSH_HOST_WAS1` | — | WAS 서버 1 IP |
| `SSH_HOST_WAS2` | — | WAS 서버 2 IP |
| `SSH_USER` | — | SSH 사용자 |
| `SSH_PASSWORD1` | — | WAS1 SSH 비밀번호 |
| `SSH_PASSWORD2` | — | WAS2 SSH 비밀번호 |
| `SSH_PORT` | `3822` | SSH 포트 |
| `SSH_CONN_TIMEOUT` | `15` | SSH 연결 타임아웃(초) |
| `SSH_RETRY` | `2` | SSH 재시도 횟수 |
| `HEALTH_INTERVAL_SEC` | `30` | WAS 상태 수집 주기(초) |
| `OOM_INTERVAL_SEC` | `30` | OOM 수집 주기(초) |
| `TOPSQL_INTERVAL_SEC` | `300` | Top SQL 수집 주기(초) |
| `WAS1_1_URL` | (기본값) | WAS1-1 헬스체크 URL (선택 오버라이드) |
| `WAS1_1_LOG` | (기본값) | WAS1-1 로그 파일 경로 (선택 오버라이드) |

---

## API 엔드포인트

### 기본

| 메서드 | 경로 | 설명 |
|--------|------|------|
| GET | `/api/status` | WAS 상태 목록 (`?force=1` 로 즉시 수집) |
| GET | `/api/oom` | OOM 감지 결과 목록 (`?force=1` 지원) |
| GET | `/api/top-sql` | 최근 5분 Top SQL 상위 5건 (`?force=1` 지원) |
| GET | `/api/sql-detail?id=<sql_id>` | SQL 상세 (실행계획 포함) |
| GET | `/api/was-actions` | WAS 액션 정의 목록 |

### SSH / 로그

| 메서드 | 경로 | 설명 |
|--------|------|------|
| GET | `/api/ssh/stream?was=<name>&action=<act>` | SSE: WAS 제어 (START/STOP/KILL) |
| GET | `/api/ssh/logstream?was=<name>&lines=<n>` | SSE: WAS 로그 tail -F 스트림 |
| GET | `/api/ssh/logview?was=<name>&lines=<n>` | WAS 로그 스냅샷 조회 |
| GET | `/api/log-analysis?was=<name>&lines=<n>` | 로그 오류 카테고리별 건수 분석 |
| WS  | `/api/was-term/<was>` | **WebSocket: WAS 대화형 SSH 터미널** (`was1`/`was2`) |

### 이력 / 통계

| 메서드 | 경로 | 설명 |
|--------|------|------|
| GET | `/api/history` | WAS 상태 변경 이벤트 + OOM 이벤트 이력 (SQLite) |
| GET | `/api/system-resources?was=<name>` | 서버 Load · Memory · Disk 사용량 |
| GET | `/api/oracle-sessions` | Oracle 활성 세션 목록 및 Lock 대기 세션 |

### CSV 내보내기

| 메서드 | 경로 | 설명 |
|--------|------|------|
| GET | `/api/export/was-history.csv` | WAS 이벤트 이력 CSV (Excel BOM 포함) |
| GET | `/api/export/oom-history.csv` | OOM 이벤트 이력 CSV |
| GET | `/api/export/top-sql.csv` | 현재 Top SQL 목록 CSV |

### 추이 / 트렌드

| 메서드 | 경로 | 설명 |
|--------|------|------|
| GET | `/api/response-trend?was=<name>&limit=<n>` | WAS 응답시간 이력 (SQLite) |
| GET | `/api/oracle-tablespace` | Oracle Tablespace 사용량 |
| GET | `/api/top-sql-history?sql_id=<id>&limit=<n>` | Top SQL 누적 성능 추이 (SQLite) |
| GET | `/api/history?was=<name>&from=YYYY-MM-DD&to=YYYY-MM-DD` | 이력 필터 조회 (WAS명, 기간) |

---

## 주요 기능

### 대시보드

- **WAS 상태**: 30초 주기로 HTTP 헬스체크. 정상/중지 상태, HTTP 코드, 마지막 체크 시각 표시
- **응답시간 스파크라인**: WAS 항목별로 최근 20회 응답시간을 미니 차트로 시각화 (정상: 초록, 중지: 빨강)
- **OOM 감지**: 30초 주기로 WAS 로그 파일에서 `OutOfMemoryError` 패턴 탐지
- **Top SQL**: 5분 주기로 Oracle `V$SQL` 뷰에서 총 소요시간 기준 상위 5건 수집
- **즉시수집**: 각 카드의 "↻ 즉시수집" 버튼으로 다음 주기를 기다리지 않고 수동 갱신 가능
- **시스템 리소스**: 대시보드 하단에 WAS 서버별 Load Average · Memory · Disk 사용량 게이지 표시
- **Top SQL CSV 내보내기**: 상위 SQL 목록을 CSV 파일로 즉시 다운로드

### Oracle 세션 탭

- Oracle `V$SESSION` 기반 활성 세션 목록 실시간 조회 (30초 자동 갱신)
- Lock 대기 세션 별도 하이라이트 표시
- 세션 수 / Lock 대기 수 / 오래된 세션 요약 통계 표시
- **Tablespace 탭**: `DBA_DATA_FILES` / `DBA_FREE_SPACE` 기반 Tablespace별 사용량 게이지 표시 (70% 경고 / 85% 위험)

### 이력 탭

- WAS 상태 변경 이벤트 (UP → DOWN / DOWN → UP) SQLite 자동 저장
- OOM 감지 이벤트 SQLite 자동 저장
- WAS 이벤트 이력 / OOM 이력 CSV 내보내기
- **날짜 필터 / WAS 필터**: WAS명 선택 + 시작일/종료일로 이력 범위 조회
- **Top SQL 추이 탭**: Top SQL 수집마다 SQLite에 저장 → SQL_ID별 총 소요시간 막대 차트로 성능 변화 시각화

### 로그 뷰어 탭

- SSH 접속 후 지정 로그 파일 스냅샷 폴링 조회
- WAS 선택, 표시 줄 수, 필터 키워드 지원
- 하이라이트 프로파일: OOM 패턴 / Oracle 오류 / ERROR+Exception / 혼합
- **오류 분석**: 최근 2000줄 분석 후 OOM · Exception · ERROR · WARNING · ORA- 건수를 카테고리별로 표시

### WAS 제어 모달

- START / STOP / KILL 명령을 SSH로 실행하고 결과를 SSE 스트림으로 실시간 수신
- LOG 스트림: `tail -F` 방식으로 WAS 로그 실시간 추적
- 터미널 스타일 UI (표준 출력 / 오류 색상 구분)

### WAS 터미널 탭

- **좌우 분할 대화형 SSH 터미널**: 화면 좌측 WAS1, 우측 WAS2 에 각각 SSH 셸을 열어 한 화면에 나란히 표시
- xterm.js ↔ WebSocket(`/api/was-term/<was>`) ↔ paramiko `invoke_shell` 로 **실시간 양방향** 통신 (키 입력 즉시 전송, 색상/커서/화면 크기 반영)
- 각 창 상단에 연결 상태 표시등과 **재연결** 버튼 제공, 창 크기에 맞춰 PTY 자동 리사이즈

### SQL 상세 모달

- SQL 텍스트 전문 표시
- 실행 통계 (실행수, 총/평균 소요시간, 버퍼 GET, 디스크 READ)
- 실행계획(EXPLAIN PLAN) 표시

### 브라우저 알림

- WAS 상태가 UP → DOWN으로 변경되면 브라우저 알림 발송
- OOM 이벤트 신규 감지 시 브라우저 알림 발송
- 헤더 알림 버튼(🔔/🔕)으로 권한 상태 확인 및 허용 요청

### UI 기능

- 4개 탭 네비게이션: 대시보드 / Oracle 세션 / 이력 / 로그 뷰어
- 라이트 / 다크 모드 전환 (localStorage 저장)
- PNG 스크린샷 저장 (html2canvas 사용)

---

## Oracle 클라이언트 모드

### Thin mode (기본, 권장)

`python-oracledb` 2.x 는 Oracle Instant Client 없이 순수 Python으로 Oracle에 접속합니다.
`backend/.env` 에서 `ORACLE_CLIENT_PATH` 를 설정하지 않으면 Thin mode로 동작합니다.

Docker 컨테이너에 Oracle Instant Client를 설치할 필요가 없어 이미지 크기가 작습니다.

### Thick mode (구버전 Oracle DB 필수)

**Oracle DB 11g / 12c 등 구버전**에서 Thin mode로 접속하면 아래 오류가 발생합니다:

```
DPY-3010: connections to this database server version are not supported in python-oracledb thin mode
```

이 경우 Oracle Instant Client 11.2 zip 파일을 이용한 Thick mode 전환이 필요합니다.

#### 설정 방법

1. [Oracle Instant Client 다운로드 페이지](https://www.oracle.com/database/technologies/instant-client/linux-x86-64-downloads.html)에서
   `instantclient-basiclite-linux.x64-11.2.0.4.0.zip` 을 다운로드합니다.

2. zip 파일을 `backend/` 폴더에 복사합니다:
   ```
   backend/instantclient-basiclite-linux.x64-11.2.0.4.0.zip
   ```

3. `backend/Dockerfile` 내 Oracle Instant Client 설치 블록의 주석을 해제합니다.

4. `backend/.env` 에 경로를 지정합니다:
   ```env
   ORACLE_CLIENT_PATH=/opt/oracle/instantclient_11_2
   ```

5. 이미지를 재빌드합니다:
   ```bash
   docker compose up -d --build
   ```

#### 참고: Debian 12 (Bookworm) 호환성

`python:3.11-slim` 기본 이미지(Debian 12)는 `libaio.so.1t64` 를 제공합니다.
Dockerfile 에 아래 심볼릭 링크가 이미 포함되어 있어 별도 조치가 불필요합니다:

```dockerfile
RUN ln -sf /usr/lib/x86_64-linux-gnu/libaio.so.1t64 \
           /usr/lib/x86_64-linux-gnu/libaio.so.1
```

---

## 자주 묻는 사항

**Q. `http://localhost` 접속 시 502 Bad Gateway 가 뜹니다.**

백엔드 컨테이너가 아직 시작 중일 수 있습니다. `docker compose logs backend` 로 상태를 확인하세요.
Oracle DB 또는 SSH 연결 정보가 잘못 설정된 경우에도 백엔드가 초기화 오류를 낼 수 있습니다.

**Q. WAS 제어 후 LOG 스트림이 바로 끊깁니다.**

`nginx.conf` 의 `proxy_read_timeout 3600s` 설정을 확인하세요.
직접 백엔드(`http://localhost:8088`)에 접속해 SSE 동작 여부를 먼저 검증할 수 있습니다.

**Q. Top SQL 이 "데이터 없음" 으로 표시됩니다.**

Oracle DB 연결 정보를 확인하세요. DB 사용자에게 `V$SQL` 뷰 조회 권한이 필요합니다:

```sql
GRANT SELECT ON V_$SQL TO <사용자>;
```

**Q. 프론트엔드 포트를 80이 아닌 다른 포트로 변경하고 싶습니다.**

`docker-compose.yml` 에서 `ports` 설정을 변경합니다:

```yaml
ports:
  - "3000:80"   # 호스트 3000 -> 컨테이너 80
```

**Q. 백엔드 포트(8088)를 외부에 노출하지 않으려면?**

`docker-compose.yml` 에서 backend 의 `ports` 항목을 제거하면 됩니다.
프론트엔드가 nginx 를 통해 프록시하므로 내부 통신에는 영향이 없습니다.

**Q. `DPY-3010` 오류가 발생합니다.**

Oracle DB 버전이 구버전(11g/12c)인 경우 Thin mode가 지원되지 않습니다.
[Oracle 클라이언트 모드 > Thick mode](#oracle-클라이언트-모드) 섹션을 참고하여 Instant Client 11.2 를 적용하세요.

**Q. `DPI-1047: Cannot locate a 64-bit Oracle Client library` 오류가 발생합니다.**

Thick mode 설정 후 발생하는 경우 다음을 확인하세요:

- `ORACLE_CLIENT_PATH` 경로가 실제 압축 해제된 폴더명과 일치하는지 확인 (`instantclient_11_2`)
- `backend/` 폴더에 Instant Client zip 파일이 있는지 확인
- `docker compose logs backend` 에서 `[Oracle] Thick mode 초기화 실패` 메시지 상세 내용 확인

**Q. 브라우저 알림이 동작하지 않습니다.**

브라우저 알림은 HTTPS 또는 `localhost` 환경에서만 동작합니다.
알림 버튼(🔕)을 클릭하여 권한을 허용하세요.
브라우저 설정에서 해당 사이트의 알림이 차단된 경우 직접 허용으로 변경이 필요합니다.

**Q. 이력 데이터는 어디에 저장되나요?**

백엔드 컨테이너의 `/app/monitor.db` (SQLite) 파일에 저장됩니다.
컨테이너를 재시작해도 데이터가 유지되지만, `docker compose down` 후 컨테이너를 삭제하면 데이터가 초기화됩니다.
데이터를 영구 보존하려면 `docker-compose.yml` 에 볼륨을 추가하세요:

```yaml
backend:
  volumes:
    - ./data:/app/data
```

그리고 `app.py` 의 `_DB_FILE` 경로를 `/app/data/monitor.db` 로 수정합니다.

---

## 변경 이력

### v2.1 — 추이/트렌드 기능 확장

- **응답시간 스파크라인**: WAS별 최근 20회 응답시간 미니 차트 (SQLite `was_health` 자동 저장)
- **Oracle Tablespace 게이지**: DBA_DATA_FILES 기반 Tablespace 사용률 시각화 (Oracle 세션 탭)
- **이력 날짜/WAS 필터**: 이력 탭에서 WAS명 · 기간으로 이벤트 필터링
- **Top SQL 추이 차트**: 수집마다 SQLite 저장 → SQL_ID별 성능 변화 막대 차트 (이력 탭)

### v2.0 — 기능 확장

- **브라우저 알림**: WAS 중지 / OOM 감지 시 브라우저 알림 발송
- **SQLite 이력 저장**: WAS 상태 변경 이벤트 · OOM 이벤트 자동 기록
- **시스템 리소스 게이지**: Load Average · Memory · Disk 사용량 시각화
- **Oracle 세션 탭**: V$SESSION 활성 세션 · Lock 대기 세션 모니터링
- **로그 오류 분석**: OOM · Exception · ERROR · WARNING · ORA- 카테고리별 건수 집계
- **CSV 내보내기**: WAS 이력 · OOM 이력 · Top SQL CSV 다운로드

### v1.0 — 초기 릴리즈

- React + Vite 프론트엔드 / Flask 백엔드 구조로 리팩토링
- Docker Compose 단일 명령 배포
- WAS 상태 · OOM 감지 · Top SQL 대시보드
- WAS 제어 터미널 모달 (SSE 스트리밍)
- SQL 상세/실행계획 모달
- 로그 뷰어 (SSH 폴링)
- 라이트 / 다크 테마
