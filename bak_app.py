# app.py — Flask 단일 파일 대시보드 (python-oracledb 버전)
# - 단일 파일 실행, Flask + requests + oracledb + python-dotenv
# - HTML은 토큰 치환 방식으로 삽입(중괄호 충돌 방지)
# - 개선: Top SQL 자동 갱신 신뢰성 (브라우저 60초 폴링 + 서버 캐시 TTL 5분)
# - 기능: SQL_ID 클릭 시 팝업 UI(그리드 카드형)로 SQL/PLAN/리스크 보기
# - 제외: 특정 프로시저 문자열(SQL_TEXT): SP_AUTO_RT_SAVE, SP_SEARCH_RT_CHECK

from __future__ import annotations
import os
import time
import json
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

import requests
from flask import Flask, Response, request

# ===== .env 로드 =====
try:
    from dotenv import load_dotenv  # type: ignore
    load_dotenv()
except Exception:
    pass

# ===== Oracle 드라이버(oracledb) 설정 =====
try:
    import oracledb  # python-oracledb
except Exception:
    oracledb = None  # type: ignore

# ===== 설정 로드 =====
APP_PORT = int(os.getenv('APP_PORT', '8088'))
TZ = timezone(timedelta(hours=9))

# WAS 헬스 URL들
WAS_HEALTH_URLS = [
    { 'name': 'was1-1', 'url': 'http://121.166.162.31:8001/index_innos_new_test.jsp' },
    { 'name': 'was1-2', 'url': 'http://121.166.162.31:8002/index_innos_new_test.jsp' },
    { 'name': 'was2-1', 'url': 'http://121.166.162.32:8001/index_innos_new_test.jsp' },
    { 'name': 'was2-2', 'url': 'http://121.166.162.32:8002/index_innos_new_test.jsp' },
]

# OOM 로그 경로들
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

# 주기(초) — Top SQL 5분으로 단축
HEALTH_INTERVAL = int(os.getenv('HEALTH_INTERVAL_SEC', '30'))   # WAS 상태 30초
OOM_INTERVAL    = int(os.getenv('OOM_INTERVAL_SEC', '30'))      # OOM 30초
TOP_INTERVAL    = int(os.getenv('TOPSQL_INTERVAL_SEC', str(5*60)))  # Top SQL 5분(300초)

# ===== 상태 캐시 =====
cache: Dict[str, Any] = {
    'was':    {'ts': 0, 'data': None},   # data: { list: [...], overallUp: bool, checked: iso }
    'oom':    {'ts': 0, 'data': None},   # data: { list: [...], checked: iso }
    'top':    {'ts': 0, 'data': None},   # data: { updated, rows, mode, error? }
}

# ===== 유틸 =====
def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec='seconds')

# 파일에서 마지막 N 라인 읽기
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
            chunk = f.read(read_size)
            data[:0] = chunk
            lines_found = data.count(b'\n')
    text = data.decode('utf-8', errors='ignore')
    lines = text.splitlines()
    return lines[-max_lines:]

# ===== (2) WAS 헬스 체크 =====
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

# ===== (3) OOM 로그 체크 =====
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

# ===== (1) 최근 5분 Top SQL 5개 (특정 SQL_TEXT 제외) =====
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

# oracledb 초기화 (11g 호환: Thick 우선)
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
    # 서버 캐시 TTL 5분 — 브라우저는 60초마다 호출하여 TTL 만료 직후 자동 갱신 보장
    if (not force) and time.time() - cache['top']['ts'] < TOP_INTERVAL and cache['top']['data']:
        return cache['top']['data']

    if oracledb is None:
        data = {'updated': now_iso(), 'rows': [], 'error': 'python-oracledb 미설치'}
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

