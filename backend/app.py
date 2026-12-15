# backend/app.py — Flask REST API (HTML 없음, React 프론트엔드와 분리)
# - Flask + CORS + oracledb + paramiko + python-dotenv
# - CORS: 프론트엔드(React/Vite)에서 cross-origin 요청 허용

from __future__ import annotations
import os
import re
import shlex
import socket
import time
import json
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

import sqlite3
import csv
import io
import threading
import concurrent.futures

import sys
import logging
import logging.handlers

# ===== 로그 설정 =====
# 콘솔(cmd 창)에 로그를 계속 출력하면
#  1) 창에서 마우스로 클릭/드래그(빠른 편집 모드) 시 출력이 막혀 서버 전체가 멈추고
#  2) 요청 로그가 계속 밀려 화면이 의미 없어지므로
# 모든 로그(print, 예외, 요청 로그)는 LOG_DIR(기본 E:\was_log)\backend.log 로 보내고
# 매일 자정에 backend.log.YYYY-MM-DD 로 넘기며, LOG_RETENTION_DAYS(기본 7일)가 지난 파일은 삭제한다.
# LOG_TO_CONSOLE=1 로 실행하면 기존처럼 콘솔에도 출력한다.
LOG_RETENTION_DAYS = int(os.getenv('LOG_RETENTION_DAYS', '7'))
_LOG_TO_CONSOLE = os.getenv('LOG_TO_CONSOLE', '0') == '1'

def _resolve_log_dir() -> str:
    candidates = [os.getenv('LOG_DIR') or r'E:\was_log',
                  os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')]
    for d in candidates:
        try:
            os.makedirs(d, exist_ok=True)
            return d
        except Exception:
            continue
    return os.path.dirname(os.path.abspath(__file__))

_LOG_DIR = _resolve_log_dir()   # E: 드라이브가 없으면 backend\logs 로 대체
LOG_FILE = os.path.join(_LOG_DIR, 'backend.log')

def _purge_old_logs() -> None:
    """LOG_DIR 안에서 보관 기간이 지난 backend.log* 파일 삭제."""
    cutoff = time.time() - LOG_RETENTION_DAYS * 86400
    try:
        for fn in os.listdir(_LOG_DIR):
            fp = os.path.join(_LOG_DIR, fn)
            if fn.startswith('backend.log') and fp != LOG_FILE and os.path.isfile(fp) \
                    and os.path.getmtime(fp) < cutoff:
                try:
                    os.remove(fp)
                except Exception:
                    pass
    except Exception:
        pass

def _log_purge_loop() -> None:
    while True:
        _purge_old_logs()
        time.sleep(3600)

def _disable_console_quick_edit() -> None:
    """Windows 콘솔의 '빠른 편집 모드'를 꺼서 창 클릭 시 프로세스가 멈추지 않게 한다."""
    if os.name != 'nt':
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if k32.GetConsoleMode(h, ctypes.byref(mode)):
            ENABLE_QUICK_EDIT_MODE = 0x0040
            ENABLE_EXTENDED_FLAGS  = 0x0080
            k32.SetConsoleMode(h, (mode.value & ~ENABLE_QUICK_EDIT_MODE) | ENABLE_EXTENDED_FLAGS)
    except Exception:
        pass

class _LoggerStream:
    """print()/traceback 출력을 로거로 넘기는 stdout/stderr 대체 스트림."""
    def __init__(self, logger: logging.Logger, level: int) -> None:
        self._logger = logger
        self._level = level
        self._buf = ''
        self._lock = threading.Lock()
    def write(self, s: str) -> int:
        with self._lock:
            self._buf += s
            while '\n' in self._buf:
                line, self._buf = self._buf.split('\n', 1)
                if line.strip():
                    self._logger.log(self._level, line.rstrip())
        return len(s)
    def flush(self) -> None:
        pass
    def isatty(self) -> bool:
        return False

def _setup_logging() -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    # 매일 자정 교체, 최대 LOG_RETENTION_DAYS 개 보관 (초과분은 핸들러가 삭제)
    fh = logging.handlers.TimedRotatingFileHandler(LOG_FILE, when='midnight', interval=1,
                                                   backupCount=LOG_RETENTION_DAYS, encoding='utf-8')
    fh.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(message)s'))
    root.addHandler(fh)
    if _LOG_TO_CONSOLE:
        sh = logging.StreamHandler(sys.__stdout__)
        sh.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(message)s'))
        root.addHandler(sh)
    # 매 요청마다 찍히는 werkzeug 접근 로그는 경고 이상만 기록
    logging.getLogger('werkzeug').setLevel(logging.WARNING)
    # SSH 접속마다 찍히는 paramiko INFO 로그('Authentication successful' 등) 억제
    logging.getLogger('paramiko').setLevel(logging.WARNING)
    # print() 와 처리되지 않은 예외 traceback 도 로그 파일로
    sys.stdout = _LoggerStream(logging.getLogger('stdout'), logging.INFO)    # type: ignore[assignment]
    sys.stderr = _LoggerStream(logging.getLogger('stderr'), logging.ERROR)   # type: ignore[assignment]
    # 보관 기간(7일) 지난 로그는 시작 시 + 1시간마다 정리 (backupCount 외 잔여 파일까지)
    threading.Thread(target=_log_purge_loop, name='log-purge', daemon=True).start()

if __name__ == '__main__':
    _disable_console_quick_edit()
    _setup_logging()

import requests
from flask import Flask, Response, request, abort, send_file
from flask_cors import CORS
try:
    from flask_sock import Sock  # type: ignore
except Exception:
    Sock = None  # type: ignore

# ===== .env 로드 =====
try:
    from dotenv import load_dotenv  # type: ignore
    load_dotenv()
except Exception:
    pass

# ===== Oracle 드라이버(oracledb) =====
try:
    import oracledb  # type: ignore
except Exception:
    oracledb = None  # type: ignore

# ===== SSH 라이브러리(paramiko) =====
try:
    import paramiko  # type: ignore
except Exception:
    paramiko = None  # type: ignore

# ===== 설정 =====
APP_PORT = int(os.getenv('APP_PORT', '8088'))
TZ = timezone(timedelta(hours=9))

# WAS 헬스 URL
WAS_HEALTH_URLS = [
    { 'name': 'was1-1', 'url': os.getenv('WAS1_1_URL', 'http://121.166.162.31:8001/index_innos_new_test.jsp') },
    { 'name': 'was1-2', 'url': os.getenv('WAS1_2_URL', 'http://121.166.162.31:8002/index_innos_new_test.jsp') },
    { 'name': 'was2-1', 'url': os.getenv('WAS2_1_URL', 'http://121.166.162.32:8001/index_innos_new_test.jsp') },
    { 'name': 'was2-2', 'url': os.getenv('WAS2_2_URL', 'http://121.166.162.32:8002/index_innos_new_test.jsp') },
]

# Apache 헬스체크 대상 (서버별 80/443 포트)
#   APACHE_SERVERS="이름=호스트,이름=호스트"  (기본: WAS1/WAS2 서버)
def _parse_apache_servers() -> List[Dict[str, str]]:
    raw = os.getenv('APACHE_SERVERS', '').strip()
    if raw:
        out = []
        for tok in raw.split(','):
            tok = tok.strip()
            if not tok:
                continue
            name, _, host = tok.partition('=')
            if not host:
                host = name
            out.append({'name': name.strip(), 'host': host.strip()})
        return out
    return [
        {'name': 'WAS1', 'host': os.getenv('SSH_HOST_WAS1', '121.166.162.31')},
        {'name': 'WAS2', 'host': os.getenv('SSH_HOST_WAS2', '121.166.162.32')},
    ]

APACHE_SERVERS = _parse_apache_servers()
APACHE_PATH    = os.getenv('APACHE_HEALTH_PATH', '/')

# 로그 경로 (뷰어/팝업 LOG 공용)
OOM_LOGS = [
    { 'name': 'was1-1', 'path': os.getenv('WAS1_1_LOG', '/sw/weblogic/domains/InnosDomain/logs/InnosMS1/InnosMS1.out') },
    { 'name': 'was1-2', 'path': os.getenv('WAS1_2_LOG', '/sw/weblogic/domains/InnosDomain/logs/InnosMS2/InnosMS2.out') },
    { 'name': 'was2-1', 'path': os.getenv('WAS2_1_LOG', '/sw/weblogic/domains/InnosDomain/logs/InnosMS1/InnosMS1.out') },
    { 'name': 'was2-2', 'path': os.getenv('WAS2_2_LOG', '/sw/weblogic/domains/InnosDomain/logs/InnosMS2/InnosMS2.out') },
]

# DB 설정
DB_HOST = os.getenv('DB_HOST', '192.168.200.20')
DB_PORT = int(os.getenv('DB_PORT', '1534'))
DB_SID  = os.getenv('DB_SID',  'INNOSKR')
DB_USER = os.getenv('DB_USER', 'ss10dev')
DB_PASS = os.getenv('DB_PASSWORD', '')

ORACLE_CLIENT_PATH = os.getenv('ORACLE_CLIENT_PATH')  # Linux: /opt/oracle/instantclient

# DB 서버 SSH (HP-UX 백업 모니터링)
PRD_DB_HOST     = os.getenv('PRD_DB_HOST', '')
PRD_DB_USER     = os.getenv('PRD_DB_USER', 'root')
PRD_DB_PASSWORD = os.getenv('PRD_DB_PASSWORD', '')
PRD_SSH_PORT    = int(os.getenv('PRD_SSH_PORT', '22'))
HOTBACKUP_BASE  = os.getenv('HOTBACKUP_BASE', 'backup02/hotbackup')

# WMS 서버 SSH (CentOS 7.9 백업 모니터링)
WMS_DB_HOST      = os.getenv('WMS_DB_HOST', '')
WMS_DB_USER      = os.getenv('WMS_DB_USER', 'root')
WMS_DB_PASSWORD  = os.getenv('WMS_DB_PASSWORD', '')
WMS_SSH_PORT     = int(os.getenv('WMS_SSH_PORT', '22'))
WMS_HOTBACKUP_BASE = os.getenv('WMS_HOTBACKUP_BASE', '/backup')

# 그룹웨어 서버 SSH (CentOS 7.8 백업 모니터링)
GW_DB_HOST       = os.getenv('GW_DB_HOST', '')
GW_DB_USER       = os.getenv('GW_DB_USER', 'root')
GW_DB_PASSWORD   = os.getenv('GW_DB_PASSWORD', '')
GW_SSH_PORT      = int(os.getenv('GW_SSH_PORT', '22'))
GW_HOTBACKUP_BASE = os.getenv('GW_HOTBACKUP_BASE', '/backup/hotbackup/file')

# 메신저 서버 SSH (MariaDB 백업 모니터링)
MSG_DB_HOST      = os.getenv('MSG_DB_HOST', '')
MSG_DB_USER      = os.getenv('MSG_DB_USER', 'root')
MSG_DB_PASSWORD  = os.getenv('MSG_DB_PASSWORD', '')
MSG_SSH_PORT     = int(os.getenv('MSG_SSH_PORT', '22'))
MSG_HOTBACKUP_BASE = os.getenv('MSG_HOTBACKUP_BASE', '/mariaData/backup_sql')

# 메신저 MariaDB 접속 계정
MSG_MYSQL_USER     = os.getenv('MSG_MYSQL_USER', 'ucware')
MSG_MYSQL_PASSWORD = os.getenv('MSG_MYSQL_PASSWORD', '')

# SSH 접속 정보
SSH_HOST_WAS1 = os.getenv('SSH_HOST_WAS1', '121.166.162.31')
SSH_HOST_WAS2 = os.getenv('SSH_HOST_WAS2', '121.166.162.32')
SSH_USER       = os.getenv('SSH_USER', 'weblogic')
SSH_PASSWORD1  = os.getenv('SSH_PASSWORD1', '')
SSH_PASSWORD2  = os.getenv('SSH_PASSWORD2', '')
SSH_PORT       = int(os.getenv('SSH_PORT', '22'))

# SSH 안정화 파라미터
SSH_CONN_TIMEOUT     = int(os.getenv('SSH_CONN_TIMEOUT', '15'))
SSH_BANNER_TIMEOUT   = int(os.getenv('SSH_BANNER_TIMEOUT', '20'))
SSH_AUTH_TIMEOUT     = int(os.getenv('SSH_AUTH_TIMEOUT', '20'))
SSH_KEEPALIVE_SEC    = int(os.getenv('SSH_KEEPALIVE_SEC', '30'))
SSH_RETRY            = int(os.getenv('SSH_RETRY', '2'))

# 주기
HEALTH_INTERVAL = int(os.getenv('HEALTH_INTERVAL_SEC', '30'))
OOM_INTERVAL    = int(os.getenv('OOM_INTERVAL_SEC', '30'))
TOP_INTERVAL    = int(os.getenv('TOPSQL_INTERVAL_SEC', str(5 * 60)))
APACHE_INTERVAL = int(os.getenv('APACHE_INTERVAL_SEC', '5'))
APACHE_TIMEOUT  = float(os.getenv('APACHE_TIMEOUT_SEC', '3'))

# ===== 캐시 =====
cache: Dict[str, Any] = {
    'was': {'ts': 0, 'data': None},
    'oom': {'ts': 0, 'data': None},
    'top': {'ts': 0, 'data': None},
    'apache': {'ts': 0, 'data': None},
}

# ===== SQLite 이력 DB =====
# contracts_data 폴더는 Docker 볼륨으로 마운트되어 있어 재배포 후에도 데이터가 유지됩니다
_CONTRACTS_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'contracts_data')
os.makedirs(_CONTRACTS_DATA_DIR, exist_ok=True)
_DB_FILE = os.path.join(_CONTRACTS_DATA_DIR, 'monitor.db')

