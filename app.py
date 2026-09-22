# app.py — Flask 단일 파일 대시보드
# - Flask + requests + oracledb + paramiko + python-dotenv
# - Top SQL 자동 갱신(브라우저 60초, 서버 TTL 5분)
# - SQL_ID 팝업(텍스트/PLAN/리스크)
# - WAS 제어(STOP/START/KILL = SSE 스트림)
# - LOG(팝업/퀵바) = 실시간 SSE 스트림 (tail -n N -F)
# - 로그 뷰어 탭 = SSH 단발 tail -n N 폴링 유지
# - 다크/라이트 모드, 상태 요약 헤더바, 스크린샷 내보내기
# - 하이라이트 프로필(oom/ora/err/mix), 빠른 액션 퀵바
# - 버튼 색상: STOP=Red, START=Green, KILL=Yellow, LOG=Pink
# - 특정 SQL_TEXT 제외: SP_AUTO_RT_SAVE, SP_SEARCH_RT_CHECK

from __future__ import annotations
import os
import shlex
import socket
import time
import json
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

import requests
from flask import Flask, Response, request, abort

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
    { 'name': 'was1-1', 'url': 'http://121.166.162.31:8001/index_innos_new_test.jsp' },
    { 'name': 'was1-2', 'url': 'http://121.166.162.31:8002/index_innos_new_test.jsp' },
    { 'name': 'was2-1', 'url': 'http://121.166.162.32:8001/index_innos_new_test.jsp' },
    { 'name': 'was2-2', 'url': 'http://121.166.162.32:8002/index_innos_new_test.jsp' },
]

# 로그 경로 (뷰어/팝업 LOG 공용)
OOM_LOGS = [
    { 'name': 'was1-1', 'path': '/sw/weblogic/domains/InnosDomain/logs/InnosMS1/InnosMS1.out' },
    { 'name': 'was1-2', 'path': '/sw/weblogic/domains/InnosDomain/logs/InnosMS2/InnosMS2.out' },
    { 'name': 'was2-1', 'path': '/sw/weblogic/domains/InnosDomain/logs/InnosMS1/InnosMS1.out' },
    { 'name': 'was2-2', 'path': '/sw/weblogic/domains/InnosDomain/logs/InnosMS2/InnosMS2.out' },
]

# DB 설정
DB_HOST = os.getenv('DB_HOST', '192.168.200.20')
DB_PORT = int(os.getenv('DB_PORT', '1534'))
DB_SID  = os.getenv('DB_SID',  'INNOSKR')
DB_USER = os.getenv('DB_USER', 'ss10dev')
DB_PASS = os.getenv('DB_PASSWORD', '')

ORACLE_CLIENT_PATH = os.getenv('ORACLE_CLIENT_PATH')  # 예: C:\\oracle\\instantclient_23_7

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
TOP_INTERVAL    = int(os.getenv('TOPSQL_INTERVAL_SEC', str(5*60)))

# ===== 캐시 =====
cache: Dict[str, Any] = {
    'was': {'ts': 0, 'data': None},
    'oom': {'ts': 0, 'data': None},
    'top': {'ts': 0, 'data': None},
}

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
        up = False; code = -1; err = None
        try:
            r = requests.get(item['url'], timeout=2)
            code = r.status_code
            up = (200 <= code < 400)
        except Exception as e:
            err = str(e)
            up = False
        any_up = any_up or up
        lst.append({
            'name': item['name'],
            'url': item['url'],
            'wasUp': up,
            'httpCode': code,
            'error': err,
            'checked': now_iso(),
        })

    data = { 'list': lst, 'overallUp': any_up, 'checked': now_iso() }
    cache['was'] = {'ts': time.time(), 'data': data}
    return data