# ===== SQL 상세 (SQL 텍스트/플랜/리스크) =====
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
    if avg > 1.0:
        flags.append('평균 수행시간이 1초 초과')
    if gets > 1_000_000:
        flags.append('버퍼 접근량이 매우 높음')
    if reads > 100_000:
        flags.append('디스크 읽기량이 매우 높음')
    if execs == 0 and (gets>0 or reads>0):
        flags.append('통계 불일치 가능')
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
            # 1) v$sql에서 기본 통계/텍스트
            cur.execute(
                """
                SELECT s.sql_id,
                       SUBSTR(s.sql_text,1,4000) sql_text,
                       s.executions,
                       ROUND(s.elapsed_time/1e6,2) total_elapsed_sec,
                       ROUND(CASE WHEN s.executions>0 THEN (s.elapsed_time/1e6)/s.executions END,3) avg_elapsed_sec,
                       s.buffer_gets, s.disk_reads, s.last_active_time
                  FROM v$sql s
                 WHERE s.sql_id = :sql_id
                 ORDER BY s.last_active_time DESC
                """, { 'sql_id': sql_id }
            )
            row = cur.fetchone()
            if not row:
                return {'error': '해당 SQL_ID를 v$sql에서 찾을 수 없습니다.'}
            cols = [d[0].lower() for d in cur.description]
            sql_row = dict(zip(cols, row))
            # 2) 실행계획: DBMS_XPLAN.DISPLAY_CURSOR (권한 필요)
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
            # 최종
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

# ===== Flask 앱 =====
app = Flask(__name__)