def _db():
    conn = sqlite3.connect(_DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def _init_db():
    conn = _db()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS was_events (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                ts        TEXT NOT NULL,
                was       TEXT NOT NULL,
                status    TEXT NOT NULL,
                http_code INTEGER,
                error     TEXT
            );
            CREATE TABLE IF NOT EXISTS oom_events (
                id   INTEGER PRIMARY KEY AUTOINCREMENT,
                ts   TEXT NOT NULL,
                was  TEXT NOT NULL,
                line TEXT
            );
            CREATE TABLE IF NOT EXISTS was_health (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                ts          TEXT NOT NULL,
                was         TEXT NOT NULL,
                up          INTEGER NOT NULL,
                response_ms INTEGER,
                http_code   INTEGER
            );
            CREATE TABLE IF NOT EXISTS topsql_history (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                ts                TEXT NOT NULL,
                sql_id            TEXT NOT NULL,
                total_elapsed_sec REAL,
                avg_elapsed_sec   REAL,
                executions        INTEGER
            );
            CREATE TABLE IF NOT EXISTS lock_events (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                ts               TEXT NOT NULL,
                sid              INTEGER,
                username         TEXT,
                event            TEXT,
                wait_class       TEXT,
                wait_sec         REAL,
                blocking_session INTEGER,
                machine          TEXT
            );
            CREATE TABLE IF NOT EXISTS action_history (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                ts           TEXT NOT NULL,
                was          TEXT NOT NULL,
                action       TEXT NOT NULL,
                client_ip    TEXT,
                result       TEXT DEFAULT '진행중',
                exit_code    INTEGER,
                duration_sec REAL
            );
            CREATE TABLE IF NOT EXISTS disk_snapshots (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                ts        TEXT NOT NULL,
                server    TEXT NOT NULL,
                host      TEXT NOT NULL,
                mount     TEXT NOT NULL,
                total_kb  INTEGER,
                used_kb   INTEGER,
                avail_kb  INTEGER,
                pct       INTEGER
            );
            CREATE TABLE IF NOT EXISTS contracts (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                category        TEXT    NOT NULL DEFAULT '',
                vendor_name     TEXT    NOT NULL DEFAULT '',
                amount_supply   INTEGER DEFAULT 0,
                amount_vat      INTEGER DEFAULT 0,
                amount_total    INTEGER DEFAULT 0,
                contract_type   TEXT    DEFAULT '계약기간(1년)',
                date_from       TEXT    NOT NULL DEFAULT '',
                date_to         TEXT    NOT NULL DEFAULT '',
                notes           TEXT    DEFAULT '',
                image_filename  TEXT    DEFAULT '',
                created_at      TEXT    DEFAULT (datetime('now','localtime'))
            );
        """)
        conn.commit()
        # 초기 데이터 시드 (테이블이 비어 있을 때만)
        cnt = conn.execute('SELECT COUNT(*) FROM contracts').fetchone()[0]
        if cnt == 0:
            _SEED = [
                ('서버유지보수료',       '알에스아이티',   1738000, 173800, 1911800, '계약기간(1년)', '2025.10.01', '2026.09.30', ''),
                ('방화벽 유지보수료',    '넷프랜드',       1180000, 118000, 1298000, '계약기간(1년)', '2025.07.01', '2026.06.30', ''),
                ('그룹웨어 유지보수료',  '(주)다우기술',    625000,  62500,  687500, '계약기간(1년)', '2025.06.01', '2026.05.31', ''),
                ('DB 유지보수료',        '키슬로',         1000000, 100000, 1100000, '계약기간(1년)', '2025.10.01', '2026.09.30', ''),
                ('PC 및 기타 유지보수료','SN정보시스템',   2400000, 240000, 2640000, '계약기간(1년)', '2025.10.01', '2026.09.30', ''),
                ('메신저 유지보수료',    '유씨웨어',        509000,  50900,  559900, '계약기간(1년)', '2025.11.30', '2026.11.30', ''),
            ]
            conn.executemany(
                '''INSERT INTO contracts
                   (category,vendor_name,amount_supply,amount_vat,amount_total,
                    contract_type,date_from,date_to,notes)
                   VALUES (?,?,?,?,?,?,?,?,?)''',
                _SEED
            )
            conn.commit()
    finally:
        conn.close()

_init_db()

# ─── 계약업체 이미지 저장 경로 ───────────────────────────────────────────────
_CONTRACTS_IMG_DIR = os.path.join(_CONTRACTS_DATA_DIR, 'images')

def _days_remaining_contract(date_to_str: str) -> int:
    from datetime import date as _date
    try:
        parts = (date_to_str or '').strip().split('.')
        dt = _date(int(parts[0]), int(parts[1]), int(parts[2]))
        return (dt - _date.today()).days
    except Exception:
        return 9999

def _contract_row_to_dict(row: sqlite3.Row) -> Dict:
    d = dict(row)
    d['days_remaining'] = _days_remaining_contract(d.get('date_to', ''))
    return d

_prev_was: Dict[str, bool] = {}  # was_name → wasUp
_prev_oom: Dict[str, bool] = {}  # was_name → had_oom

def _save_was_event(was_name: str, status: str, http_code: int, error: Optional[str]) -> None:
    try:
        conn = _db()
        conn.execute(
            'INSERT INTO was_events (ts,was,status,http_code,error) VALUES (?,?,?,?,?)',
            (now_iso(), was_name, status, http_code, error)
        )
        conn.commit(); conn.close()
    except Exception as e:
        print(f'[DB] was_event 저장 실패: {e}', flush=True)

def _save_was_health(was_name: str, up: bool, response_ms: int, http_code: int) -> None:
    try:
        conn = _db()
        conn.execute(
            'INSERT INTO was_health (ts,was,up,response_ms,http_code) VALUES (?,?,?,?,?)',
            (now_iso(), was_name, 1 if up else 0, response_ms, http_code)
        )
        conn.commit(); conn.close()
    except Exception as e:
        print(f'[DB] was_health 저장 실패: {e}', flush=True)

def _save_topsql_history(rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    try:
        ts = now_iso()
        conn = _db()
        for r in rows:
            conn.execute(
                'INSERT INTO topsql_history (ts,sql_id,total_elapsed_sec,avg_elapsed_sec,executions) VALUES (?,?,?,?,?)',
                (ts, r.get('sql_id',''), r.get('total_elapsed_sec'), r.get('avg_elapsed_sec'), r.get('executions'))
            )
        conn.commit(); conn.close()
    except Exception as e:
        print(f'[DB] topsql_history 저장 실패: {e}', flush=True)

def _get_client_ip() -> str:
    """요청자 IP 추출 (nginx X-Forwarded-For 우선)"""
    xff = request.headers.get('X-Forwarded-For', '')
    if xff:
        return xff.split(',')[0].strip()
    return request.remote_addr or 'unknown'

def _save_action_start(was: str, action: str, client_ip: str) -> int:
    """WAS 작업 시작 기록 → action_history id 반환"""
    try:
        conn = _db()
        cur = conn.execute(
            'INSERT INTO action_history (ts,was,action,client_ip,result) VALUES (?,?,?,?,?)',
            (now_iso(), was, action, client_ip, '진행중')
        )
        action_id = cur.lastrowid
        conn.commit(); conn.close()
        return action_id or 0
    except Exception as e:
        print(f'[DB] action_history 시작 저장 실패: {e}', flush=True)
        return 0

def _save_action_result(action_id: int, result: str, exit_code: int, duration_sec: float) -> None:
    """WAS 작업 결과 업데이트"""
    if not action_id:
        return
    try:
        conn = _db()
        conn.execute(
            'UPDATE action_history SET result=?,exit_code=?,duration_sec=? WHERE id=?',
            (result, exit_code, round(duration_sec, 1), action_id)
        )
        conn.commit(); conn.close()
    except Exception as e:
        print(f'[DB] action_history 결과 업데이트 실패: {e}', flush=True)

def _save_oom_event(was_name: str, line: str) -> None:
    try:
        conn = _db()
        conn.execute(
            'INSERT INTO oom_events (ts,was,line) VALUES (?,?,?)',
            (now_iso(), was_name, line)
        )
        conn.commit(); conn.close()
    except Exception as e:
        print(f'[DB] oom_event 저장 실패: {e}', flush=True)

# ===== 유틸 =====
def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec='seconds')

def tail_lines(path: str, max_lines: int = 1000) -> List[str]:
    if not os.path.exists(path):
        return []
    size = os.path.getsize(path)
    block = 1024
    data = bytearray()
    with open(path, 'rb') as f:
        pos = size
        lines_found = 0
        while pos > 0 and lines_found <= max_lines:
            read_size = block if pos - block > 0 else pos
            pos -= read_size
            f.seek(pos)
            data[:0] = f.read(read_size)
            lines_found = data.count(b'\n')
    text = data.decode('utf-8', errors='ignore')
    lines = text.splitlines()
    return lines[-max_lines:]

# ===== WAS 헬스 =====
def get_was_status(force: bool = False) -> Dict[str, Any]:
    if (not force) and time.time() - cache['was']['ts'] < HEALTH_INTERVAL and cache['was']['data']:
        return cache['was']['data']

    lst = []
    any_up = False
    for item in WAS_HEALTH_URLS:
        up = False; code = -1; err = None; elapsed_ms = -1
        try:
            t0 = time.time()
            r = requests.get(item['url'], timeout=2)
            elapsed_ms = int((time.time() - t0) * 1000)
            code = r.status_code
            up = (200 <= code < 400)
        except Exception as e:
            elapsed_ms = int((time.time() - t0) * 1000) if 't0' in dir() else -1
            err = str(e)
            up = False
        any_up = any_up or up
        _save_was_health(item['name'], up, elapsed_ms, code)
        lst.append({
            'name': item['name'],
            'url': item['url'],
            'wasUp': up,
            'httpCode': code,
            'responseMs': elapsed_ms,
            'error': err,
            'checked': now_iso(),
        })

    data = { 'list': lst, 'overallUp': any_up, 'checked': now_iso() }
    cache['was'] = {'ts': time.time(), 'data': data}
    # 상태 변화 이력 기록
    global _prev_was
    for item in lst:
        prev = _prev_was.get(item['name'])
        cur  = item['wasUp']
        if prev is not None and prev != cur:
            _save_was_event(item['name'], 'up' if cur else 'down',
                            item.get('httpCode', -1), item.get('error'))
        _prev_was[item['name']] = cur
    return data

# ===== OOM 체크 =====
OOM_KEYS = ['OutOfMemoryError', 'Java heap space', 'GC overhead limit exceeded', 'Killed process']

def get_oom_status(force: bool = False) -> Dict[str, Any]:
    if (not force) and time.time() - cache['oom']['ts'] < OOM_INTERVAL and cache['oom']['data']:
        return cache['oom']['data']

    lst = []
    for item in OOM_LOGS:
        path = item['path']
        last_hit = None
        err = None
        try:
            for line in reversed(tail_lines(path, 1000)):
                if any(k in line for k in OOM_KEYS):
                    last_hit = line
                    break
        except Exception as e:
            err = str(e)
        lst.append({
            'name': item['name'],
            'path': path,
            'lastOomAt': now_iso() if last_hit else None,
            'lastOomLine': last_hit,
            'checked': now_iso(),
            'error': err,
        })

    data = { 'list': lst, 'checked': now_iso() }
    cache['oom'] = {'ts': time.time(), 'data': data}
    # OOM 신규 감지 이력 기록
    global _prev_oom
    for item in lst:
        prev_had = _prev_oom.get(item['name'], False)
        cur_has  = bool(item.get('lastOomAt'))
        if cur_has and not prev_had:
            _save_oom_event(item['name'], item.get('lastOomLine') or '')
        _prev_oom[item['name']] = cur_has
    return data

# ===== Apache 헬스체크 (80 / 443) =====
try:
    import urllib3  # type: ignore
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except Exception:
    pass

_apache_lock = threading.Lock()

def _check_apache_port(host: str, port: int) -> Dict[str, Any]:
    scheme = 'https' if port == 443 else 'http'
    url = f'{scheme}://{host}{"" if port in (80, 443) else ":" + str(port)}{APACHE_PATH}'
    up = False; code = -1; err = None; server = None
    t0 = time.time()
    try:
        # 사설/IP 인증서 대비 verify=False, 리다이렉트는 따라가지 않음(80→443 리다이렉트도 정상 응답으로 간주)
        r = requests.get(url, timeout=APACHE_TIMEOUT, verify=False, allow_redirects=False)
        code = r.status_code
        server = r.headers.get('Server')
        up = code < 500   # 응답이 오면 Apache 프로세스는 살아있음 (5xx 는 이상으로 판단)
        if not up:
            err = f'HTTP {code}'
    except requests.exceptions.SSLError as e:
        err = 'SSL 오류: ' + str(e)[:200]
    except requests.exceptions.ConnectTimeout:
        err = '연결 시간 초과'
    except requests.exceptions.ReadTimeout:
        err = '응답 시간 초과'
    except requests.exceptions.ConnectionError as e:
        err = '연결 실패: ' + str(e)[:200]
    except Exception as e:
        err = str(e)[:200]
    return {
        'port': port,
        'url': url,
        'up': up,
        'httpCode': code,
        'responseMs': int((time.time() - t0) * 1000),
        'server': server,
        'error': err,
    }

def get_apache_status(force: bool = False) -> Dict[str, Any]:
    with _apache_lock:
        if (not force) and time.time() - cache['apache']['ts'] < APACHE_INTERVAL and cache['apache']['data']:
            return cache['apache']['data']

        jobs = [(srv, port) for srv in APACHE_SERVERS for port in (80, 443)]
        results: Dict[Tuple[str, int], Dict[str, Any]] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(jobs))) as ex:
            futs = {ex.submit(_check_apache_port, srv['host'], port): (srv['name'], port) for srv, port in jobs}
            for f in concurrent.futures.as_completed(futs):
                results[futs[f]] = f.result()

        checked = now_iso()
        lst = []
        for srv in APACHE_SERVERS:
            ports = [results[(srv['name'], p)] for p in (80, 443)]
            lst.append({
                'name': srv['name'],
                'host': srv['host'],
                'ports': ports,
                'allUp': all(p['up'] for p in ports),
                'checked': checked,
            })

        data = {
            'list': lst,
            'upCount': sum(1 for x in lst for p in x['ports'] if p['up']),
            'total': sum(len(x['ports']) for x in lst),
            'interval': APACHE_INTERVAL,
            'checked': checked,
        }
        cache['apache'] = {'ts': time.time(), 'data': data}
        return data

# ===== Top SQL =====
TOP_SQL = (
    "SELECT * FROM ("
    "  SELECT s.sql_id, SUBSTR(s.sql_text,1,4000) AS sql_text, s.executions,"
    "         ROUND(s.elapsed_time/1e6,2) AS total_elapsed_sec,"
    "         ROUND(CASE WHEN s.executions>0 THEN (s.elapsed_time/1e6)/s.executions END,3) AS avg_elapsed_sec,"
    "         s.buffer_gets, s.disk_reads, s.last_active_time"
    "    FROM v$sql s"
    "   WHERE s.last_active_time >= SYSDATE - (5/1440)"
    "     AND NOT (UPPER(NVL(s.sql_text,' ')) LIKE '%SP_AUTO_RT_SAVE%'"
    "              OR UPPER(NVL(s.sql_text,' ')) LIKE '%SP_SEARCH_RT_CHECK%')"
    "   ORDER BY s.elapsed_time DESC"
    ") WHERE ROWNUM <= 5"
)

def init_oracle_client_if_needed() -> str:
    global oracledb
    if oracledb is None:
        return 'unavailable'
    try:
        if ORACLE_CLIENT_PATH and hasattr(oracledb, 'init_oracle_client'):
            oracledb.init_oracle_client(lib_dir=ORACLE_CLIENT_PATH)
            print(f'[Oracle] Thick mode: {ORACLE_CLIENT_PATH}', flush=True)
            return 'thick'
        print('[Oracle] Thin mode (ORACLE_CLIENT_PATH 미설정)', flush=True)
        return 'thin'
    except Exception as e:
        print(f'[Oracle] Thick mode 초기화 실패 → thin mode 폴백. 원인: {e}', flush=True)
        return 'thin'

ORACLE_MODE = init_oracle_client_if_needed()

def get_db_top_sql(force: bool = False) -> Dict[str, Any]:
    if (not force) and time.time() - cache['top']['ts'] < TOP_INTERVAL and cache['top']['data']:
        return cache['top']['data']

    if oracledb is None:
        data = {'updated': now_iso(), 'rows': [], 'error': 'python-oracledb 미설치', 'mode': ORACLE_MODE}
        cache['top'] = {'ts': time.time(), 'data': data}
        return data

    rows: List[Dict[str, Any]] = []
    try:
        dsn = oracledb.makedsn(DB_HOST, DB_PORT, sid=DB_SID)
        conn = oracledb.connect(user=DB_USER, password=DB_PASS, dsn=dsn)
        try:
            cur = conn.cursor()
            cur.execute(TOP_SQL)
            cols = [d[0].lower() for d in cur.description]
            for rec in cur:
                r = dict(zip(cols, rec))
                lat = r.get('last_active_time')
                if lat is not None:
                    try:
                        if hasattr(lat, 'timetuple'):
                            r['last_active_time'] = (lat.replace(tzinfo=TZ)).isoformat(timespec='seconds')
                        else:
                            r['last_active_time'] = str(lat)
                    except Exception:
                        r['last_active_time'] = str(lat)
                for k in ['executions', 'buffer_gets', 'disk_reads']:
                    if r.get(k) is not None:
                        try: r[k] = int(r[k])
                        except Exception: pass
                for k in ['total_elapsed_sec', 'avg_elapsed_sec']:
                    if r.get(k) is not None:
                        try: r[k] = float(r[k])
                        except Exception: pass
                rows.append(r)
        finally:
            try: cur.close()
            except Exception: pass
            try: conn.close()
            except Exception: pass
        data = {'updated': now_iso(), 'rows': rows, 'mode': ORACLE_MODE}
    except Exception as e:
        data = {'updated': now_iso(), 'rows': [], 'error': str(e), 'mode': ORACLE_MODE}

    cache['top'] = {'ts': time.time(), 'data': data}
    if rows:
        _save_topsql_history(rows)
    return data

# ===== SQL 상세/리스크 =====
RISK_PATTERNS = [
    ('TABLE ACCESS FULL', '대량 풀스캔 가능'),
    ('CARTESIAN', '카테시안 조인 위험'),
    ('HASH JOIN', '대용량 해시 조인 비용'),
    ('SORT (ORDER BY)', '정렬 비용/임시공간 사용'),
]

def analyze_risk(sql_row: Dict[str, Any], plan_text: str) -> Dict[str, Any]:
    flags: List[str] = []
    for kw, msg in RISK_PATTERNS:
        if plan_text and kw in plan_text:
            flags.append(msg)
    try:
        avg = float(sql_row.get('avg_elapsed_sec') or 0)
        gets = int(sql_row.get('buffer_gets') or 0)
        reads = int(sql_row.get('disk_reads') or 0)
        execs = int(sql_row.get('executions') or 0)
    except Exception:
        avg = 0; gets = 0; reads = 0; execs = 0
    if avg > 1.0: flags.append('평균 수행시간이 1초 초과')
    if gets > 1_000_000: flags.append('버퍼 접근량이 매우 높음')
    if reads > 100_000: flags.append('디스크 읽기량이 매우 높음')
    if execs == 0 and (gets > 0 or reads > 0): flags.append('통계 불일치 가능')
    summary = ' · '.join(flags) if flags else '특이 리스크 패턴 없음'
    return {'flags': flags, 'summary': summary}

def get_sql_detail(sql_id: str) -> Dict[str, Any]:
    if oracledb is None:
        return {'error': 'python-oracledb 미설치'}
    dsn = oracledb.makedsn(DB_HOST, DB_PORT, sid=DB_SID)
    try:
        conn = oracledb.connect(user=DB_USER, password=DB_PASS, dsn=dsn)
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT s.sql_id,
                       SUBSTR(s.sql_text,1,4000) sql_text,
                       s.executions,
                       ROUND(s.elapsed_time/1e6,2) total_elapsed_sec,
                       ROUND(CASE WHEN s.executions>0 THEN (s.elapsed_time/1e6)/s.executions END,3) avg_elapsed_sec,
                       s.buffer_gets, s.disk_reads, s.last_active_time
                  FROM v$sql s
                 WHERE s.sql_id = :sql_id
                 ORDER BY s.last_active_time DESC
            """, {'sql_id': sql_id})
            row = cur.fetchone()
            if not row:
                return {'error': '해당 SQL_ID를 v$sql에서 찾을 수 없습니다.'}
            cols = [d[0].lower() for d in cur.description]
            sql_row = dict(zip(cols, row))
            plan_text = ''
            try:
                cur2 = conn.cursor()
                cur2.execute(
                    "SELECT * FROM TABLE(DBMS_XPLAN.DISPLAY_CURSOR(sql_id => :sql_id, format => 'ALLSTATS LAST'))",
                    {'sql_id': sql_id}
                )
                plan_lines = [r[0] for r in cur2]
                plan_text = "\n".join(plan_lines)
                try: cur2.close()
                except Exception: pass
            except Exception as e:
                plan_text = f"실행계획 조회 실패: {e}"
            risk = analyze_risk(sql_row, plan_text)
            if sql_row.get('last_active_time') is not None:
                lat = sql_row['last_active_time']
                try:
                    if hasattr(lat, 'timetuple'):
                        sql_row['last_active_time'] = (lat.replace(tzinfo=TZ)).isoformat(timespec='seconds')
                    else:
                        sql_row['last_active_time'] = str(lat)
                except Exception:
                    sql_row['last_active_time'] = str(lat)
            return {'sql': sql_row, 'plan': plan_text, 'risk': risk}
        finally:
            try: cur.close()
            except Exception: pass
            try: conn.close()
            except Exception: pass
    except Exception as e:
        return {'error': str(e)}