# ===== OOM 체크(로컬 파일 기준) =====
OOM_KEYS = ['OutOfMemoryError','Java heap space','GC overhead limit exceeded','Killed process']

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
            return 'thick'
        return 'thin'
    except Exception:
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
                for k in ['executions','buffer_gets','disk_reads']:
                    if r.get(k) is not None:
                        try: r[k] = int(r[k])
                        except Exception: pass
                for k in ['total_elapsed_sec','avg_elapsed_sec']:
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
        avg=0; gets=0; reads=0; execs=0
    if avg > 1.0: flags.append('평균 수행시간이 1초 초과')
    if gets > 1_000_000: flags.append('버퍼 접근량이 매우 높음')
    if reads > 100_000: flags.append('디스크 읽기량이 매우 높음')
    if execs == 0 and (gets>0 or reads>0): flags.append('통계 불일치 가능')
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
            """, { 'sql_id': sql_id })
            row = cur.fetchone()
            if not row:
                return {'error': '해당 SQL_ID를 v$sql에서 찾을 수 없습니다.'}
            cols = [d[0].lower() for d in cur.description]
            sql_row = dict(zip(cols, row))
            plan_text = ''
            try:
                cur2 = conn.cursor()
                cur2.execute("SELECT * FROM TABLE(DBMS_XPLAN.DISPLAY_CURSOR(sql_id => :sql_id, format => 'ALLSTATS LAST'))", { 'sql_id': sql_id })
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
            return { 'sql': sql_row, 'plan': plan_text, 'risk': risk }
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

def _build_exec_inner(command: str, env: Optional[Dict[str,str]]=None) -> str:
    cwd  = os.path.dirname(command) if command.startswith('/') else None
    base = os.path.basename(command)
    exports = ''
    if env:
        exports = '; '.join([f"export {k}={shlex.quote(v)}" for k,v in env.items()]) + '; '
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

def _b2s(b: bytes) -> str:
    try:
        return b.decode('utf-8', errors='ignore')
    except Exception:
        try:
            return b.decode('latin-1', errors='ignore')
        except Exception:
            return str(b)

def ssh_exec_once(host: str, username: str, password: str, command: str, env: Optional[Dict[str,str]]=None, read_timeout: int = 60) -> Tuple[int, str, str]:
    client = None
    try:
        client = _connect_ssh_with_retry(host, username, password)
        chan = client.get_transport().open_session()
        remote_cmd = _build_exec_inner(command, env)
        chan.exec_command(remote_cmd)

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

# ===== Flask =====
app = Flask(__name__)

# ===== HTML =====
INDEX_HTML_TEMPLATE = r"""
<!doctype html>
<html lang=ko data-theme="light">
<head>
  <meta charset=utf-8>
  <title>운영 모니터링</title>
  <meta name=viewport content="width=device-width, initial-scale=1">

  <!-- 스크린샷 내보내기용 html2canvas (CDN) -->
  <script src="https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js"></script>

  <style>
    :root{
      --bg:#fafafa;--fg:#1f2937;--muted:#6b7280;--border:#e5e7eb;--card:#ffffff;--shadow:rgba(0,0,0,.06);
      --badge-up:#16a34a; --badge-down:#dc2626; --badge-warn:#d97706;
      --btn:#0ea5e9; --btn-secondary:#6366f1; --btn-ghost-bg:#ffffff; --btn-ghost-fg:#0ea5e9; --btn-ghost-border:#cfe9f7;
      --table-header:#f9fafb; --code-bg:#f3f4f6;
      --console-bg:#0b1020; --console-fg:#e5e7eb; --console-border:#1f2937;
      --mark-bg:#fde68a; --mark-fg:#111827;
      --mark2-bg:#fca5a5; --mark2-fg:#111827;
      --mark3-bg:#93c5fd; --mark3-fg:#111827;

      /* 빠른 액션 버튼 색상 */
      --c-start-bg:#16a34a; --c-start-fg:#ffffff;   /* Green */
      --c-stop-bg:#dc2626;  --c-stop-fg:#ffffff;    /* Red */
      --c-kill-bg:#f59e0b;  --c-kill-fg:#111827;    /* Yellow with dark text */
      --c-log-bg:#ec4899;   --c-log-fg:#ffffff;     /* Pink */
    }
    [data-theme="dark"]{
      --bg:#0b1220;--fg:#e5e7eb;--muted:#9ca3af;--border:#1f2937;--card:#121a2b;--shadow:rgba(0,0,0,.4);
      --badge-up:#22c55e; --badge-down:#ef4444; --badge-warn:#f59e0b;
      --btn:#38bdf8; --btn-secondary:#8b5cf6; --btn-ghost-bg:#0b1220; --btn-ghost-fg:#38bdf8; --btn-ghost-border:#1f2937;
      --table-header:#0f172a; --code-bg:#0f172a;
      --console-bg:#0b1020; --console-fg:#e5e7eb; --console-border:#334155;

      --c-start-bg:#22c55e; --c-start-fg:#0b1220;
      --c-stop-bg:#ef4444;  --c-stop-fg:#0b1220;
      --c-kill-bg:#f59e0b;  --c-kill-fg:#0b1220;
      --c-log-bg:#f472b6;   --c-log-fg:#0b1220;
    }

    body{font-family:Inter,Arial,Helvetica,sans-serif;margin:20px;background:var(--bg);color:var(--fg);transition:background .2s,color .2s}
    h2{margin:0 0 10px 0;display:flex;align-items:center;gap:8px}
    .toolbar{display:flex;gap:8px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
    .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:14px;margin-bottom:18px}
    .card{background:var(--card);border:1px solid var(--border);border-radius:14px;box-shadow:0 2px 8px var(--shadow)}
    .card h3{margin:0;padding:12px 14px;border-bottom:1px solid var(--border);font-size:16px;display:flex;align-items:center;gap:8px;justify-content:space-between}
    .card .content{padding:12px 14px}
    .badge{display:inline-block;padding:6px 10px;border-radius:999px;color:#fff;font-weight:bold}
    .up{background:var(--badge-up)} .down{background:var(--badge-down)} .warn{background:var(--badge-warn)}
    table{width:100%;border-collapse:collapse}
    th,td{border:1px solid var(--border);padding:6px 8px;font-size:12px;vertical-align:top}
    th{background:var(--table-header)}
    pre{white-space:pre-wrap;margin:0}
    .muted{color:var(--muted);font-size:12px}
    code{background:var(--code-bg);border:1px solid var(--border);padding:1px 4px;border-radius:4px}
    button{padding:6px 10px;border:1px solid var(--border);border-radius:8px;background:var(--btn);color:#fff;cursor:pointer}
    button.secondary{background:var(--btn-secondary)}
    button.ghost{background:var(--btn-ghost-bg);color:var(--btn-ghost-fg);border-color:var(--btn-ghost-border)}
    button.small{padding:4px 6px;font-size:11px}
    button:hover{filter:brightness(0.97)}
    a.btn{padding:4px 8px;border:1px solid var(--btn-ghost-border);border-radius:8px;background:#e0f2fe;color:#0369a1;text-decoration:none}
    .row-actions{display:flex;gap:8px;align-items:center}
    .clickable{cursor:pointer;text-decoration:underline;color:#38bdf8}
    .modal{position:fixed;inset:0;background:rgba(0,0,0,.45);display:none;align-items:center;justify-content:center;z-index:9999}
    .modal .box{background:var(--card);max-width:1100px;width:96%;max-height:92vh;overflow:auto;border-radius:16px;box-shadow:0 10px 30px rgba(0,0,0,.3);border:1px solid var(--border)}
    .modal header{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;border-bottom:1px solid var(--border)}
    .modal .body{padding:12px 16px}
    .close{cursor:pointer;border:none;background:#ef4444;color:#fff;border-radius:8px;padding:6px 10px}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
    .kpi{background:var(--table-header);border:1px solid var(--border);border-radius:12px;padding:10px}
    .kpi h5{margin:0 0 6px 0;font-size:13px;color:var(--fg)}
    .kpi .v{font-size:16px;font-weight:bold}
    .section{margin-top:14px}
    .section h4{margin:0 0 8px 0}
    .pill{display:inline-block;background:#e0f2fe;color:#0369a1;border-radius:999px;padding:2px 8px;margin:2px 6px 2px 0;font-size:12px;border:1px solid #bae6fd}
    .console{background:var(--console-bg);color:var(--console-fg);border-radius:12px;border:1px solid var(--console-border);padding:10px;font-family:ui-monospace, SFMono-Regular, Menlo, monospace;font-size:12px;min-height:200px;max-height:420px;overflow:auto}
    .btns{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:8px}
    .tabs{display:flex;gap:8px;margin:10px 0}
    .tab{padding:6px 10px;border-radius:8px;border:1px solid var(--border);background:var(--btn-ghost-bg);color:var(--fg);cursor:pointer}
    .tab.active{background:var(--btn);color:#fff;border-color:var(--btn)}
    .flex{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
    .select{padding:6px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--fg)}
    input[type="text"]{padding:6px 8px;border:1px solid var(--border);border-radius:8px;background:var(--card);color:var(--fg)}
    /* 상태 요약 헤더바 */
    .summary{display:flex;gap:8px;align-items:center;background:var(--card);border:1px solid var(--border);padding:8px 12px;border-radius:10px}
    .summary .chip{display:inline-flex;align-items:center;gap:6px;padding:4px 8px;border-radius:999px;border:1px solid var(--border);background:var(--table-header);font-size:12px}
    /* 로그 하이라이트 */
    mark.hl1{background:var(--mark-bg);color:var(--mark-fg);padding:0 2px;border-radius:3px}
    mark.hl2{background:var(--mark2-bg);color:var(--mark2-fg);padding:0 2px;border-radius:3px}
    mark.hl3{background:var(--mark3-bg);color:var(--mark3-fg);padding:0 2px;border-radius:3px}
    .loghtml{font-family:ui-monospace, SFMono-Regular, Menlo, monospace;font-size:12px;white-space:pre-wrap}

    /* 액션 버튼 색상 클래스 (퀵바/팝업 공용) */
    .btn-start{ background:var(--c-start-bg); color:var(--c-start-fg); border-color:transparent; }
    .btn-stop{  background:var(--c-stop-bg);  color:var(--c-stop-fg);  border-color:transparent; }
    .btn-kill{  background:var(--c-kill-bg);  color:var(--c-kill-fg);  border-color:transparent; }
    .btn-log{   background:var(--c-log-bg);   color:var(--c-log-fg);   border-color:transparent; }
  </style>
</head>
<body>
  <h2>운영 모니터링</h2>
  <div class="toolbar">
    <div class="summary" id="summaryBar">
      <span class="chip">정상 <strong id="sumUp">0</strong></span>
      <span class="chip">경고 <strong id="sumWarn">0</strong></span>
      <span class="chip">중지 <strong id="sumDown">0</strong></span>
    </div>
    <div class="muted" style="margin-left:8px">자동 수집 — WAS: 30초, OOM: 30초, Top SQL: 5분</div>
    <div style="flex:1"></div>
    <button class="ghost" onclick="downloadScreenshot()" title="화면을 PNG로 저장">스크린샷 내보내기</button>
    <button class="ghost" onclick="toggleTheme()" title="다크/라이트 전환">테마 전환</button>
  </div>

  <div class="tabs">
    <button class="tab active" id="tabDash" onclick="switchTab('dash')">대시보드</button>
    <button class="tab" id="tabLogs" onclick="switchTab('logs')">로그 뷰어</button>
  </div>

  <!-- ========= 대시보드 ========= -->
  <div id="viewDash">
    <div class="cards">
      <div class=card>
        <h3>
          <span>WAS 상태</span>
          <div class="row-actions">
            <button class="ghost" onclick="refreshStatus()">즉시수집</button>
          </div>
        </h3>
        <div class=content>
          <div class=muted>이름 클릭 → 제어 팝업 / 우측 <b>빠른 액션</b> 버튼</div>
          <div style="overflow:auto;margin-top:8px">
            <table id=wasTable>
              <thead>
                <tr><th>이름</th><th>URL</th><th>상태</th><th>HTTP</th><th>체크시각</th><th>오류</th><th>액션</th></tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </div>
      </div>

      <div class=card>
        <h3>
          <span>Out Of Memory 감지</span>
          <div class="row-actions">
            <button class="ghost" onclick="refreshOom()">즉시수집</button>
          </div>
        </h3>
        <div class=content>
          <div style="overflow:auto;margin-top:8px">
            <table id=oomTable>
              <thead>
                <tr><th>이름</th><th>로그 경로</th><th>최근 OOM</th><th>스니펫</th><th>체크시각</th><th>오류</th></tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </div>
      </div>
    </div>

    <div class=card>
      <h3>
        <span>최근 5분 Top SQL (상위 5)</span>
        <div class="row-actions">
          <button class="ghost" onclick="refreshTop()">즉시수집</button>
        </div>
      </h3>
      <div class=content>
        <div class=muted id=topUpdated>로드 중…</div>
        <div style=overflow:auto>
          <table id=topTable>
            <thead>
              <tr><th>SQL_ID</th><th>EXEC</th><th>TOTAL(s)</th><th>AVG(s)</th><th>BUF_GETS</th><th>DISK_READS</th><th>LAST_ACTIVE</th><th>SQL_TEXT</th></tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <!-- ========= 로그 뷰어(폴링 + 하이라이트 프로필) ========= -->
  <div id="viewLogs" style="display:none">
    <div class="card">
      <h3>
        <span>로그 뷰어 (SSH 단발 tail -n, 폴링)</span>
        <div class="row-actions">
          <button class="ghost" onclick="clearLogConsole()">콘솔 지우기</button>
        </div>
      </h3>
      <div class="content">
        <div class="flex" style="margin-bottom:8px">
          <label>WAS:</label>
          <select id="logWas" class="select">
            <option value="was1-1">was1-1</option>
            <option value="was1-2">was1-2</option>
            <option value="was2-1">was2-1</option>
            <option value="was2-2">was2-2</option>
          </select>
          <label>라인:</label>
          <input type="text" id="logLines" value="200" style="width:80px" />
          <label>필터(포함):</label>
          <input type="text" id="logFilter" placeholder="키워드(옵션)" />
          <label>하이라이트 프로필:</label>
          <select id="hlProfile" class="select">
            <option value="none">기본(없음)</option>
            <option value="oom">OOM 패턴</option>
            <option value="ora">Oracle 에러(ORA-xxxxx)</option>
            <option value="err">에러/예외 키워드</option>
            <option value="mix">혼합(ORA+OOM+ERROR)</option>
          </select>
          <button onclick="startLogPolling()">시작</button>
          <button class="secondary" onclick="stopLogPolling()">중지</button>
        </div>
        <div class="muted" id="logInfo">준비됨</div>
        <div class="console"><div id="logHtml" class="loghtml"></div></div>
      </div>
    </div>
  </div>

  <!-- SQL 상세 모달 -->
  <div class=modal id=sqlModal>
    <div class=box>
      <header>
        <strong id=sqlTitle>SQL 상세</strong>
        <button class=close onclick="closeSql()">닫기</button>
      </header>
      <div class=body>
        <div class="grid">
          <div class=kpi><h5>EXECUTIONS</h5><div class=v id=k_exec>0</div></div>
          <div class=kpi><h5>AVG ELAPSED (s)</h5><div class=v id=k_avg>0</div></div>
          <div class=kpi><h5>TOTAL ELAPSED (s)</h5><div class=v id=k_total>0</div></div>
          <div class=kpi><h5>BUFFER GETS</h5><div class=v id=k_gets>0</div></div>
          <div class=kpi><h5>DISK READS</h5><div class=v id=k_reads>0</div></div>
          <div class=kpi><h5>LAST ACTIVE</h5><div class=v id=k_last>-</div></div>
        </div>
        <div class="section">
          <h4>리스크 요약</h4>
          <div id=sqlRiskPills></div>
        </div>
        <div class="section">
          <h4>SQL 텍스트</h4>
          <pre id=sqlText></pre>
        </div>
        <div class="section">
          <h4>실행계획</h4>
          <pre id=sqlPlan></pre>
        </div>
      </div>
    </div>
  </div>

  <!-- WAS 제어 모달 -->
  <div class=modal id=wasModal>
    <div class=box>
      <header>
        <strong id=wasTitle>WAS 제어</strong>
        <div style="display:flex;gap:8px;align-items:center">
          <button class="ghost" onclick="clearConsole()">콘솔 지우기</button>
          <button class=close onclick="closeWas()">닫기</button>
        </div>
      </header>
      <div class=body>
        <div class="section">
          <div class="btns">
            <button class="btn-stop"  onclick="runAction('STOP')">STOP</button>
            <button class="btn-start" onclick="runAction('START')">START</button>
            <button class="btn-kill"  onclick="runAction('KILL')">KILL</button>
            <!-- LOG: 실시간 스트림 시작/중지 -->
            <button class="btn-log"   onclick="startModalLogStream()">LOG 시작</button>
            <button class="ghost"     onclick="stopModalLogStream()">LOG 중지</button>
          </div>
          <div class="muted" id="wasCmdInfo">준비됨</div>
          <div class="console" id="sshConsole"></div>
        </div>
      </div>
    </div>
  </div>

<script>
async function jget(u){ const r = await fetch(u, {cache:'no-store'}); return r.json(); }

/* 테마 */
function applyTheme(theme){ document.documentElement.setAttribute('data-theme', theme); localStorage.setItem('theme', theme); }
function toggleTheme(){ const cur = document.documentElement.getAttribute('data-theme') || 'light'; applyTheme(cur === 'light' ? 'dark' : 'light'); }
(function(){ const saved = localStorage.getItem('theme') || 'light'; applyTheme(saved); })();

/* 탭 */
function switchTab(which){
  document.getElementById('tabDash').classList.toggle('active', which==='dash');
  document.getElementById('tabLogs').classList.toggle('active', which==='logs');
  document.getElementById('viewDash').style.display = (which==='dash' ? '' : 'none');
  document.getElementById('viewLogs').style.display = (which==='logs' ? '' : 'none');
}

/* 상태 요약 헤더바 업데이트 */
function updateSummaryBar(wasJson, oomJson){
  const up   = (wasJson.list||[]).filter(x=>x.wasUp).length;
  const down = (wasJson.list||[]).filter(x=>!x.wasUp).length;
  const warn = (oomJson.list||[]).filter(x=>!!x.lastOomAt).length;
  document.getElementById('sumUp').textContent   = up;
  document.getElementById('sumDown').textContent = down;
  document.getElementById('sumWarn').textContent = warn;
}

/* 스크린샷 내보내기 */
async function downloadScreenshot(){
  try{
    const canvas = await html2canvas(document.body, {useCORS:true, backgroundColor:null});
    const url = canvas.toDataURL("image/png");
    const a = document.createElement('a');
    const ts = new Date().toISOString().replace(/[:.]/g,'-');
    a.href = url; a.download = `monitoring-${ts}.png`;
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
  }catch(e){ alert('스크린샷 실패: '+e); }
}

/* 대시보드 */
let currentWas = null;
let es = null;                 // STOP/START/KILL SSE
let esLog = null;              // LOG SSE (팝업)
let logPollTimer = null;       // 로그 뷰어 탭 폴링
let lastLogRaw = "";           // 로그 뷰어 탭 버퍼

/* 빠른 액션 퀵바 */
function renderWasTable(list){
  const tb = document.querySelector('#wasTable tbody'); tb.innerHTML = '';
  (list||[]).forEach(x=>{
    const badge = `<span class="badge ${x.wasUp?'up':'down'}">${x.wasUp?'정상':'중지'}</span>`;
    const name = `<span class="clickable" onclick="openWas('${x.name}')">${x.name}</span>`;
    const quick =
      `<div class="row-actions">
        <button class="small btn-start" onclick="quickAction('${x.name}','START')">START</button>
        <button class="small btn-stop"  onclick="quickAction('${x.name}','STOP')">STOP</button>
        <button class="small btn-kill"  onclick="quickAction('${x.name}','KILL')">KILL</button>
        <button class="small btn-log"   onclick="quickAction('${x.name}','LOG')">LOG</button>
      </div>`;
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${name}</td><td><code>${x.url}</code></td><td>${badge}</td>
                    <td>${x.httpCode||''}</td><td>${x.checked||''}</td><td>${x.error||''}</td><td>${quick}</td>`;
    tb.appendChild(tr);
  });
}
function quickAction(was, action){
  currentWas = was;
  document.getElementById('wasTitle').textContent = `WAS 제어 — ${was}`;
  clearConsole();
  document.getElementById('wasModal').style.display='flex';
  if(action === 'LOG'){
    startModalLogStream();  // ★ 퀵바 LOG → 실시간 스트림 시작
  }else{
    document.getElementById('wasCmdInfo').textContent = `실행 중: ${was} - ${action}`;
    runAction(action);
  }
}

async function loadStatus(force=false){
  try{
    const j = await jget('/api/status' + (force?'?force=1':''));    
    window.__lastStatus = j;
    renderWasTable(j.list||[]);
  }catch(e){ console.error(e); }
}
async function loadOom(force=false){
  try{
    const j = await jget('/api/oom' + (force?'?force=1':''));    
    window.__lastOom = j;
    const tb = document.querySelector('#oomTable tbody'); tb.innerHTML = '';
    (j.list||[]).forEach(x=>{
      const tr = document.createElement('tr');
      const last = x.lastOomAt ? `<span class="badge warn">발견</span> ${x.lastOomAt}` : '없음';
      const snippet = (x.lastOomLine||'').slice(0,150);
      tr.innerHTML = `<td>${x.name}</td><td><code>${x.path}</code></td><td>${last}</td><td><pre>${snippet}</pre></td><td>${x.checked||''}</td><td>${x.error||''}</td>`;
      tb.appendChild(tr);
    });
    if(window.__lastStatus){ updateSummaryBar(window.__lastStatus, j); }
  }catch(e){ console.error(e); }
}
async function loadTop(force=false){
  try{
    const j = await jget('/api/top-sql' + (force?'?force=1':''));    
    document.getElementById('topUpdated').textContent = `Top SQL 스냅샷: ${j.updated || '-'}  (mode: ${j.mode||'unknown'})`;
    const tb = document.querySelector('#topTable tbody'); tb.innerHTML='';
    (j.rows||[]).forEach(x=>{
      const tr = document.createElement('tr');
      const sqlIdLink = x.sql_id ? `<a href="#" onclick="openSql('${x.sql_id}');return false;">${x.sql_id}</a>` : '';
      tr.innerHTML = `<td>${sqlIdLink}</td><td>${x.executions||''}</td>
                      <td>${x.total_elapsed_sec||''}</td><td>${x.avg_elapsed_sec||''}</td>
                      <td>${x.buffer_gets||''}</td><td>${x.disk_reads||''}</td>
                      <td>${x.last_active_time||''}</td><td><pre>${(x.sql_text||'').slice(0,600)}</pre></td>`;
      tb.appendChild(tr);
    });
  }catch(e){ console.error(e); }
}
function refreshStatus(){ loadStatus(true); }
function refreshOom(){ loadOom(true); }
function refreshTop(){ loadTop(true); }

/* SQL 상세 */
async function openSql(sqlId){
  try{
    const j = await jget('/api/sql-detail?sql_id='+encodeURIComponent(sqlId));
    document.getElementById('sqlTitle').textContent = `SQL 상세 - ${sqlId}`;
    if(j.error){
      document.getElementById('sqlRiskPills').innerHTML = '';
      document.getElementById('sqlText').textContent = j.error;
      document.getElementById('sqlPlan').textContent = '';
      document.getElementById('k_exec').textContent = '0';
      document.getElementById('k_avg').textContent = '0';
      document.getElementById('k_total').textContent = '0';
      document.getElementById('k_gets').textContent = '0';
      document.getElementById('k_reads').textContent = '0';
      document.getElementById('k_last').textContent = '-';
    }else{
      const s = j.sql||{}; const r = j.risk||{};
      document.getElementById('k_exec').textContent = s.executions||'0';
      document.getElementById('k_avg').textContent = s.avg_elapsed_sec||'0';
      document.getElementById('k_total').textContent = s.total_elapsed_sec||'0';
      document.getElementById('k_gets').textContent = s.buffer_gets||'0';
      document.getElementById('k_reads').textContent = s.disk_reads||'0';
      document.getElementById('k_last').textContent = s.last_active_time||'-';
      const pills = (r.flags||[]).map(t=>`<span class=pill>${t}</span>`).join('') || '<span class=pill>특이 리스크 없음</span>';
      document.getElementById('sqlRiskPills').innerHTML = pills;
      document.getElementById('sqlText').textContent = s.sql_text||'';
      document.getElementById('sqlPlan').textContent = j.plan||'';
    }
    document.getElementById('sqlModal').style.display='flex';
  }catch(e){ console.error(e); }
}
function closeSql(){ document.getElementById('sqlModal').style.display='none'; }

/* WAS 제어 모달 */
function openWas(name){
  currentWas = name;
  stopModalLogStream();
  document.getElementById('wasTitle').textContent = `WAS 제어 — ${name}`;
  document.getElementById('wasCmdInfo').textContent = '준비됨';
  clearConsole();
  document.getElementById('wasModal').style.display='flex';
}
function closeWas(){
  if(es){ es.close(); es=null; }
  stopModalLogStream();
  document.getElementById('wasModal').style.display='none';
}
function clearConsole(){ document.getElementById('sshConsole').textContent = ''; }
function appendConsole(t){
  const c = document.getElementById('sshConsole');
  c.textContent += t;
  c.scrollTop = c.scrollHeight;
}

/* STOP/START/KILL = SSE */
function runAction(action){
  if(!currentWas) return;
  stopModalLogStream(); // 액션 시 LOG 스트림 중지
  if(action === 'LOG'){ startModalLogStream(); return; }
  if(es){ es.close(); es=null; }
  const url = `/api/ssh/stream?was=${encodeURIComponent(currentWas)}&action=${encodeURIComponent(action)}`;
  document.getElementById('wasCmdInfo').textContent = `실행 중: ${currentWas} - ${action}`;
  es = new EventSource(url);
  es.onmessage = (ev)=>{ appendConsole(ev.data + "\n"); };
  es.onerror = ()=>{ appendConsole("[SSE] 에러 또는 종료\n"); es.close(); es=null; refreshStatus(); };
}

/* ===================== 팝업 LOG: 실시간 SSE 스트림 ===================== */
function startModalLogStream(lines=200){
  if(!currentWas) return;
  stopModalLogStream();
  const url = `/api/ssh/logstream?was=${encodeURIComponent(currentWas)}&lines=${lines}`;
  document.getElementById('wasCmdInfo').textContent = `실행 중: ${currentWas} - LOG 스트림 (tail -n ${lines} -F)`;
  esLog = new EventSource(url);
  // 서버는 1줄 또는 블록 단위로 data를 보냄
  esLog.onmessage = (ev)=>{ appendConsole(ev.data + "\n"); };
  esLog.onerror = ()=>{ appendConsole("[SSE] 로그 스트림 종료 또는 에러\n"); stopModalLogStream(); };
}
function stopModalLogStream(){
  if(esLog){ esLog.close(); esLog=null; document.getElementById('wasCmdInfo').textContent = "LOG 중지됨"; }
}

/* ===================== 로그 뷰어(탭) 폴링 + 하이라이트 ===================== */
function clearLogConsole(){ lastLogRaw = ""; renderLogHtml(); }
function escapeHtml(s){ return s.replace(/[&<>"']/g, m=>({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }[m])); }
function getHighlightRegexes(profile){
  switch(profile){
    case 'oom': return [{re: /(OutOfMemoryError|Java heap space|GC overhead limit exceeded|Killed process)/gi, cls:'hl1'}];
    case 'ora': return [{re: /(ORA-\d{5}:[^\n]*)/g, cls:'hl2'}];
    case 'err': return [{re: /\b(ERROR|Exception|SEVERE|FATAL)\b/gi, cls:'hl3'}];
    case 'mix': return [
      {re: /(ORA-\d{5}:[^\n]*)/g, cls:'hl2'},
      {re: /(OutOfMemoryError|Java heap space|GC overhead limit exceeded|Killed process)/gi, cls:'hl1'},
      {re: /\b(ERROR|Exception|SEVERE|FATAL|Caused)\b/gi, cls:'hl3'}
    ];
    default: return [];
  }
}
function highlightHtml(html, profile){
  const rules = getHighlightRegexes(profile);
  if(rules.length===0) return html;
  let out = html;
  rules.forEach(rule=>{
    out = out.replace(rule.re, (m)=>`<mark class="${rule.cls}">${m}</mark>`);
  });
  return out;
}
function renderLogHtml(){
  const cont = document.getElementById('logHtml');
  const prof = document.getElementById('hlProfile').value;
  const filter = (document.getElementById('logFilter').value || '').toLowerCase();
  let text = lastLogRaw || "";
  if(filter){
    const keep = text.split('\n').filter(line => line.toLowerCase().includes(filter)).join('\n');
    text = keep;
  }
  let html = escapeHtml(text);
  html = highlightHtml(html, prof);
  cont.innerHTML = html;
  cont.parentElement.scrollTop = cont.parentElement.scrollHeight;
}
async function fetchLogOnce(){
  const was = document.getElementById('logWas').value;
  const lines = parseInt(document.getElementById('logLines').value || '200', 10);
  try{
    const r = await fetch(`/api/ssh/logview?was=${encodeURIComponent(was)}&lines=${lines}`, {cache:'no-store'});
    const j = await r.json();
    document.getElementById('logInfo').textContent = `호스트: ${j.host}, 경로: ${j.path}, 라인: ${j.lines}, exit=${j.exit}`;
    let out = "";
    if(j.stderr){ out += "[stderr] " + j.stderr + "\n"; }
    if(j.stdout){ out += j.stdout + (j.stdout.endsWith("\n")?"":"\n"); }
    lastLogRaw = out;
    renderLogHtml();
  }catch(e){
    document.getElementById('logInfo').textContent = `오류: ${e}`;
  }
}
function startLogPolling(){
  stopLogPolling();
  document.getElementById('logInfo').textContent = "폴링 시작…";
  fetchLogOnce();
  logPollTimer = setInterval(fetchLogOnce, 3000);
}
function stopLogPolling(){
  if(logPollTimer){ clearInterval(logPollTimer); logPollTimer = null; }
  document.getElementById('logInfo').textContent = "중지됨";
}

/* 최초 로드 + 자동 주기 */
loadStatus(); loadOom(); loadTop();
setInterval(()=>loadStatus(false), 30000);
setInterval(()=>loadOom(false),    30000);
setInterval(()=>loadTop(false),    60000);
</script>
</body>
</html>
"""

# ===== 라우팅 =====
@app.get('/')
def index() -> Response:
    html = INDEX_HTML_TEMPLATE
    return Response(html, mimetype='text/html; charset=utf-8')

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

@app.get('/api/sql-detail')
def api_sql_detail() -> Response:
    sql_id = (request.args.get('sql_id') or '').strip()
    if not sql_id:
        return Response(json.dumps({'error':'sql_id가 필요합니다.'}, ensure_ascii=False), mimetype='application/json; charset=utf-8')
    data = get_sql_detail(sql_id)
    return Response(json.dumps(data, ensure_ascii=False), mimetype='application/json; charset=utf-8')

# WAS 액션 맵 (참고: LOG는 스트림에서 tail -F 사용)
WAS_ACTIONS: Dict[str, Dict[str, str]] = {
    'was1-1': {
        'STOP': '/sw/weblogic/domains/InnosDomain/stopInnosMS1.sh',
        'START': '/sw/weblogic/domains/InnosDomain/startInnosMS1.sh',
        'KILL': '/sw/weblogic/domains/InnosDomain/killInnosMS1.sh',
        'LOG':  '/sw/weblogic/domains/InnosDomain/logMS1.sh',
    },
    'was1-2': {
        'STOP': '/sw/weblogic/domains/InnosDomain/stopInnosMS2.sh',
        'START': '/sw/weblogic/domains/InnosDomain/startInnosMS2.sh',
        'KILL': '/sw/weblogic/domains/InnosDomain/killInnosMS2.sh',
        'LOG':  '/sw/weblogic/domains/InnosDomain/logMS2.sh',
    },
    'was2-1': {
        'STOP': '/sw/weblogic/domains/InnosDomain/stopInnosMS1.sh',
        'START': '/sw/weblogic/domains/InnosDomain/startInnosMS1.sh',
        'KILL': '/sw/weblogic/domains/InnosDomain/killInnosMS1.sh',
        'LOG':  '/sw/weblogic/domains/InnosDomain/logMS1.sh',
    },
    'was2-2': {
        'STOP': '/sw/weblogic/domains/InnosDomain/stopInnosMS2.sh',
        'START': '/sw/weblogic/domains/InnosDomain/startInnosMS2.sh',
        'KILL': '/sw/weblogic/domains/InnosDomain/killInnosMS2.sh',
        'LOG':  '/sw/weblogic/domains/InnosDomain/logMS2.sh',
    },
}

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
    if action not in ('STOP','START','KILL'):
        abort(400, 'SSE 지원은 STOP/START/KILL 만 허용합니다.')
    cmd = WAS_ACTIONS[was][action]
    host = host_for_was(was)

    def event_stream():
        if paramiko is None:
            yield "data: paramiko 미설치\n\n"; return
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
                    pending += data; moved=True
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        s = _b2s(line)
                        yield f"data: {s}\n\n"
                if chan.recv_stderr_ready():
                    err = chan.recv_stderr(BUFSIZE)
                    if err:
                        s = _b2s(err)
                        yield f"data: [stderr] {s}\n\n"; moved=True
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

    headers = {'Content-Type': 'text/event-stream; charset=utf-8','Cache-Control':'no-cache','X-Accel-Buffering':'no'}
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
            # tail -n {lines} -F (로그 로테이션 대응)
            cwd = os.path.dirname(log_path)
            base = os.path.basename(log_path)
            inner = f"cd {shlex.quote(cwd)} && if [ -f {shlex.quote(base)} ]; then tail -n {int(lines)} -F {shlex.quote(base)}; else echo '로그 파일이 없습니다: {base}'; fi"
            remote_cmd = f"bash -lc {shlex.quote(inner)}"
            chan.exec_command(remote_cmd)

            BUFSIZE = 1024
            pending = b""
            # 최초 안내 줄
            yield f"data: [LOG STREAM] host={host} file={log_path}\n\n"
            while True:
                moved = False
                if chan.recv_ready():
                    data = chan.recv(BUFSIZE)
                    if not data: break
                    pending += data; moved=True
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        s = _b2s(line)
                        yield f"data: {s}\n\n"
                if chan.recv_stderr_ready():
                    err = chan.recv_stderr(BUFSIZE)
                    if err:
                        s = _b2s(err)
                        yield f"data: [stderr] {s}\n\n"; moved=True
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

    headers = {'Content-Type': 'text/event-stream; charset=utf-8','Cache-Control':'no-cache','X-Accel-Buffering':'no'}
    return Response(event_stream(), headers=headers)

# 로그 뷰어 — 단발 tail -n N (뷰어 탭 폴링 유지)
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

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=APP_PORT, debug=False)