# 토큰 치환용 템플릿 (그리드 카드형 모달 UI + 버튼/즉시 수집)
INDEX_HTML_TEMPLATE = r"""
<!doctype html>
<html lang=ko>
<head>
  <meta charset=utf-8>
  <title>운영 모니터링</title>
  <meta name=viewport content="width=device-width, initial-scale=1">
  <style>
    body{font-family:Arial,Helvetica,sans-serif;margin:20px;background:#fafafa;color:#222}
    .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:14px;margin-bottom:18px}
    .card{background:#fff;border:1px solid #e5e7eb;border-radius:14px;box-shadow:0 2px 6px rgba(0,0,0,.04)}
    .card h3{margin:0;padding:12px 14px;border-bottom:1px solid #f0f0f0;font-size:16px}
    .card .content{padding:12px 14px}
    .badge{display:inline-block;padding:6px 10px;border-radius:999px;color:#fff;font-weight:bold}
    .up{background:#2e7d32} .down{background:#c62828} .warn{background:#ef6c00}
    table{width:100%;border-collapse:collapse}
    th,td{border:1px solid #eee;padding:6px 8px;font-size:12px;vertical-align:top}
    th{background:#f9fafb}
    pre{white-space:pre-wrap;margin:0}
    .muted{color:#666;font-size:12px}
    code{background:#f3f4f6;border:1px solid #e5e7eb;padding:1px 4px;border-radius:4px}
    button{padding:6px 10px;border:1px solid #ddd;border-radius:8px;background:#0ea5e9;color:#fff;cursor:pointer}
    button:hover{filter:brightness(0.95)}
    /* 모달 */
    .modal{position:fixed;inset:0;background:rgba(0,0,0,.45);display:none;align-items:center;justify-content:center;z-index:9999}
    .modal .box{background:#fff;max-width:1100px;width:96%;max-height:92vh;overflow:auto;border-radius:16px;box-shadow:0 10px 30px rgba(0,0,0,.3)}
    .modal header{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;border-bottom:1px solid #eee}
    .modal .body{padding:12px 16px}
    .close{cursor:pointer;border:none;background:#ef4444;color:#fff;border-radius:8px;padding:6px 10px}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
    .kpi{background:#f9fafb;border:1px solid #e5e7eb;border-radius:12px;padding:10px}
    .kpi h5{margin:0 0 6px 0;font-size:13px;color:#444}
    .kpi .v{font-size:16px;font-weight:bold}
    .section{margin-top:14px}
    .section h4{margin:0 0 8px 0}
    .pill{display:inline-block;background:#e0f2fe;color:#0369a1;border-radius:999px;padding:2px 8px;margin:2px 6px 2px 0;font-size:12px;border:1px solid #bae6fd}
  </style>
</head>
<body>
  <h2>운영 모니터링</h2>
  <div class="muted">자동 수집 주기 — WAS: 30초, OOM: 30초, Top SQL: 5분 (브라우저는 60초마다 확인하여 TTL 만료 직후 자동 갱신)</div>

  <div class="cards">
    <div class=card>
      <h3>WAS 상태 <button onclick="refreshStatus()">WAS 즉시수집</button></h3>
      <div class=content>
        <div class=muted>체크 대상: was1-1, was1-2, was2-1, was2-2</div>
        <div style="margin:8px 0">전체 상태: <span id=overallBadge class=badge>조회중…</span></div>
        <div class=muted id=wasUpdated></div>
        <div style="overflow:auto;margin-top:8px">
          <table id=wasTable>
            <thead>
              <tr><th>이름</th><th>URL</th><th>상태</th><th>HTTP</th><th>체크시각</th><th>오류</th></tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
    </div>

    <div class=card>
      <h3>Out Of Memory 감지 <button onclick="refreshOom()">OOM 즉시수집</button></h3>
      <div class=content>
        <div class=muted>대상 로그: was1-1, was1-2, was2-1, was2-2</div>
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
    <h3>최근 5분 Top SQL (상위 5) <button onclick="refreshTop()">Top SQL 즉시수집</button></h3>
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

  <!-- SQL 상세 모달 (카드형 그리드 UI) -->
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

<script>
async function jget(u){ const r = await fetch(u, {cache:'no-store'}); return r.json(); }

async function loadStatus(force=false){
  try{
    const j = await jget('/api/status' + (force?'?force=1':''));
    const overall = document.getElementById('overallBadge');
    overall.className = 'badge ' + (j.overallUp ? 'up':'down');
    overall.textContent = j.overallUp ? '일부/전체 정상' : '전체 중지/접속불가';
    document.getElementById('wasUpdated').textContent = `WAS 전체 체크: ${j.checked || '-'}`;
    const tb = document.querySelector('#wasTable tbody'); tb.innerHTML = '';
    (j.list||[]).forEach(x=>{
      const tr = document.createElement('tr');
      const badge = `<span class="badge ${x.wasUp?'up':'down'}">${x.wasUp?'정상':'중지'}</span>`;
      tr.innerHTML = `<td>${x.name}</td><td><code>${x.url}</code></td><td>${badge}</td><td>${x.httpCode||''}</td><td>${x.checked||''}</td><td>${x.error||''}</td>`;
      tb.appendChild(tr);
    });
  }catch(e){ console.error(e); }
}

async function loadOom(force=false){
  try{
    const j = await jget('/api/oom' + (force?'?force=1':''));
    const tb = document.querySelector('#oomTable tbody'); tb.innerHTML = '';
    (j.list||[]).forEach(x=>{
      const tr = document.createElement('tr');
      const last = x.lastOomAt ? `<span class="badge warn">발견</span> ${x.lastOomAt}` : '없음';
      const snippet = (x.lastOomLine||'').slice(0,150);
      tr.innerHTML = `<td>${x.name}</td><td><code>${x.path}</code></td><td>${last}</td><td><pre>${snippet}</pre></td><td>${x.checked||''}</td><td>${x.error||''}</td>`;
      tb.appendChild(tr);
    });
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

// === SQL 상세 모달 ===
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

// 최초 로드 + 자동 주기 (Top은 60초마다 확인, 서버 TTL=5분)
loadStatus(); loadOom(); loadTop();
setInterval(()=>loadStatus(false), 30000);
setInterval(()=>loadOom(false),    30000);
setInterval(()=>loadTop(false),    60000);
</script>
</body>
</html>
"""

@app.get('/')
def index() -> Response:
    html = (INDEX_HTML_TEMPLATE
            .replace('__ORACLE_MODE__', ORACLE_MODE))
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

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=APP_PORT, debug=False)