# ===== SSH 유틸 =====
def host_for_was(was_name: str) -> str:
    if was_name.startswith('was1'): return SSH_HOST_WAS1
    if was_name.startswith('was2'): return SSH_HOST_WAS2
    raise ValueError('알 수 없는 WAS 이름')

def password_for_was(was_name: str) -> str:
    if was_name.startswith('was2'): return SSH_PASSWORD2
    return SSH_PASSWORD1

def get_log_path_for_was(was_name: str) -> Optional[str]:
    for x in OOM_LOGS:
        if x['name'] == was_name:
            return x['path']
    return None

def _connect_ssh_with_retry(host: str, username: str, password: str) -> 'paramiko.SSHClient':
    if paramiko is None:
        raise RuntimeError("paramiko 미설치")
    last_err: Optional[Exception] = None
    attempts = SSH_RETRY + 1
    for i in range(attempts):
        try:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(
                hostname=host, port=SSH_PORT,
                username=username, password=password,
                timeout=SSH_CONN_TIMEOUT,
                banner_timeout=SSH_BANNER_TIMEOUT,
                auth_timeout=SSH_AUTH_TIMEOUT,
                look_for_keys=False, allow_agent=False,
            )
            try:
                sock = client.get_transport().sock
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            except Exception:
                pass
            try:
                client.get_transport().set_keepalive(SSH_KEEPALIVE_SEC)
            except Exception:
                pass
            return client
        except Exception as e:
            last_err = e
            if i < attempts - 1:
                time.sleep(1 + i)
    raise last_err if last_err else RuntimeError("SSH 연결 실패")

def _build_exec_inner(command: str, env: Optional[Dict[str, str]] = None) -> str:
    cwd  = os.path.dirname(command) if command.startswith('/') else None
    base = os.path.basename(command)
    exports = ''
    if env:
        exports = '; '.join([f"export {k}={shlex.quote(v)}" for k, v in env.items()]) + '; '
    if cwd:
        inner = (
            f"{exports}"
            f"cd {shlex.quote(cwd)} && "
            f"[ -x ./{shlex.quote(base)} ] || chmod +x {shlex.quote(base)}; "
            f"./{shlex.quote(base)}"
        )
    else:
        inner = (
            f"{exports}"
            f"[ -x {shlex.quote(command)} ] || chmod +x {shlex.quote(command)}; "
            f"{command}"
        )
    return f"bash -lc {shlex.quote(inner)}"

def ssh_run(host: str, username: str, password: str, command: str, read_timeout: int = 15) -> Tuple[int, str, str]:
    """SSH로 임의 명령을 실행하고 (rc, stdout, stderr) 반환"""
    client = None
    try:
        client = _connect_ssh_with_retry(host, username, password)
        chan = client.get_transport().open_session()
        chan.exec_command(command)
        out_chunks: List[bytes] = []
        err_chunks: List[bytes] = []
        start = time.time()
        while True:
            moved = False
            if chan.recv_ready():
                d = chan.recv(4096)
                if d: out_chunks.append(d); moved = True
            if chan.recv_stderr_ready():
                d = chan.recv_stderr(4096)
                if d: err_chunks.append(d); moved = True
            if chan.exit_status_ready():
                # drain remaining
                while chan.recv_ready():
                    d = chan.recv(4096)
                    if d: out_chunks.append(d)
                break
            if not moved and time.time() - start > read_timeout:
                break
            time.sleep(0.05)
        rc = chan.recv_exit_status() if chan.exit_status_ready() else -1
        return rc, _b2s(b''.join(out_chunks)), _b2s(b''.join(err_chunks))
    finally:
        if client:
            try: client.close()
            except Exception: pass

def _b2s(b: bytes) -> str:
    try:
        return b.decode('utf-8', errors='ignore')
    except Exception:
        try:
            return b.decode('latin-1', errors='ignore')
        except Exception:
            return str(b)

def ssh_tail_once(host: str, username: str, password: str, log_path: str, lines: int = 200, read_timeout: int = 30) -> Tuple[int, str, str]:
    cwd = os.path.dirname(log_path)
    base = os.path.basename(log_path)
    inner = f"cd {shlex.quote(cwd)} && if [ -f {shlex.quote(base)} ]; then tail -n {int(lines)} {shlex.quote(base)}; else echo '로그 파일이 없습니다: {base}'; fi"
    command = f"bash -lc {shlex.quote(inner)}"
    client = None
    try:
        client = _connect_ssh_with_retry(host, username, password)
        chan = client.get_transport().open_session()
        chan.exec_command(command)
        stdout_chunks: List[bytes] = []
        stderr_chunks: List[bytes] = []
        start = time.time()
        BUFSIZE = 4096
        while True:
            moved = False
            if chan.recv_ready():
                data = chan.recv(BUFSIZE)
                if data:
                    stdout_chunks.append(data)
                    moved = True
            if chan.recv_stderr_ready():
                data = chan.recv_stderr(BUFSIZE)
                if data:
                    stderr_chunks.append(data)
                    moved = True
            if chan.exit_status_ready():
                break
            if not moved and (time.time() - start) > read_timeout:
                break
            time.sleep(0.05)
        rc = chan.recv_exit_status() if chan.exit_status_ready() else 124
        stdout = _b2s(b''.join(stdout_chunks))
        stderr = _b2s(b''.join(stderr_chunks))
        return rc, stdout, stderr
    finally:
        try:
            if client:
                client.close()
        except Exception:
            pass

# ===== Flask 앱 =====
app = Flask(__name__)
CORS(app)  # 모든 origin 허용 (프로덕션에선 origins= 제한 권장)
sock = Sock(app) if Sock is not None else None  # WebSocket (WAS 인터랙티브 터미널)


# ===== WAS 인터랙티브 터미널 (WebSocket) =====
# 프론트엔드 xterm.js 와 양방향 연결하여 WAS 서버에 SSH 대화형 셸을 제공합니다.
#   서버 → 클라이언트 : 터미널 출력(바이너리 프레임)
#   클라이언트 → 서버 : {"type":"data","data":"..."} 입력 / {"type":"resize","cols":C,"rows":R} 크기변경
if sock is not None:
    @sock.route('/api/was-term/<was>')
    def api_was_terminal(ws, was):  # type: ignore
        was = (was or '').strip().lower()
        if was not in ('was1', 'was2'):
            try: ws.send(b'\x1b[31m[error] unknown WAS name\x1b[0m\r\n')
            except Exception: pass
            return
        if paramiko is None:
            try: ws.send(b'\x1b[31m[error] paramiko not installed\x1b[0m\r\n')
            except Exception: pass
            return

        host = host_for_was(was)
        client = None
        chan = None
        stop = threading.Event()
        try:
            try: ws.send(f'\x1b[36m[연결 중] {SSH_USER}@{host} ...\x1b[0m\r\n'.encode('utf-8'))
            except Exception: pass

            client = _connect_ssh_with_retry(host, SSH_USER, password_for_was(was))
            chan = client.invoke_shell(term='xterm-256color', width=120, height=32)

            def pump_out():
                try:
                    while not stop.is_set():
                        if chan.recv_ready():
                            data = chan.recv(8192)
                            if not data:
                                break
                            ws.send(data)  # 바이너리 프레임으로 전송
                        elif chan.closed or chan.exit_status_ready():
                            break
                        else:
                            time.sleep(0.02)
                except Exception:
                    pass
                finally:
                    stop.set()
                    try: ws.close()   # 셸 종료 시 클라이언트 수신 블록 해제
                    except Exception: pass

            reader = threading.Thread(target=pump_out, daemon=True)
            reader.start()

            while not stop.is_set():
                msg = ws.receive()      # 클라이언트 종료 시 None
                if msg is None:
                    break
                obj = None
                if isinstance(msg, str) and msg[:1] == '{':
                    try: obj = json.loads(msg)
                    except Exception: obj = None
                if obj is not None:
                    if obj.get('type') == 'resize':
                        try:
                            chan.resize_pty(width=int(obj.get('cols', 120)),
                                            height=int(obj.get('rows', 32)))
                        except Exception:
                            pass
                    elif obj.get('type') == 'data':
                        chan.send(obj.get('data', ''))
                else:
                    chan.send(msg if isinstance(msg, str) else msg.decode('utf-8', 'ignore'))
        except Exception as e:
            try: ws.send(f'\r\n\x1b[31m[연결 오류] {e}\x1b[0m\r\n'.encode('utf-8'))
            except Exception: pass
        finally:
            stop.set()
            try:
                if chan: chan.close()
            except Exception: pass
            try:
                if client: client.close()
            except Exception: pass

# WAS 액션 맵
WAS_ACTIONS: Dict[str, Dict[str, str]] = {
    'was1-1': {
        'STOP':  '/sw/weblogic/domains/InnosDomain/stopInnosMS1.sh',
        'START': '/sw/weblogic/domains/InnosDomain/startInnosMS1.sh',
        'KILL':  '/sw/weblogic/domains/InnosDomain/killInnosMS1.sh',
        'LOG':   '/sw/weblogic/domains/InnosDomain/logMS1.sh',
    },
    'was1-2': {
        'STOP':  '/sw/weblogic/domains/InnosDomain/stopInnosMS2.sh',
        'START': '/sw/weblogic/domains/InnosDomain/startInnosMS2.sh',
        'KILL':  '/sw/weblogic/domains/InnosDomain/killInnosMS2.sh',
        'LOG':   '/sw/weblogic/domains/InnosDomain/logMS2.sh',
    },
    'was2-1': {
        'STOP':  '/sw/weblogic/domains/InnosDomain/stopInnosMS1.sh',
        'START': '/sw/weblogic/domains/InnosDomain/startInnosMS1.sh',
        'KILL':  '/sw/weblogic/domains/InnosDomain/killInnosMS1.sh',
        'LOG':   '/sw/weblogic/domains/InnosDomain/logMS1.sh',
    },
    'was2-2': {
        'STOP':  '/sw/weblogic/domains/InnosDomain/stopInnosMS2.sh',
        'START': '/sw/weblogic/domains/InnosDomain/startInnosMS2.sh',
        'KILL':  '/sw/weblogic/domains/InnosDomain/killInnosMS2.sh',
        'LOG':   '/sw/weblogic/domains/InnosDomain/logMS2.sh',
    },
}

# ===== 라우팅 =====
@app.get('/api/status')
def api_status() -> Response:
    force = request.args.get('force') == '1'
    data = get_was_status(force=force)
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

@app.get('/api/top-sql')
def api_top_sql() -> Response:
    force = request.args.get('force') == '1'
    data = get_db_top_sql(force=force)
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

@app.get('/api/oom')
def api_oom() -> Response:
    force = request.args.get('force') == '1'
    data = get_oom_status(force=force)
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

@app.get('/api/apache-health')
def api_apache_health() -> Response:
    force = request.args.get('force') == '1'
    data = get_apache_status(force=force)
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

@app.get('/api/sql-detail')
def api_sql_detail() -> Response:
    sql_id = (request.args.get('sql_id') or '').strip()
    if not sql_id:
        return Response(
            json.dumps({'error': 'sql_id가 필요합니다.'}, ensure_ascii=False),
            mimetype='application/json; charset=utf-8'
        )
    data = get_sql_detail(sql_id)
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

@app.get('/api/was-actions')
def api_was_actions() -> Response:
    return Response(json.dumps(WAS_ACTIONS, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# STOP/START/KILL — SSE 스트리밍
@app.get('/api/ssh/stream')
def api_ssh_stream() -> Response:
    was = (request.args.get('was') or '').strip()
    action = (request.args.get('action') or '').strip().upper()
    if not was or not action:
        abort(400, 'was, action 파라미터가 필요합니다.')
    if was not in WAS_ACTIONS:
        abort(400, '허용되지 않는 WAS 이름입니다.')
    if action not in ('STOP', 'START', 'KILL'):
        abort(400, 'SSE 지원은 STOP/START/KILL 만 허용합니다.')
    cmd = WAS_ACTIONS[was][action]
    host = host_for_was(was)
    client_ip = _get_client_ip()   # 요청 컨텍스트에서 IP 캡처

    def event_stream():
        if paramiko is None:
            yield "data: paramiko 미설치\n\n"; return
        t0 = time.time()
        action_id = _save_action_start(was, action, client_ip)
        action_meta = {'exit_code': -1, 'result': 'error'}
        client = None
        try:
            client = _connect_ssh_with_retry(host, SSH_USER, password_for_was(was))
            chan = client.get_transport().open_session()
            remote_cmd = _build_exec_inner(cmd, None)
            chan.exec_command(remote_cmd)
            BUFSIZE = 1024
            pending = b""
            while True:
                moved = False
                if chan.recv_ready():
                    data = chan.recv(BUFSIZE)
                    if not data: break
                    pending += data; moved = True
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        s = _b2s(line)
                        yield f"data: {s}\n\n"
                if chan.recv_stderr_ready():
                    err = chan.recv_stderr(BUFSIZE)
                    if err:
                        s = _b2s(err)
                        yield f"data: [stderr] {s}\n\n"; moved = True
                if chan.exit_status_ready():
                    if pending:
                        s = _b2s(pending)
                        yield f"data: {s}\n\n"
                    rc = chan.recv_exit_status()
                    action_meta['exit_code'] = rc
                    action_meta['result'] = 'success' if rc == 0 else 'failed'
                    yield f"data: \n[exit] 코드={rc}\n\n"
                    break
                if not moved:
                    time.sleep(0.05)
        except Exception as e:
            yield f"data: [에러] {e}\n\n"
        finally:
            _save_action_result(action_id, action_meta['result'], action_meta['exit_code'], time.time() - t0)
            try:
                if client: client.close()
            except Exception:
                pass

    headers = {
        'Content-Type': 'text/event-stream; charset=utf-8',
        'Cache-Control': 'no-cache',
        'X-Accel-Buffering': 'no'
    }
    return Response(event_stream(), headers=headers)

# LOG — 실시간 SSE 스트림 (tail -n N -F)
@app.get('/api/ssh/logstream')
def api_ssh_logstream() -> Response:
    was = (request.args.get('was') or '').strip()
    lines = int(request.args.get('lines') or '200')
    if not was:
        abort(400, 'was 파라미터가 필요합니다.')
    log_path = get_log_path_for_was(was)
    if not log_path:
        abort(400, '로그 경로를 찾을 수 없습니다.')
    host = host_for_was(was)

    def event_stream():
        if paramiko is None:
            yield "data: paramiko 미설치\n\n"; return
        client = None
        try:
            client = _connect_ssh_with_retry(host, SSH_USER, password_for_was(was))
            chan = client.get_transport().open_session()
            cwd = os.path.dirname(log_path)
            base = os.path.basename(log_path)
            inner = f"cd {shlex.quote(cwd)} && if [ -f {shlex.quote(base)} ]; then tail -n {int(lines)} -F {shlex.quote(base)}; else echo '로그 파일이 없습니다: {base}'; fi"
            remote_cmd = f"bash -lc {shlex.quote(inner)}"
            chan.exec_command(remote_cmd)

            BUFSIZE = 1024
            pending = b""
            yield f"data: [LOG STREAM] host={host} file={log_path}\n\n"
            while True:
                moved = False
                if chan.recv_ready():
                    data = chan.recv(BUFSIZE)
                    if not data: break
                    pending += data; moved = True
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        s = _b2s(line)
                        yield f"data: {s}\n\n"
                if chan.recv_stderr_ready():
                    err = chan.recv_stderr(BUFSIZE)
                    if err:
                        s = _b2s(err)
                        yield f"data: [stderr] {s}\n\n"; moved = True
                if chan.exit_status_ready():
                    if pending:
                        s = _b2s(pending)
                        yield f"data: {s}\n\n"
                    rc = chan.recv_exit_status()
                    yield f"data: \n[exit] 코드={rc}\n\n"
                    break
                if not moved:
                    time.sleep(0.05)
        except Exception as e:
            yield f"data: [에러] {e}\n\n"
        finally:
            try:
                if client: client.close()
            except Exception:
                pass

    headers = {
        'Content-Type': 'text/event-stream; charset=utf-8',
        'Cache-Control': 'no-cache',
        'X-Accel-Buffering': 'no'
    }
    return Response(event_stream(), headers=headers)

# 로그 뷰어 — 단발 tail -n N
@app.get('/api/ssh/logview')
def api_ssh_logview() -> Response:
    was = (request.args.get('was') or '').strip()
    lines = int(request.args.get('lines') or '200')
    if not was:
        abort(400, 'was 파라미터가 필요합니다.')
    log_path = get_log_path_for_was(was)
    if not log_path:
        abort(400, '로그 경로를 찾을 수 없습니다.')
    host = host_for_was(was)
    try:
        rc, stdout, stderr = ssh_tail_once(host, SSH_USER, password_for_was(was), log_path, lines=lines, read_timeout=30)
        data = {'host': host, 'path': log_path, 'lines': lines, 'exit': rc, 'stdout': stdout, 'stderr': stderr}
    except Exception as e:
        data = {'host': host, 'path': log_path, 'lines': lines, 'exit': -1, 'stdout': '', 'stderr': str(e)}
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# ===== 이력 =====
@app.get('/api/history')
def api_history() -> Response:
    limit    = min(int(request.args.get('limit', '100')), 500)
    was_filt = (request.args.get('was') or '').strip()
    from_dt  = (request.args.get('from') or '').strip()
    to_dt    = (request.args.get('to') or '').strip()
    try:
        conn = _db()
        wq = 'SELECT ts,was,status,http_code,error FROM was_events WHERE 1=1'
        wp: list = []
        if was_filt: wq += ' AND was=?';  wp.append(was_filt)
        if from_dt:  wq += ' AND ts>=?';  wp.append(from_dt)
        if to_dt:    wq += ' AND ts<=?';  wp.append(to_dt + 'T99:99:99')
        wq += ' ORDER BY id DESC LIMIT ?'; wp.append(limit)
        oq = 'SELECT ts,was,line FROM oom_events WHERE 1=1'
        op: list = []
        if was_filt: oq += ' AND was=?';  op.append(was_filt)
        if from_dt:  oq += ' AND ts>=?';  op.append(from_dt)
        if to_dt:    oq += ' AND ts<=?';  op.append(to_dt + 'T99:99:99')
        oq += ' ORDER BY id DESC LIMIT ?'; op.append(limit)
        was_rows = conn.execute(wq, wp).fetchall()
        oom_rows = conn.execute(oq, op).fetchall()
        conn.close()
        data = {'was': [dict(r) for r in was_rows], 'oom': [dict(r) for r in oom_rows]}
    except Exception as e:
        data = {'was': [], 'oom': [], 'error': str(e)}
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# ===== 시스템 리소스 =====
@app.get('/api/system-resources')
def api_system_resources() -> Response:
    was = (request.args.get('was') or 'was1-1').strip()
    try:
        host = host_for_was(was)
    except Exception as e:
        return Response(json.dumps({'error': str(e)}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    inner = (
        "L=$(cat /proc/loadavg | awk '{print $1\"|\"$2\"|\"$3}');"
        "M=$(free -m | awk 'NR==2{printf \"%d|%d\",$3,$2}');"
        "D=$(df / | tail -1 | awk '{print $3\"|\"$2\"|\"$5}');"
        "echo \"$L#$M#$D\""
    )
    try:
        _, stdout, _ = ssh_run(host, SSH_USER, password_for_was(was), f"bash -lc {shlex.quote(inner)}", read_timeout=10)
        parts = stdout.strip().split('#')
        def sp(lst, idx, default=0):
            try: return lst[idx]
            except: return str(default)
        def fv(lst, idx, default=0.0):
            try: return float(lst[idx])
            except: return default
        def iv(lst, idx, default=0):
            try: return int(lst[idx])
            except: return default
        lp = sp(parts,0,'').split('|')
        mp = sp(parts,1,'').split('|')
        dp = sp(parts,2,'').split('|')
        used_mb  = iv(mp,0); total_mb = iv(mp,1)
        data = {
            'was': was, 'host': host,
            'load': {'1min': fv(lp,0), '5min': fv(lp,1), '15min': fv(lp,2)},
            'memory': {
                'used_mb': used_mb, 'total_mb': total_mb,
                'percent': round(used_mb * 100 / max(total_mb, 1), 1),
            },
            'disk': {'used_kb': iv(dp,0), 'total_kb': iv(dp,1), 'percent': sp(dp,2,'')},
            'checked': now_iso(),
        }
    except Exception as e:
        data = {'was': was, 'host': host, 'error': str(e), 'checked': now_iso()}
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# ===== Oracle 세션/Lock =====
_SESSIONS_SQL = (
    "SELECT * FROM ("
    "  SELECT sid, serial# AS serial_num, NVL(username,'(SYS)') username,"
    "         status, NVL(machine,'-') machine, NVL(program,'-') program,"
    "         ROUND(last_call_et/60,1) idle_min, event, wait_class"
    "  FROM v$session WHERE type='USER' ORDER BY last_call_et DESC"
    ") WHERE ROWNUM <= 30"
)
_LOCK_SQL = (
    "SELECT sid, NVL(username,'(SYS)') username,"
    "       status, event, wait_class, ROUND(last_call_et,0) wait_sec"
    "  FROM v$session"
    " WHERE type='USER' AND wait_class NOT IN ('Idle','Other') AND wait_class IS NOT NULL"
    " ORDER BY last_call_et DESC"
)

def _save_lock_events(waiting: List[Dict[str, Any]]) -> None:
    """대기/Lock 세션을 lock_events 테이블에 저장"""
    if not waiting:
        return
    try:
        conn = _db()
        ts = now_iso()
        for s in waiting:
            conn.execute(
                'INSERT INTO lock_events (ts,sid,username,event,wait_class,wait_sec,blocking_session,machine) VALUES (?,?,?,?,?,?,?,?)',
                (ts, s.get('sid'), s.get('username',''), s.get('event',''),
                 s.get('wait_class',''), s.get('wait_sec'), s.get('blocking_session'), s.get('machine',''))
            )
        conn.commit()
        conn.close()
    except Exception:
        pass


@app.get('/api/oracle-sessions')
def api_oracle_sessions() -> Response:
    if oracledb is None:
        return Response(json.dumps({'error': 'python-oracledb 미설치'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        dsn = oracledb.makedsn(DB_HOST, DB_PORT, sid=DB_SID)
        conn = oracledb.connect(user=DB_USER, password=DB_PASS, dsn=dsn)
        try:
            def _qry(sql):
                cur = conn.cursor(); cur.execute(sql)
                cols = [d[0].lower() for d in cur.description]
                rows = [dict(zip(cols, row)) for row in cur.fetchall()]
                cur.close(); return rows
            sessions = _qry(_SESSIONS_SQL)
            waiting  = _qry(_LOCK_SQL)
            if waiting:
                _save_lock_events(waiting)
            data = {
                'sessions': sessions, 'waiting': waiting,
                'total_active': len(sessions), 'total_waiting': len(waiting),
                'updated': now_iso(), 'mode': ORACLE_MODE,
            }
        finally:
            conn.close()
    except Exception as e:
        data = {'sessions':[],'waiting':[],'total_active':0,'total_waiting':0,
                'updated':now_iso(),'mode':ORACLE_MODE,'error':str(e)}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')

# ===== Oracle 세션 상세 (SID 클릭) =====
_SESSION_DETAIL_SQL = """
SELECT s.sid, s.serial#        AS serial_num,
       NVL(s.username,'(SYS)') AS username,
       s.status, s.state,
       NVL(s.machine,'-')      AS machine,
       NVL(s.program,'-')      AS program,
       NVL(s.module,'-')       AS module,
       NVL(s.action,'-')       AS action,
       s.event,  s.wait_class,
       ROUND(s.last_call_et,1) AS last_call_et,
       TO_CHAR(s.logon_time,'YYYY-MM-DD HH24:MI:SS') AS logon_time,
       s.sql_id, s.sql_child_number,
       s.prev_sql_id,
       s.blocking_session,
       s.blocking_session_status,
       NVL(s.client_info,'-')  AS client_info
  FROM v$session s
 WHERE s.sid = :sid AND s.type = 'USER'
"""

_SQL_TEXT_SQL = """
SELECT sql_fulltext, executions,
       ROUND(elapsed_time/1000000,2) AS elapsed_sec,
       ROUND(elapsed_time/1000000/DECODE(executions,0,1,executions),4) AS avg_elapsed_sec,
       buffer_gets, disk_reads, rows_processed,
       plan_hash_value
  FROM v$sql
 WHERE sql_id = :sql_id AND child_number = :child_num
   AND ROWNUM = 1
"""

_SQL_PLAN_SQL = """
SELECT id, parent_id, depth, operation, options,
       object_owner, object_name, object_type,
       cost, cardinality AS est_rows,
       bytes, cpu_cost, io_cost,
       partition_start, partition_stop,
       other_tag, remarks
  FROM v$sql_plan
 WHERE sql_id = :sql_id AND plan_hash_value = :phv
 ORDER BY id
"""

@app.get('/api/oracle-session-detail')
def api_oracle_session_detail() -> Response:
    if oracledb is None:
        return Response(json.dumps({'error': 'python-oracledb 미설치'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    sid = request.args.get('sid', '').strip()
    if not sid.isdigit():
        return Response(json.dumps({'error': '유효하지 않은 SID'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        dsn  = oracledb.makedsn(DB_HOST, DB_PORT, sid=DB_SID)
        conn = oracledb.connect(user=DB_USER, password=DB_PASS, dsn=dsn)
        try:
            def _one(sql, **kw):
                cur = conn.cursor()
                cur.execute(sql, kw)
                cols = [d[0].lower() for d in cur.description]
                row  = cur.fetchone()
                cur.close()
                return dict(zip(cols, row)) if row else {}

            def _all(sql, **kw):
                cur = conn.cursor()
                cur.execute(sql, kw)
                cols = [d[0].lower() for d in cur.description]
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
                cur.close()
                return rows

            sess = _one(_SESSION_DETAIL_SQL, sid=int(sid))
            if not sess:
                data = {'error': f'SID {sid} 세션을 찾을 수 없음 (이미 종료되었을 수 있음)'}
            else:
                sql_id     = sess.get('sql_id') or ''
                child_num  = sess.get('sql_child_number') or 0
                prev_sql_id = sess.get('prev_sql_id') or ''

                sql_info  = {}
                plan_rows = []
                prev_info = {}

                if sql_id:
                    sql_info  = _one(_SQL_TEXT_SQL, sql_id=sql_id, child_num=child_num)
                    phv       = sql_info.get('plan_hash_value') or 0
                    if phv:
                        plan_rows = _all(_SQL_PLAN_SQL, sql_id=sql_id, phv=phv)

                if prev_sql_id and prev_sql_id != sql_id:
                    try:
                        prev_info = _one(_SQL_TEXT_SQL, sql_id=prev_sql_id, child_num=0)
                    except Exception:
                        pass

                # LOB → str
                ft = sql_info.get('sql_fulltext')
                if ft is not None and not isinstance(ft, str):
                    try: sql_info['sql_fulltext'] = ft.read()
                    except Exception: sql_info['sql_fulltext'] = str(ft)

                ft2 = prev_info.get('sql_fulltext')
                if ft2 is not None and not isinstance(ft2, str):
                    try: prev_info['sql_fulltext'] = ft2.read()
                    except Exception: prev_info['sql_fulltext'] = str(ft2)

                # 실행계획 텍스트 변환
                def _fmt_plan(rows):
                    lines = ['Id  | Operation                           | Object                | Cost    | Rows']
                    lines.append('-' * 90)
                    for r in rows:
                        indent  = '  ' * (r.get('depth') or 0)
                        op      = (indent + (r.get('operation') or '') + ' ' + (r.get('options') or '')).strip()
                        obj     = ((r.get('object_owner') or '') + '.' + (r.get('object_name') or '')).strip('.')
                        cost    = str(r.get('cost') or '')
                        est     = str(r.get('est_rows') or '')
                        id_str  = str(r.get('id') or '').rjust(3)
                        lines.append(f"{id_str} | {op:<35} | {obj:<21} | {cost:<7} | {est}")
                    return '\n'.join(lines)

                data = {
                    'sid':       sid,
                    'session':   sess,
                    'sql':       sql_info,
                    'prev_sql':  prev_info,
                    'plan_text': _fmt_plan(plan_rows) if plan_rows else '',
                    'plan_rows': plan_rows,
                    'checked':   now_iso(),
                }
        finally:
            conn.close()
    except Exception as e:
        data = {'error': str(e)}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')

# ===== DB HotBackup 모니터링 =====
def _prd_ssh_run(command: str, timeout: int = 30) -> Tuple[int, str, str]:
    """PRD DB 서버(HP-UX)에 SSH 명령 실행"""
    if not PRD_DB_HOST:
        raise ValueError('PRD_DB_HOST 미설정')
    client = None
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            PRD_DB_HOST, port=PRD_SSH_PORT,
            username=PRD_DB_USER, password=PRD_DB_PASSWORD,
            timeout=15, banner_timeout=20, auth_timeout=20,
            look_for_keys=False, allow_agent=False,
        )
        chan = client.get_transport().open_session()
        chan.exec_command(command)
        out, err = [], []
        start = time.time()
        while True:
            if chan.recv_ready():
                d = chan.recv(4096)
                if d: out.append(d)
            if chan.recv_stderr_ready():
                d = chan.recv_stderr(4096)
                if d: err.append(d)
            if chan.exit_status_ready():
                while chan.recv_ready():
                    out.append(chan.recv(4096))
                while chan.recv_stderr_ready():
                    err.append(chan.recv_stderr(4096))
                break
            if time.time() - start > timeout:
                break
            time.sleep(0.05)
        rc = chan.recv_exit_status()
        return rc, b''.join(out).decode('utf-8', errors='replace'), b''.join(err).decode('utf-8', errors='replace')
    finally:
        if client:
            try: client.close()
            except Exception: pass


def _hc_server_config(key: str) -> Optional[Dict[str, Any]]:
    """HotBackup Check 서버 설정 반환"""
    servers: Dict[str, Dict[str, Any]] = {
        'db':  {'key': 'db',  'label': 'DB',    'host': PRD_DB_HOST,  'user': PRD_DB_USER,  'password': PRD_DB_PASSWORD,  'port': PRD_SSH_PORT,  'base': HOTBACKUP_BASE},
        'wms': {'key': 'wms', 'label': 'WMS',   'host': WMS_DB_HOST,  'user': WMS_DB_USER,  'password': WMS_DB_PASSWORD,  'port': WMS_SSH_PORT,  'base': WMS_HOTBACKUP_BASE},
        'gw':  {'key': 'gw',  'label': 'GW',    'host': GW_DB_HOST,   'user': GW_DB_USER,   'password': GW_DB_PASSWORD,   'port': GW_SSH_PORT,   'base': GW_HOTBACKUP_BASE},
        'msg': {'key': 'msg', 'label': '메신저', 'host': MSG_DB_HOST,  'user': MSG_DB_USER,  'password': MSG_DB_PASSWORD,  'port': MSG_SSH_PORT,  'base': MSG_HOTBACKUP_BASE},
    }
    return servers.get(key)


def _hc_ssh_run(cfg: Dict[str, Any], command: str, timeout: int = 30) -> Tuple[int, str, str]:
    """HotBackup Check 범용 SSH 명령 실행"""
    host = cfg['host']
    if not host:
        raise ValueError(f"{cfg.get('label','서버')} 호스트 미설정 (.env 확인)")
    if paramiko is None:
        raise RuntimeError('paramiko 미설치')
    client = None
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            host, port=cfg.get('port', 22),
            username=cfg['user'], password=cfg['password'],
            timeout=15, banner_timeout=20, auth_timeout=20,
            look_for_keys=False, allow_agent=False,
        )
        chan = client.get_transport().open_session()
        chan.exec_command(command)
        out, err = [], []
        start = time.time()
        while True:
            if chan.recv_ready():
                d = chan.recv(4096)
                if d: out.append(d)
            if chan.recv_stderr_ready():
                d = chan.recv_stderr(4096)
                if d: err.append(d)
            if chan.exit_status_ready():
                while chan.recv_ready():
                    out.append(chan.recv(4096))
                while chan.recv_stderr_ready():
                    err.append(chan.recv_stderr(4096))
                break
            if time.time() - start > timeout:
                break
            time.sleep(0.05)
        rc = chan.recv_exit_status()
        return rc, b''.join(out).decode('utf-8', errors='replace'), b''.join(err).decode('utf-8', errors='replace')
    finally:
        if client:
            try: client.close()
            except Exception: pass


def _hc_parse_folders(stdout: str) -> Tuple[List[Dict[str, Any]], str]:
    """du + ls -la 출력 파싱 → (folders, total_gb)"""
    lines = stdout.strip().splitlines()
    folders: List[Dict[str, Any]] = []
    total_gb = '-'
    section = 'du'
    folder_mtimes: Dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if line == '__TOTAL__':
            section = 'total'
            continue
        if line == '__LS__':
            section = 'ls'
            continue
        if section == 'du':
            parts = line.split(None, 1)
            if len(parts) == 2:
                try:
                    size_kb = int(parts[0])
                    size_gb = round(size_kb / 1024 / 1024, 3)
                    name = parts[1].strip().rstrip('/')
                    folders.append({'name': name, 'size_gb': size_gb, 'size_kb': size_kb})
                except ValueError:
                    pass
        elif section == 'total':
            total_gb = line + ' GB'
            section = 'done'
        elif section == 'ls':
            parts = line.split()
            if len(parts) < 8 or not re.match(r'^[dlcbps-]', parts[0]):
                continue
            name = parts[-1]
            if name in ('.', '..'):
                continue
            try:
                mtime_str = f"{parts[-4]} {int(parts[-3]):02d} {parts[-2]}"
                folder_mtimes[name] = mtime_str
            except (ValueError, IndexError):
                pass
    for f in folders:
        f['mtime_str'] = folder_mtimes.get(f['name'], '')
    return folders, total_gb


def _hc_parse_tree(stdout: str, limit: int = 1000) -> Dict[str, Any]:
    """find -ls 출력 파싱 → entries + duration 계산"""
    entries: List[Dict[str, str]] = []
    datetimes: List[datetime] = []
    for raw_line in stdout.splitlines():
        parts = raw_line.split()
        if len(parts) < 11:
            continue
        fpath   = parts[-1].strip()
        month_s = parts[-4]
        day_s   = parts[-3]
        time_s  = parts[-2]
        try:
            mtime_str = f"{month_s} {int(day_s):02d} {time_s}"
        except ValueError:
            mtime_str = f"{month_s} {day_s} {time_s}"
        entries.append({'path': fpath, 'mtime_str': mtime_str})
        dt = _parse_hpux_mtime(month_s, day_s, time_s)
        if dt:
            datetimes.append(dt)
    entries.sort(key=lambda e: e['path'])
    entries = entries[:limit]
    duration_str = ''
    min_mtime_str = ''
    max_mtime_str = ''
    if len(datetimes) >= 2:
        min_dt = min(datetimes)
        max_dt = max(datetimes)
        delta  = int((max_dt - min_dt).total_seconds())
        h, rem = divmod(delta, 3600)
        m, s   = divmod(rem, 60)
        duration_str  = f"{h}시간 {m}분 {s}초"
        min_mtime_str = min_dt.strftime('%m/%d %H:%M')
        max_mtime_str = max_dt.strftime('%m/%d %H:%M')
    return {
        'entries':       entries,
        'duration_str':  duration_str,
        'min_mtime_str': min_mtime_str,
        'max_mtime_str': max_mtime_str,
    }


# ─── HotBackup Check (다중 서버) ───────────────────────────────────────────

@app.get('/api/hotbackup-check/servers')
def api_hc_servers() -> Response:
    """설정된 HotBackup 서버 목록"""
    result = []
    for key in ('db', 'wms', 'gw', 'msg'):
        cfg = _hc_server_config(key)
        if cfg and cfg['host']:
            result.append({'key': cfg['key'], 'label': cfg['label'],
                           'host': cfg['host'], 'base': cfg['base']})
    return Response(json.dumps(result, ensure_ascii=False), mimetype='application/json; charset=utf-8')


@app.get('/api/hotbackup-check')
def api_hotbackup_check() -> Response:
    """HotBackup 폴더 목록 + 사이즈 + 수정시간 (다중 서버)"""
    server_key = (request.args.get('server') or 'db').strip()
    cfg = _hc_server_config(server_key)
    if not cfg:
        return Response(json.dumps({'error': f'알 수 없는 서버: {server_key}'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        base = cfg['base']
        cmd = (
            f"cd {shlex.quote(base)} 2>&1 && "
            f"du -sk * 2>/dev/null && "
            f"printf '\\n__TOTAL__\\n' && "
            f"du -sk . 2>/dev/null | awk '{{printf \"%.3f\\n\", $1/1024/1024}}' && "
            f"printf '\\n__LS__\\n' && "
            f"ls -la 2>/dev/null"
        )
        _, stdout, _ = _hc_ssh_run(cfg, cmd)
        folders, total_gb = _hc_parse_folders(stdout)
        data = {
            'server':   cfg['key'],
            'label':    cfg['label'],
            'host':     cfg['host'],
            'base':     base,
            'folders':  sorted(folders, key=lambda x: x['name'], reverse=True),
            'total_gb': total_gb,
            'checked':  now_iso(),
        }
    except Exception as e:
        data = {'error': str(e), 'folders': [], 'total_gb': '-', 'server': server_key}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')


@app.get('/api/hotbackup-check/tree')
def api_hotbackup_check_tree() -> Response:
    """특정 폴더 파일 트리 + 타임스탬프 + 소요시간 (다중 서버)"""
    server_key = (request.args.get('server') or 'db').strip()
    cfg = _hc_server_config(server_key)
    if not cfg:
        return Response(json.dumps({'error': f'알 수 없는 서버: {server_key}'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    folder = (request.args.get('folder') or '').strip()
    if not folder or not re.match(r'^[\w.\-]+$', folder):
        return Response(json.dumps({'error': '유효하지 않은 폴더명'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        path = f"{cfg['base']}/{folder}"
        cmd  = f"find {shlex.quote(path)} -ls 2>/dev/null | head -2000"
        _, stdout, _ = _hc_ssh_run(cfg, cmd)
        tree_data = _hc_parse_tree(stdout)
        data = {
            'server':   cfg['key'],
            'folder':   folder,
            'base_path': path,
            'checked':  now_iso(),
            **tree_data,
        }
    except Exception as e:
        data = {'error': str(e), 'entries': []}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')


@app.get('/api/db-hotbackup')
def api_db_hotbackup() -> Response:
    """HotBackup 디렉토리 폴더 목록 + 각 사이즈 + 전체 사이즈"""
    if not PRD_DB_HOST:
        return Response(json.dumps({'error': 'PRD_DB_HOST 미설정 (.env 확인)'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    if paramiko is None:
        return Response(json.dumps({'error': 'paramiko 미설치'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        # HP-UX 호환: du -sk * 개별 크기, du -sk . 전체, ls -la 수정시간
        cmd = (
            f"cd {shlex.quote(HOTBACKUP_BASE)} 2>&1 && "
            f"du -sk * 2>/dev/null && "
            f"printf '\\n__TOTAL__\\n' && "
            f"du -sk . 2>/dev/null | awk '{{printf \"%.3f\\n\", $1/1024/1024}}' && "
            f"printf '\\n__LS__\\n' && "
            f"ls -la 2>/dev/null"
        )
        _, stdout, stderr = _prd_ssh_run(cmd)
        lines = stdout.strip().splitlines()

        folders: List[Dict[str, Any]] = []
        total_gb = '-'
        section = 'du'
        folder_mtimes: Dict[str, str] = {}
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if line == '__TOTAL__':
                section = 'total'
                continue
            if line == '__LS__':
                section = 'ls'
                continue
            if section == 'du':
                # du 출력: "<KB>\t<name>"
                parts = line.split(None, 1)
                if len(parts) == 2:
                    try:
                        size_kb = int(parts[0])
                        size_gb = round(size_kb / 1024 / 1024, 3)
                        name = parts[1].strip().rstrip('/')
                        folders.append({'name': name, 'size_gb': size_gb, 'size_kb': size_kb})
                    except ValueError:
                        pass
            elif section == 'total':
                total_gb = line + ' GB'
                section = 'done'
            elif section == 'ls':
                # ls -la: drwxr-xr-x 2 root sys 512 Mar  4 10:30 name
                parts = line.split()
                if len(parts) < 8 or not re.match(r'^[dlcbps-]', parts[0]):
                    continue
                name = parts[-1]
                if name in ('.', '..'):
                    continue
                # parts[-4]=month, parts[-3]=day, parts[-2]=time/year
                try:
                    mtime_str = f"{parts[-4]} {int(parts[-3]):02d} {parts[-2]}"
                    folder_mtimes[name] = mtime_str
                except (ValueError, IndexError):
                    pass
        for f in folders:
            f['mtime_str'] = folder_mtimes.get(f['name'], '')

        data = {
            'host': PRD_DB_HOST,
            'base': HOTBACKUP_BASE,
            'folders': sorted(folders, key=lambda x: x['name'], reverse=True),
            'total_gb': total_gb,
            'checked': now_iso(),
        }
    except Exception as e:
        data = {'error': str(e), 'folders': [], 'total_gb': '-'}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')

def _parse_hpux_mtime(month: str, day: str, time_or_year: str) -> Optional[datetime]:
    """HP-UX find -ls / ls -l 날짜 파싱.
    최근 파일: 'Mar', '4', '10:30' → datetime (현재 연도)
    오래된 파일: 'Jan', '5', '2025' → datetime (명시 연도)
    """
    try:
        day_int = int(day)
        month_num = datetime.strptime(month[:3], '%b').month
        if ':' in time_or_year:
            h, m = time_or_year.split(':')
            return datetime(datetime.now().year, month_num, day_int, int(h), int(m))
        else:
            return datetime(int(time_or_year), month_num, day_int)
    except Exception:
        return None


@app.get('/api/db-hotbackup/tree')
def api_db_hotbackup_tree() -> Response:
    """특정 폴더의 파일/디렉토리 트리 구조 (find -ls 출력 + 타임스탬프 + 소요시간)"""
    if not PRD_DB_HOST:
        return Response(json.dumps({'error': 'PRD_DB_HOST 미설정'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    if paramiko is None:
        return Response(json.dumps({'error': 'paramiko 미설치'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    folder = (request.args.get('folder') or '').strip()
    # 경로 탐색 방지: 알파벳·숫자·대시·점·밑줄만 허용
    if not folder or not re.match(r'^[\w.\-]+$', folder):
        return Response(json.dumps({'error': '유효하지 않은 폴더명'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        path = f"{HOTBACKUP_BASE}/{folder}"
        # HP-UX POSIX find -ls: inode blocks perms links user group size month day time/year path
        cmd = f"find {shlex.quote(path)} -ls 2>/dev/null | head -2000"
        _, stdout, _ = _prd_ssh_run(cmd)

        entries: List[Dict[str, str]] = []
        datetimes: List[datetime] = []
        for raw_line in stdout.splitlines():
            parts = raw_line.split()
            # 최소 11개 필드: inode blocks perms links user group size month day time/year path
            if len(parts) < 11:
                continue
            fpath    = parts[-1].strip()
            month_s  = parts[-4]
            day_s    = parts[-3]
            time_s   = parts[-2]
            try:
                mtime_str = f"{month_s} {int(day_s):02d} {time_s}"
            except ValueError:
                mtime_str = f"{month_s} {day_s} {time_s}"
            entries.append({'path': fpath, 'mtime_str': mtime_str})
            dt = _parse_hpux_mtime(month_s, day_s, time_s)
            if dt:
                datetimes.append(dt)

        # path 기준 정렬 후 1000개 제한
        entries.sort(key=lambda e: e['path'])
        entries = entries[:1000]

        # 최초/최후 수정시간 차이 계산
        duration_str = ''
        min_mtime_str = ''
        max_mtime_str = ''
        if len(datetimes) >= 2:
            min_dt = min(datetimes)
            max_dt = max(datetimes)
            delta  = int((max_dt - min_dt).total_seconds())
            h, rem = divmod(delta, 3600)
            m, s   = divmod(rem, 60)
            duration_str  = f"{h}시간 {m}분 {s}초"
            min_mtime_str = min_dt.strftime('%m/%d %H:%M')
            max_mtime_str = max_dt.strftime('%m/%d %H:%M')

        data = {
            'folder':        folder,
            'base_path':     path,
            'entries':       entries,
            'min_mtime_str': min_mtime_str,
            'max_mtime_str': max_mtime_str,
            'duration_str':  duration_str,
            'checked':       now_iso(),
        }
    except Exception as e:
        data = {'error': str(e), 'entries': []}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')

# ===== 로그 오류 분석 =====
_LOG_PATTERNS: Dict[str, List[str]] = {
    'oom':       ['OutOfMemoryError', 'Java heap space', 'GC overhead limit exceeded'],
    'exception': ['Exception', 'Caused by:'],
    'error':     ['ERROR', 'SEVERE', 'FATAL'],
    'warning':   ['WARNING', 'WARN'],
    'ora':       ['ORA-'],
}

# ─── 프로세스 모니터링 ──────────────────────────────────────────────────────

@app.get('/api/process-status')
def api_process_status() -> Response:
    """WAS 서버 Java/Weblogic 프로세스 상태 (ps aux)"""
    was = (request.args.get('was') or 'was1-1').strip()
    try:
        host = host_for_was(was)
    except Exception as e:
        return Response(json.dumps({'error': str(e)}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        cmd = "ps aux | grep -E '[Jj]ava|[Ww]eblogic' | grep -v grep"
        rc, stdout, _ = ssh_run(host, SSH_USER, password_for_was(was), cmd, read_timeout=15)
        processes = []
        for line in stdout.strip().splitlines():
            if not line.strip():
                continue
            parts = line.split(None, 10)
            if len(parts) < 11:
                continue
            try:
                vsz_mb = round(int(parts[4]) / 1024)
                rss_mb = round(int(parts[5]) / 1024)
            except ValueError:
                vsz_mb, rss_mb = 0, 0
            processes.append({
                'user': parts[0], 'pid': parts[1],
                'cpu': parts[2], 'mem': parts[3],
                'vsz_mb': vsz_mb, 'rss_mb': rss_mb,
                'stat': parts[7], 'start': parts[8], 'time': parts[9],
                'command': parts[10][:120],
            })
        data = {'processes': processes, 'was': was, 'host': host, 'checked': now_iso()}
    except Exception as e:
        data = {'error': str(e), 'processes': []}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')


# ─── HotBackup 전체 요약 ────────────────────────────────────────────────────

@app.get('/api/hotbackup-check/summary')
def api_hotbackup_check_summary() -> Response:
    """모든 HotBackup 서버 요약 (병렬 SSH)"""
    keys = [k for k in ('db', 'wms', 'gw', 'msg')
            if _hc_server_config(k) and _hc_server_config(k)['host']]  # type: ignore

    def _fetch_one(key: str) -> Dict[str, Any]:
        cfg = _hc_server_config(key)
        assert cfg is not None
        try:
            base = cfg['base']
            cmd = (
                f"cd {shlex.quote(base)} 2>&1 && "
                f"printf '__GB__' && du -sk . 2>/dev/null | awk '{{printf \"%.2f\",$1/1024/1024}}' && "
                f"printf '__CNT__' && ls -1 2>/dev/null | wc -l && "
                f"printf '__LATEST__' && ls -1 2>/dev/null | sort | tail -1"
            )
            _, stdout, _ = _hc_ssh_run(cfg, cmd, timeout=20)
            def _between(s: str, a: str, b: str) -> str:
                try: return s.split(a, 1)[1].split(b, 1)[0].strip()
                except Exception: return '-'
            total_gb  = _between(stdout, '__GB__', '__CNT__') + ' GB'
            folder_cnt = _between(stdout, '__CNT__', '__LATEST__')
            latest    = _between(stdout, '__LATEST__', '\x00') or stdout.rsplit('\n', 1)[-1].strip()
            return {'key': key, 'label': cfg['label'], 'host': cfg['host'], 'base': base,
                    'total_gb': total_gb, 'folder_count': folder_cnt.strip(), 'latest': latest, 'status': 'ok'}
        except Exception as e:
            return {'key': key, 'label': cfg.get('label', key), 'host': cfg.get('host', ''),  # type: ignore
                    'base': cfg.get('base', ''), 'total_gb': '-', 'folder_count': '-',  # type: ignore
                    'latest': '-', 'status': 'error', 'error': str(e)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(_fetch_one, keys))

    return Response(json.dumps({'servers': results, 'checked': now_iso()}, ensure_ascii=False, default=str),
                    mimetype='application/json; charset=utf-8')


# ─── Oracle Lock 이력 ───────────────────────────────────────────────────────

@app.get('/api/oracle-lock-history')
def api_oracle_lock_history() -> Response:
    """Oracle Lock 이벤트 이력 조회"""
    hours = min(int(request.args.get('hours', '24')), 168)
    limit = min(int(request.args.get('limit', '200')), 500)
    try:
        conn = _db()
        from_ts = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%S')
        rows = conn.execute(
            'SELECT ts,sid,username,event,wait_class,wait_sec,blocking_session,machine '
            'FROM lock_events WHERE ts>=? ORDER BY id DESC LIMIT ?',
            (from_ts, limit)
        ).fetchall()
        conn.close()
        data = {'events': [dict(r) for r in rows], 'hours': hours, 'total': len(rows)}
    except Exception as e:
        data = {'events': [], 'error': str(e), 'total': 0}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')


@app.get('/api/log-analysis')
def api_log_analysis() -> Response:
    was   = (request.args.get('was') or 'was1-1').strip()
    lines = int(request.args.get('lines') or '2000')
    log_path = get_log_path_for_was(was)
    if not log_path:
        return Response(json.dumps({'error': '로그 경로 없음'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        host = host_for_was(was)
        _, stdout, _ = ssh_run(
            host, SSH_USER, password_for_was(was),
            f"tail -n {int(lines)} {shlex.quote(log_path)} 2>/dev/null || echo ''",
            read_timeout=20
        )
        log_lines = stdout.splitlines()
        counts: Dict[str, int] = {k: 0 for k in _LOG_PATTERNS}
        recent: Dict[str, List[str]] = {k: [] for k in _LOG_PATTERNS}
        for line in log_lines:
            for cat, kws in _LOG_PATTERNS.items():
                if any(kw in line for kw in kws):
                    counts[cat] += 1
                    if len(recent[cat]) < 3:
                        recent[cat].append(line)
        data = {'was': was, 'lines_checked': len(log_lines),
                'counts': counts, 'recent': recent, 'checked': now_iso()}
    except Exception as e:
        data = {'was': was, 'error': str(e), 'counts': {}, 'recent': {}, 'checked': now_iso()}
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# ===== 응답시간 트렌드 =====
@app.get('/api/response-trend')
def api_response_trend() -> Response:
    was   = (request.args.get('was') or '').strip()
    limit = min(int(request.args.get('limit', '30')), 100)
    try:
        conn = _db()
        if was:
            rows = conn.execute(
                'SELECT ts,was,up,response_ms,http_code FROM was_health WHERE was=? ORDER BY id DESC LIMIT ?',
                (was, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT ts,was,up,response_ms,http_code FROM was_health ORDER BY id DESC LIMIT ?',
                (limit,)
            ).fetchall()
        conn.close()
        data = {'trend': list(reversed([dict(r) for r in rows])), 'was': was}
    except Exception as e:
        data = {'trend': [], 'was': was, 'error': str(e)}
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# ===== Oracle Tablespace =====
_TABLESPACE_SQL = (
    "SELECT df.tablespace_name,"
    "       ROUND(df.total_mb, 1) total_mb,"
    "       ROUND(df.total_mb - NVL(fs.free_mb, 0), 1) used_mb,"
    "       ROUND((df.total_mb - NVL(fs.free_mb, 0)) * 100 / NULLIF(df.total_mb, 0), 1) used_pct"
    "  FROM (SELECT tablespace_name, SUM(bytes)/1024/1024 total_mb"
    "          FROM dba_data_files GROUP BY tablespace_name) df"
    "  LEFT JOIN (SELECT tablespace_name, SUM(bytes)/1024/1024 free_mb"
    "               FROM dba_free_space GROUP BY tablespace_name) fs"
    "    ON df.tablespace_name = fs.tablespace_name"
    " ORDER BY used_pct DESC NULLS LAST"
)

@app.get('/api/oracle-tablespace')
def api_oracle_tablespace() -> Response:
    if oracledb is None:
        return Response(json.dumps({'error': 'python-oracledb 미설치'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        dsn = oracledb.makedsn(DB_HOST, DB_PORT, sid=DB_SID)
        conn = oracledb.connect(user=DB_USER, password=DB_PASS, dsn=dsn)
        try:
            cur = conn.cursor()
            cur.execute(_TABLESPACE_SQL)
            cols = [d[0].lower() for d in cur.description]
            rows = []
            for rec in cur.fetchall():
                r = dict(zip(cols, rec))
                for k in ['total_mb', 'used_mb', 'used_pct']:
                    try: r[k] = float(r[k]) if r[k] is not None else 0.0
                    except Exception: r[k] = 0.0
                rows.append(r)
            cur.close()
            data = {'tablespaces': rows, 'updated': now_iso(), 'mode': ORACLE_MODE}
        finally:
            conn.close()
    except Exception as e:
        data = {'tablespaces': [], 'updated': now_iso(), 'mode': ORACLE_MODE, 'error': str(e)}
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# ===== Top SQL 추이 =====
@app.get('/api/top-sql-history')
def api_top_sql_history() -> Response:
    sql_id = (request.args.get('sql_id') or '').strip()
    limit  = min(int(request.args.get('limit', '20')), 100)
    try:
        conn = _db()
        if sql_id:
            rows = conn.execute(
                'SELECT ts,sql_id,total_elapsed_sec,avg_elapsed_sec,executions FROM topsql_history WHERE sql_id=? ORDER BY id DESC LIMIT ?',
                (sql_id, limit)
            ).fetchall()
        else:
            # 최근 수집 시각의 Top SQL 전체
            rows = conn.execute(
                'SELECT ts,sql_id,total_elapsed_sec,avg_elapsed_sec,executions FROM topsql_history ORDER BY id DESC LIMIT ?',
                (limit,)
            ).fetchall()
        conn.close()
        data = {'history': list(reversed([dict(r) for r in rows])), 'sql_id': sql_id}
    except Exception as e:
        data = {'history': [], 'sql_id': sql_id, 'error': str(e)}
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# ===== CSV 내보내기 =====
@app.get('/api/export/was-history.csv')
def export_was_history() -> Response:
    try:
        conn = _db()
        rows = conn.execute('SELECT ts,was,status,http_code,error FROM was_events ORDER BY id DESC LIMIT 1000').fetchall()
        conn.close()
    except Exception: rows = []
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['시각','WAS','상태','HTTP코드','오류'])
    for r in rows: w.writerow([r['ts'],r['was'],r['status'],r['http_code'],r['error'] or ''])
    return Response(buf.getvalue(), mimetype='text/csv; charset=utf-8-sig',
                    headers={'Content-Disposition': 'attachment; filename="was-history.csv"'})

@app.get('/api/export/oom-history.csv')
def export_oom_history() -> Response:
    try:
        conn = _db()
        rows = conn.execute('SELECT ts,was,line FROM oom_events ORDER BY id DESC LIMIT 1000').fetchall()
        conn.close()
    except Exception: rows = []
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['시각','WAS','로그라인'])
    for r in rows: w.writerow([r['ts'],r['was'],r['line'] or ''])
    return Response(buf.getvalue(), mimetype='text/csv; charset=utf-8-sig',
                    headers={'Content-Disposition': 'attachment; filename="oom-history.csv"'})

@app.get('/api/export/top-sql.csv')
def export_top_sql_csv() -> Response:
    rows = (cache['top'].get('data') or {}).get('rows', [])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['SQL_ID','실행수','총소요(s)','평균(s)','버퍼GET','디스크R','최근활동','SQL텍스트'])
    for r in rows:
        w.writerow([r.get('sql_id',''), r.get('executions',0), r.get('total_elapsed_sec',0),
                    r.get('avg_elapsed_sec',0), r.get('buffer_gets',0), r.get('disk_reads',0),
                    r.get('last_active_time',''), (r.get('sql_text') or '')[:200]])
    return Response(buf.getvalue(), mimetype='text/csv; charset=utf-8-sig',
                    headers={'Content-Disposition': 'attachment; filename="top-sql.csv"'})

# ===== Feature 8: WAS 작업 이력 ==============================================

@app.get('/api/action-history')
def api_action_history() -> Response:
    limit = min(int(request.args.get('limit', '100')), 500)
    was_f = (request.args.get('was') or '').strip()
    try:
        conn = _db()
        q = 'SELECT id,ts,was,action,client_ip,result,exit_code,duration_sec FROM action_history WHERE 1=1'
        p: list = []
        if was_f:
            q += ' AND was=?'; p.append(was_f)
        q += ' ORDER BY id DESC LIMIT ?'; p.append(limit)
        rows = conn.execute(q, p).fetchall()
        conn.close()
        data = {'actions': [dict(r) for r in rows], 'total': len(rows)}
    except Exception as e:
        data = {'actions': [], 'error': str(e), 'total': 0}
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')


# ===== Feature 11: Oracle DB 상태 요약 =======================================

_ORACLE_INSTANCE_SQL = """
SELECT instance_name, host_name, version, status,
       TO_CHAR(startup_time,'YYYY-MM-DD HH24:MI:SS') startup_time,
       ROUND((SYSDATE - startup_time)*24, 1) uptime_hours
  FROM v$instance
"""
_ORACLE_SGA_SQL = "SELECT name, value FROM v$sga ORDER BY name"
_ORACLE_PGA_SQL = """
SELECT name, value FROM v$pgastat
 WHERE name IN ('total PGA inuse','total PGA allocated','maximum PGA allocated',
                'total freeable PGA memory','PGA memory freed back to OS')
"""
_ORACLE_PARAMS_SQL = """
SELECT name, value FROM v$parameter
 WHERE name IN ('processes','sessions','sga_max_size','sga_target',
                'pga_aggregate_target','open_cursors','db_block_size',
                'undo_retention','memory_target','db_name')
 ORDER BY name
"""
_ORACLE_SESS_COUNT_SQL = """
SELECT status, COUNT(*) cnt FROM v$session
 WHERE type='USER' GROUP BY status ORDER BY status
"""

@app.get('/api/oracle-db-status')
def api_oracle_db_status() -> Response:
    if oracledb is None:
        return Response(json.dumps({'error': 'python-oracledb 미설치'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    try:
        dsn = oracledb.makedsn(DB_HOST, DB_PORT, sid=DB_SID)
        conn = oracledb.connect(user=DB_USER, password=DB_PASS, dsn=dsn)
        try:
            def _qry_one(sql):
                cur = conn.cursor(); cur.execute(sql)
                cols = [d[0].lower() for d in cur.description]
                row = cur.fetchone(); cur.close()
                return dict(zip(cols, row)) if row else {}
            def _qry_kv(sql):
                cur = conn.cursor(); cur.execute(sql)
                result = {row[0]: row[1] for row in cur.fetchall()}; cur.close()
                return result
            def _qry_all(sql):
                cur = conn.cursor(); cur.execute(sql)
                cols = [d[0].lower() for d in cur.description]
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]; cur.close()
                return rows

            instance  = _qry_one(_ORACLE_INSTANCE_SQL)
            sga_kv    = _qry_kv(_ORACLE_SGA_SQL)
            pga_kv    = _qry_kv(_ORACLE_PGA_SQL)
            params_kv = _qry_kv(_ORACLE_PARAMS_SQL)
            sess_rows = _qry_all(_ORACLE_SESS_COUNT_SQL)

            # SGA 합계 (bytes → MB)
            sga_total_mb = round(sum(int(v or 0) for v in sga_kv.values()) / 1024 / 1024, 1)
            sga_items = [{'name': k, 'value_mb': round(int(v or 0) / 1024 / 1024, 1)} for k, v in sga_kv.items()]
            # PGA (bytes → MB)
            pga_items = [{'name': k, 'value_mb': round(int(v or 0) / 1024 / 1024, 1)} for k, v in pga_kv.items()]
            # params: MB 변환 (bytes 단위 파라미터)
            bytes_params = {'sga_max_size', 'sga_target', 'pga_aggregate_target', 'memory_target'}
            param_items = []
            for k, v in params_kv.items():
                try:
                    iv = int(v or 0)
                    if k in bytes_params:
                        param_items.append({'name': k, 'value': f'{round(iv/1024/1024)}MB'})
                    else:
                        param_items.append({'name': k, 'value': str(v)})
                except Exception:
                    param_items.append({'name': k, 'value': str(v or '-')})

            data = {
                'instance':    instance,
                'sga_total_mb': sga_total_mb,
                'sga':         sga_items,
                'pga':         pga_items,
                'params':      param_items,
                'sessions':    sess_rows,
                'mode':        ORACLE_MODE,
                'checked':     now_iso(),
            }
        finally:
            conn.close()
    except Exception as e:
        data = {'error': str(e), 'checked': now_iso(), 'mode': ORACLE_MODE}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')


# ===== Feature 12: 파일시스템 디스크 모니터링 ================================

def _disk_server_list() -> List[Dict[str, Any]]:
    """디스크 모니터링 대상 서버 목록"""
    servers = [
        {'key': 'was1', 'label': 'WAS1',  'host': SSH_HOST_WAS1, 'user': SSH_USER, 'password': SSH_PASSWORD1, 'port': SSH_PORT},
        {'key': 'was2', 'label': 'WAS2',  'host': SSH_HOST_WAS2, 'user': SSH_USER, 'password': SSH_PASSWORD2, 'port': SSH_PORT},
    ]
    for key in ('db', 'wms', 'gw', 'msg'):
        cfg = _hc_server_config(key)
        if cfg and cfg['host']:
            servers.append({'key': key, 'label': cfg['label'], 'host': cfg['host'],
                            'user': cfg['user'], 'password': cfg['password'], 'port': cfg.get('port', 22)})
    return [s for s in servers if s['host']]

def _parse_df(stdout: str) -> List[Dict[str, Any]]:
    """df -k 출력 파싱 → mount points 목록"""
    mounts = []
    skip_fs = {'tmpfs', 'devtmpfs', 'udev', 'sysfs', 'proc', 'cgroup', 'overlay', 'shm', 'run'}
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) < 6 or parts[0] == 'Filesystem':
            continue
        try:
            # parts: filesystem total_kb used_kb avail_kb pct% mount
            pct_s = parts[-2].rstrip('%')
            mount = parts[-1]
            fs    = parts[0]
            if any(fs.startswith(s) for s in skip_fs) or any(mount.startswith(s) for s in ('/proc', '/sys', '/dev', '/run')):
                continue
            mounts.append({
                'mount':    mount,
                'total_kb': int(parts[1]),
                'used_kb':  int(parts[2]),
                'avail_kb': int(parts[3]),
                'pct':      int(pct_s),
                'fs':       fs,
            })
        except (ValueError, IndexError):
            continue
    return mounts

def _fetch_disk_one(srv: Dict[str, Any]) -> Dict[str, Any]:
    try:
        rc, stdout, _ = _hc_ssh_run(srv, 'df -k 2>/dev/null', timeout=15)
        mounts = _parse_df(stdout)
        # DB 저장
        try:
            conn = _db()
            ts = now_iso()
            for m in mounts:
                conn.execute(
                    'INSERT INTO disk_snapshots (ts,server,host,mount,total_kb,used_kb,avail_kb,pct) VALUES (?,?,?,?,?,?,?,?)',
                    (ts, srv['key'], srv['host'], m['mount'], m['total_kb'], m['used_kb'], m['avail_kb'], m['pct'])
                )
            conn.commit(); conn.close()
        except Exception:
            pass
        return {'key': srv['key'], 'label': srv['label'], 'host': srv['host'], 'mounts': mounts, 'status': 'ok'}
    except Exception as e:
        return {'key': srv['key'], 'label': srv['label'], 'host': srv.get('host', ''), 'mounts': [], 'status': 'error', 'error': str(e)}

@app.get('/api/disk-status')
def api_disk_status() -> Response:
    servers = _disk_server_list()
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(_fetch_disk_one, servers))
    return Response(json.dumps({'servers': results, 'checked': now_iso()}, ensure_ascii=False, default=str),
                    mimetype='application/json; charset=utf-8')


# ===== Feature 13: 가용성 리포트 =============================================

@app.get('/api/availability-report')
def api_availability_report() -> Response:
    days = min(int(request.args.get('days', '7')), 90)
    try:
        from_dt = (datetime.now(timezone.utc) - timedelta(days=days))
        from_ts = from_dt.strftime('%Y-%m-%dT%H:%M:%S')
        conn = _db()
        rows = conn.execute(
            'SELECT was, ts, up, response_ms FROM was_health WHERE ts >= ? ORDER BY was, id',
            (from_ts,)
        ).fetchall()
        conn.close()

        # Group by WAS
        from collections import defaultdict
        by_was: Dict[str, List] = defaultdict(list)
        for r in rows:
            by_was[r['was']].append(dict(r))

        report = []
        for was_name in sorted(by_was.keys()):
            recs = by_was[was_name]
            total = len(recs)
            up_cnt = sum(1 for r in recs if r['up'])
            down_cnt = total - up_cnt
            uptime_pct = round(up_cnt * 100 / max(total, 1), 2)

            # 응답시간 평균 (up인 경우만)
            ms_list = [r['response_ms'] for r in recs if r['up'] and r['response_ms'] and r['response_ms'] > 0]
            avg_ms = round(sum(ms_list) / len(ms_list)) if ms_list else 0

            # 장애 구간 (up→down 전환)
            incidents = []
            in_down = False
            down_start = None
            for r in recs:
                if not r['up'] and not in_down:
                    in_down = True; down_start = r['ts']
                elif r['up'] and in_down:
                    in_down = False
                    incidents.append({'start': down_start, 'end': r['ts'],
                                      'duration_min': round((datetime.fromisoformat(r['ts']) - datetime.fromisoformat(down_start)).total_seconds() / 60, 1)})
            if in_down and down_start:
                incidents.append({'start': down_start, 'end': None, 'duration_min': None})

            mttr_min = None
            closed = [i for i in incidents if i['end']]
            if closed:
                mttr_min = round(sum(i['duration_min'] for i in closed) / len(closed), 1)

            report.append({
                'was': was_name,
                'total_checks': total,
                'up_count': up_cnt,
                'down_count': down_cnt,
                'uptime_pct': uptime_pct,
                'avg_response_ms': avg_ms,
                'incident_count': len(incidents),
                'mttr_min': mttr_min,
                'incidents': incidents[-10:],  # 최근 10건만
            })

        data = {'report': report, 'days': days, 'from_ts': from_ts, 'checked': now_iso()}
    except Exception as e:
        data = {'report': [], 'error': str(e), 'days': days}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')


# ===== Feature 14: MariaDB 모니터링 ==========================================

_MARIADB_STATUS_VARS = (
    'Threads_connected,Threads_running,Questions,Uptime,Slow_queries,'
    'Bytes_received,Bytes_sent,Com_select,Com_insert,Com_update,Com_delete,'
    'Open_tables,Opened_tables,Table_locks_waited,Innodb_row_lock_waits,'
    'Innodb_buffer_pool_reads,Innodb_buffer_pool_read_requests,'
    'Connections,Aborted_connects'
)

@app.get('/api/mariadb-status')
def api_mariadb_status() -> Response:
    cfg = _hc_server_config('msg')
    if not cfg or not cfg['host']:
        return Response(json.dumps({'error': 'MSG_DB_HOST 미설정'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    mysql_user = MSG_MYSQL_USER
    mysql_pass = MSG_MYSQL_PASSWORD
    if not mysql_pass:
        return Response(json.dumps({'error': 'MSG_MYSQL_PASSWORD 미설정'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')

    base_cmd = f"mysql --user={shlex.quote(mysql_user)} --password={shlex.quote(mysql_pass)} --batch --silent --connect-timeout=5"

    try:
        # 1) STATUS 변수
        status_sql = f"SHOW STATUS WHERE Variable_name IN ({','.join(repr(v) for v in _MARIADB_STATUS_VARS.split(','))});"
        rc1, out1, _ = _hc_ssh_run(cfg, f"{base_cmd} -e {shlex.quote(status_sql)} 2>/dev/null", timeout=15)
        status_kv: Dict[str, str] = {}
        for line in out1.splitlines():
            parts = line.split('\t', 1)
            if len(parts) == 2:
                status_kv[parts[0]] = parts[1]

        # 2) PROCESSLIST
        proc_sql = "SELECT ID,USER,HOST,DB,COMMAND,TIME,STATE,LEFT(INFO,120) INFO FROM information_schema.PROCESSLIST ORDER BY TIME DESC LIMIT 30;"
        rc2, out2, _ = _hc_ssh_run(cfg, f"{base_cmd} -e {shlex.quote(proc_sql)} 2>/dev/null", timeout=15)
        # --batch --silent 이면 헤더 행이 없으므로 컬럼명 고정
        _PROC_COLS = ['id', 'user', 'host', 'db', 'command', 'time', 'state', 'info']
        processes = []
        for line in out2.strip().splitlines():
            vals = line.split('\t')
            if len(vals) == len(_PROC_COLS):
                processes.append(dict(zip(_PROC_COLS, vals)))

        # Uptime 포맷
        uptime_sec = int(status_kv.get('Uptime', 0) or 0)
        uptime_str = f"{uptime_sec//86400}일 {(uptime_sec%86400)//3600}시간 {(uptime_sec%3600)//60}분"

        # Buffer pool hit rate
        reads = int(status_kv.get('Innodb_buffer_pool_reads', 0) or 0)
        read_reqs = int(status_kv.get('Innodb_buffer_pool_read_requests', 0) or 0)
        bp_hit_pct = round((1 - reads / max(read_reqs, 1)) * 100, 2) if read_reqs > 0 else 100.0

        data = {
            'host': cfg['host'],
            'status': status_kv,
            'uptime_str': uptime_str,
            'bp_hit_pct': bp_hit_pct,
            'processes': processes,
            'checked': now_iso(),
        }
    except Exception as e:
        data = {'error': str(e), 'host': cfg.get('host', ''), 'checked': now_iso()}
    return Response(json.dumps(data, ensure_ascii=False, default=str), mimetype='application/json; charset=utf-8')


# ===== Feature: 인터페이스 데이터 맵 (Data Lineage) ===================

try:
    import lineage as _lineage_mod
except Exception:
    _lineage_mod = None  # type: ignore

def _ora_connect():
    """Oracle 연결 헬퍼 (lineage 전용)."""
    if oracledb is None:
        return None
    try:
        dsn = oracledb.makedsn(DB_HOST, DB_PORT, sid=DB_SID)
        return oracledb.connect(user=DB_USER, password=DB_PASS, dsn=dsn)
    except Exception:
        return None


@app.get('/api/lineage/tables')
def api_lineage_tables() -> Response:
    """SS10 / SS10DEV 스키마 테이블 목록 (자동완성)."""
    results: List[Dict[str, Any]] = []

    # 1) Oracle ALL_TABLES
    conn = _ora_connect()
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT owner, table_name
                  FROM all_tables
                 WHERE owner IN ('SS10','SS10DEV')
                 ORDER BY owner, table_name
            """)
            results = [{'schema': r[0], 'name': r[1]} for r in cur.fetchall()]
            cur.close()
        except Exception as e:
            results = [{'error': str(e)}]
        finally:
            conn.close()

    # 2) Oracle 조회 실패 시 ERP XML 스캔으로 보완
    if not results and _lineage_mod:
        try:
            erp_tables = _lineage_mod.list_erp_tables()
            results = [{'schema': 'ERP', 'name': t} for t in erp_tables]
        except Exception:
            pass

    return Response(json.dumps(results, ensure_ascii=False),
                    mimetype='application/json; charset=utf-8')


@app.get('/api/lineage/search')
def api_lineage_search() -> Response:
    """
    테이블명으로 의존 객체(SP/FUNC/VIEW) + 프로그램 경로(XML→DAO→Service→Controller) 검색.
    Query params:
      table  : 테이블명 (필수)
      schema : SS10 | SS10DEV | ALL (기본 ALL)
    """
    table_name = request.args.get('table', '').strip().upper()
    if not table_name:
        return Response(json.dumps({'error': 'table 파라미터가 필요합니다'}, ensure_ascii=False),
                        status=400, mimetype='application/json; charset=utf-8')

    schema_filter = request.args.get('schema', 'ALL').upper()

    result: Dict[str, Any] = {
        'table':      table_name,
        'db_objects': [],
        'programs':   [],
        'error':      None,
    }

    # ── 1. Oracle 의존 객체 조회 ──────────────────────────────────────
    conn = _ora_connect()
    if conn:
        try:
            cur = conn.cursor()
            schema_clause = (
                "AND d.owner IN ('SS10','SS10DEV')"
                if schema_filter == 'ALL'
                else f"AND d.owner = '{schema_filter}'"
            )
            cur.execute(f"""
                SELECT DISTINCT d.owner, d.name, d.type
                  FROM all_dependencies d
                 WHERE UPPER(d.referenced_name) = :tname
                   {schema_clause}
                   AND d.type IN (
                       'PROCEDURE','FUNCTION','VIEW',
                       'TRIGGER','PACKAGE','PACKAGE BODY'
                   )
                 ORDER BY d.type, d.owner, d.name
            """, tname=table_name)
            cols = ['schema', 'name', 'type']
            for row in cur.fetchall():
                result['db_objects'].append(dict(zip(cols, row)))
            cur.close()
        except Exception as e:
            result['error'] = f'Oracle 조회 오류: {e}'
        finally:
            conn.close()
    else:
        result['error'] = 'Oracle 연결 불가'

    # ── 2. ERP 소스 스캔 ──────────────────────────────────────────────
    if _lineage_mod:
        try:
            result['programs'] = _lineage_mod.scan_erp_for_table(table_name)
        except Exception as e:
            result['programs'] = [{'error': str(e)}]
    else:
        result['programs'] = [{'error': 'lineage 모듈 로드 실패'}]

    return Response(json.dumps(result, ensure_ascii=False, default=str),
                    mimetype='application/json; charset=utf-8')


@app.get('/api/lineage/encoding-check')
def api_lineage_encoding_check() -> Response:
    """파일 인코딩 자동 감지 결과 확인용 (디버그)."""
    path = request.args.get('path', '').strip()
    if not path or _lineage_mod is None:
        return Response(json.dumps({'error': 'path 파라미터 필요'}, ensure_ascii=False),
                        status=400, mimetype='application/json; charset=utf-8')
    import os
    erp_base = _lineage_mod.ERP_BASE
    java_base = os.path.join(erp_base, 'src', 'main', 'java')
    safe = path.replace('..', '').lstrip('/\\')
    full = os.path.join(java_base, safe.replace('/', os.sep))
    results = []
    for enc in ('utf-8-sig', 'utf-8', 'cp949', 'euc-kr'):
        try:
            sample = open(full, encoding=enc, errors='strict').read(200)
            results.append({'encoding': enc, 'ok': True, 'sample': sample})
            break   # 첫 성공 인코딩만 표시
        except Exception as e:
            results.append({'encoding': enc, 'ok': False, 'error': str(e)[:80]})
    return Response(json.dumps({'path': path, 'results': results}, ensure_ascii=False),
                    mimetype='application/json; charset=utf-8')


@app.get('/api/lineage/java-source')
def api_lineage_java_source() -> Response:
    """ERP Java 파일 소스 반환. path = java_base 상대 경로."""
    path = request.args.get('path', '').strip()
    if not path:
        return Response(json.dumps({'error': 'path 파라미터 필요'}, ensure_ascii=False),
                        status=400, mimetype='application/json; charset=utf-8')
    if _lineage_mod is None:
        return Response(json.dumps({'error': 'lineage 모듈 없음'}, ensure_ascii=False),
                        mimetype='application/json; charset=utf-8')
    src = _lineage_mod.read_java_source(path)
    if src is None:
        return Response(json.dumps({'error': f'파일 없음: {path}'}, ensure_ascii=False),
                        status=404, mimetype='application/json; charset=utf-8')
    fname = path.rsplit('/', 1)[-1]
    return Response(json.dumps({'source': src, 'file': fname}, ensure_ascii=False, default=str),
                    mimetype='application/json; charset=utf-8')


@app.get('/api/lineage/object-detail')
def api_lineage_object_detail() -> Response:
    """
    특정 DB 객체(SP/FUNC/VIEW)의 소스코드 조회.
    Query params: owner, name, type
    """
    owner   = request.args.get('owner', '').strip().upper()
    name    = request.args.get('name', '').strip().upper()
    obj_type = request.args.get('type', '').strip().upper()
    if not owner or not name:
        return Response(json.dumps({'error': 'owner, name 파라미터 필요'}, ensure_ascii=False),
                        status=400, mimetype='application/json; charset=utf-8')

    conn = _ora_connect()
    if not conn:
        return Response(json.dumps({'error': 'Oracle 연결 불가'}, ensure_ascii=False),
                        mimetype='application/json; charset=utf-8')
    try:
        cur = conn.cursor()
        if obj_type == 'VIEW':
            cur.execute("""
                SELECT text FROM all_views
                 WHERE owner = :owner AND view_name = :name
            """, owner=owner, name=name)
            row = cur.fetchone()
            src = row[0] if row else '(소스 없음)'
        else:
            cur.execute("""
                SELECT line, text FROM all_source
                 WHERE owner = :owner AND name = :name
                 ORDER BY line
            """, owner=owner, name=name)
            src = ''.join(r[1] for r in cur.fetchall()) or '(소스 없음)'
        cur.close()
        return Response(json.dumps({'source': src}, ensure_ascii=False, default=str),
                        mimetype='application/json; charset=utf-8')
    except Exception as e:
        return Response(json.dumps({'error': str(e)}, ensure_ascii=False),
                        mimetype='application/json; charset=utf-8')
    finally:
        conn.close()


# ===== Feature: 계약업체 관리 =============================================

@app.get('/api/contracts')
def api_contracts_list() -> Response:
    """전체 계약 목록 + 업체별 최신 계약."""
    conn = _db()
    try:
        rows = conn.execute(
            'SELECT * FROM contracts ORDER BY vendor_name, date_to DESC'
        ).fetchall()
        all_list = [_contract_row_to_dict(r) for r in rows]
    finally:
        conn.close()
    # 업체별 최신(date_to 가장 큰) 행만 추출
    latest_map: Dict[str, Any] = {}
    for r in all_list:
        vn = r['vendor_name']
        if vn not in latest_map:
            latest_map[vn] = r
    return Response(
        json.dumps({'all': all_list, 'latest': list(latest_map.values())},
                   ensure_ascii=False, default=str),
        mimetype='application/json; charset=utf-8'
    )


@app.get('/api/contracts/vendor')
def api_contracts_vendor() -> Response:
    """특정 업체의 전체 계약 이력."""
    vendor = request.args.get('name', '').strip()
    conn = _db()
    try:
        rows = conn.execute(
            'SELECT * FROM contracts WHERE vendor_name=? ORDER BY date_to DESC',
            (vendor,)
        ).fetchall()
        result = [_contract_row_to_dict(r) for r in rows]
    finally:
        conn.close()
    return Response(json.dumps(result, ensure_ascii=False, default=str),
                    mimetype='application/json; charset=utf-8')


@app.post('/api/contracts')
def api_contracts_create() -> Response:
    """신규 계약 등록."""
    data = request.json or {}
    conn = _db()
    try:
        cur = conn.execute(
            '''INSERT INTO contracts
               (category, vendor_name, amount_supply, amount_vat, amount_total,
                contract_type, date_from, date_to, notes)
               VALUES (?,?,?,?,?,?,?,?,?)''',
            (
                data.get('category', ''),
                data.get('vendor_name', ''),
                int(data.get('amount_supply', 0) or 0),
                int(data.get('amount_vat',    0) or 0),
                int(data.get('amount_total',  0) or 0),
                data.get('contract_type', '계약기간(1년)'),
                data.get('date_from', ''),
                data.get('date_to',   ''),
                data.get('notes',     ''),
            )
        )
        conn.commit()
        new_id = cur.lastrowid
    finally:
        conn.close()
    return Response(json.dumps({'ok': True, 'id': new_id}, ensure_ascii=False),
                    mimetype='application/json; charset=utf-8')


@app.put('/api/contracts/<int:cid>')
def api_contracts_update(cid: int) -> Response:
    """계약 수정."""
    data = request.json or {}
    conn = _db()
    try:
        conn.execute(
            '''UPDATE contracts
               SET category=?, vendor_name=?, amount_supply=?, amount_vat=?, amount_total=?,
                   contract_type=?, date_from=?, date_to=?, notes=?
               WHERE id=?''',
            (
                data.get('category', ''),
                data.get('vendor_name', ''),
                int(data.get('amount_supply', 0) or 0),
                int(data.get('amount_vat',    0) or 0),
                int(data.get('amount_total',  0) or 0),
                data.get('contract_type', '계약기간(1년)'),
                data.get('date_from', ''),
                data.get('date_to',   ''),
                data.get('notes',     ''),
                cid,
            )
        )
        conn.commit()
    finally:
        conn.close()
    return Response(json.dumps({'ok': True}, ensure_ascii=False),
                    mimetype='application/json; charset=utf-8')


@app.delete('/api/contracts/<int:cid>')
def api_contracts_delete(cid: int) -> Response:
    """계약 삭제 (이미지 파일 포함)."""
    conn = _db()
    try:
        row = conn.execute(
            'SELECT image_filename FROM contracts WHERE id=?', (cid,)
        ).fetchone()
        if row and row['image_filename']:
            img_path = os.path.join(_CONTRACTS_IMG_DIR, row['image_filename'])
            try:
                os.remove(img_path)
            except Exception:
                pass
        conn.execute('DELETE FROM contracts WHERE id=?', (cid,))
        conn.commit()
    finally:
        conn.close()
    return Response(json.dumps({'ok': True}, ensure_ascii=False),
                    mimetype='application/json; charset=utf-8')


@app.post('/api/contracts/<int:cid>/image')
def api_contracts_upload_image(cid: int) -> Response:
    """계약서 이미지 업로드 (jpg/png/gif/pdf/webp)."""
    if 'file' not in request.files:
        return Response(json.dumps({'error': '파일 없음'}, ensure_ascii=False),
                        status=400, mimetype='application/json; charset=utf-8')
    f = request.files['file']
    ext = os.path.splitext(f.filename or '')[1].lower() or '.jpg'
    os.makedirs(_CONTRACTS_IMG_DIR, exist_ok=True)
    # 기존 이미지 삭제
    conn = _db()
    try:
        row = conn.execute('SELECT image_filename FROM contracts WHERE id=?', (cid,)).fetchone()
        if row and row['image_filename']:
            old = os.path.join(_CONTRACTS_IMG_DIR, row['image_filename'])
            try:
                os.remove(old)
            except Exception:
                pass
        filename = f'{cid}{ext}'
        f.save(os.path.join(_CONTRACTS_IMG_DIR, filename))
        conn.execute('UPDATE contracts SET image_filename=? WHERE id=?', (filename, cid))
        conn.commit()
    finally:
        conn.close()
    return Response(json.dumps({'ok': True, 'filename': filename}, ensure_ascii=False),
                    mimetype='application/json; charset=utf-8')


@app.get('/api/contracts/<int:cid>/image')
def api_contracts_image(cid: int) -> Response:
    """계약서 이미지 파일 서빙."""
    conn = _db()
    try:
        row = conn.execute(
            'SELECT image_filename FROM contracts WHERE id=?', (cid,)
        ).fetchone()
    finally:
        conn.close()
    if not row or not row['image_filename']:
        return Response(json.dumps({'error': '이미지 없음'}, ensure_ascii=False),
                        status=404, mimetype='application/json; charset=utf-8')
    img_path = os.path.join(_CONTRACTS_IMG_DIR, row['image_filename'])
    if not os.path.isfile(img_path):
        return Response(json.dumps({'error': '파일 없음'}, ensure_ascii=False),
                        status=404, mimetype='application/json; charset=utf-8')
    _MIME = {
        '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
        '.gif': 'image/gif',  '.webp': 'image/webp', '.pdf': 'application/pdf',
    }
    ext  = os.path.splitext(row['image_filename'])[1].lower()
    mime = _MIME.get(ext, 'application/octet-stream')
    return send_file(img_path, mimetype=mime)


if __name__ == '__main__':
    # threaded=True: 다중 SSE/WebSocket(WAS 터미널) 동시 처리에 필요
    banner = (f'[WAS Monitor] backend 실행 중: http://0.0.0.0:{APP_PORT}\n'
              f'[WAS Monitor] 로그 파일: {LOG_FILE}\n'
              f'[WAS Monitor] (이 창은 닫지 마세요. 창을 클릭해도 서버는 멈추지 않습니다)')
    try:
        print(banner, file=sys.__stdout__, flush=True)
    except Exception:
        pass
    logging.getLogger('startup').info('backend 시작 (port=%s, pid=%s)', APP_PORT, os.getpid())
    app.run(host='0.0.0.0', port=APP_PORT, debug=False, threaded=True)
