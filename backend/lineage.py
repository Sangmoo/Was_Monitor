"""
lineage.py — IND_ERP 소스코드 스캔 모듈
iBATIS sqlmap XML에서 테이블 참조를 추적하여
DAO / Service / Controller 경로까지 분석합니다.

v2: DAO 내용 기반으로 Service / Controller 추적 (네이밍 불일치 대응)
    SQL 텍스트 포함
"""
from __future__ import annotations
import os
import re
import glob
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# ------------------------------------------------------------------ #
#  경로 설정                                                            #
# ------------------------------------------------------------------ #
ERP_BASE = os.getenv('ERP_BASE', 'D:/eclipse_indongfn/workspace/IND_ERP')

# 인코딩 자동 감지: UTF-8 → CP949 → EUC-KR 순으로 시도
# Eclipse Java 파일은 UTF-8, XML은 EUC-KR/CP949가 혼용될 수 있음
_ENC_TRY = ('utf-8-sig', 'utf-8', 'cp949', 'euc-kr')

def _read_file(path: str) -> str:
    """인코딩 자동 감지하여 파일 읽기."""
    for enc in _ENC_TRY:
        try:
            return open(path, encoding=enc, errors='strict').read()
        except (UnicodeDecodeError, LookupError):
            continue
    # 모두 실패하면 UTF-8 + replace
    return open(path, encoding='utf-8', errors='replace').read()

def _sqlmap_dir(base: str) -> str:
    return os.path.join(base, 'src', 'main', 'java', 'benit', 'jd21', 'model', 'sqlmap')

def _java_base(base: str) -> str:
    return os.path.join(base, 'src', 'main', 'java')

# ------------------------------------------------------------------ #
#  Java 파일 인덱스 (캐시 10분) — Service/Controller 내용 탐색용       #
# ------------------------------------------------------------------ #
_JAVA_INDEX: Optional[Dict[str, str]] = None   # {abs_path: content}
_JAVA_INDEX_TS: float = 0.0

def _get_java_index(force: bool = False) -> Dict[str, str]:
    global _JAVA_INDEX, _JAVA_INDEX_TS
    if not force and _JAVA_INDEX is not None and (time.time() - _JAVA_INDEX_TS) < 600:
        return _JAVA_INDEX

    base = ERP_BASE
    java_base = _java_base(base)
    idx: Dict[str, str] = {}

    for p in glob.glob(os.path.join(java_base, '**', '*.java'), recursive=True):
        try:
            idx[p] = _read_file(p)
        except Exception:
            pass

    _JAVA_INDEX = idx
    _JAVA_INDEX_TS = time.time()
    return idx


# ------------------------------------------------------------------ #
#  테이블 목록 캐시 (자동완성)                                          #
# ------------------------------------------------------------------ #
_TABLE_CACHE: Optional[List[str]] = None
_TABLE_CACHE_TS: float = 0.0

_ORACLE_KEYWORDS = {
    'DUAL','WHERE','SET','SELECT','WITH','ON','AND','OR','NOT','NULL','CASE',
    'WHEN','THEN','ELSE','END','AS','IS','IN','EXISTS','BETWEEN','LIKE',
    'HAVING','GROUP','ORDER','BY','DISTINCT','ALL','UNION','INTERSECT','MINUS',
    'ROWNUM','SYSDATE','USER','DECODE','NVL','NVL2','COALESCE','TRIM','SUBSTR',
    'INSTR','LENGTH','UPPER','LOWER','TO_CHAR','TO_DATE','TO_NUMBER','ROUND',
    'TRUNC','MOD','ABS','SUM','COUNT','MAX','MIN','AVG','CURSOR','OPEN',
    'CLOSE','FETCH','CONNECT','START','PRIOR','NOCYCLE','SIBLINGS',
}

def list_erp_tables(force: bool = False) -> List[str]:
    global _TABLE_CACHE, _TABLE_CACHE_TS
    if not force and _TABLE_CACHE is not None and (time.time() - _TABLE_CACHE_TS) < 600:
        return _TABLE_CACHE

    base = ERP_BASE
    sqlmap = _sqlmap_dir(base)
    if not os.path.isdir(sqlmap):
        return []

    tables: set = set()
    _pat = re.compile(
        r'\b(?:FROM|JOIN|INTO|UPDATE|DELETE\s+FROM|MERGE\s+INTO)\s+([A-Z][A-Z0-9_$#]{2,})',
        re.IGNORECASE,
    )
    for xml_path in glob.glob(os.path.join(sqlmap, '*.xml')):
        try:
            text = _read_file(xml_path).upper()
            for m in _pat.finditer(text):
                name = m.group(1)
                if name not in _ORACLE_KEYWORDS:
                    tables.add(name)
        except Exception:
            pass

    _TABLE_CACHE = sorted(tables)
    _TABLE_CACHE_TS = time.time()
    return _TABLE_CACHE


# ------------------------------------------------------------------ #
#  메인 검색                                                            #
# ------------------------------------------------------------------ #
def scan_erp_for_table(table_name: str) -> List[Dict[str, Any]]:
    table_upper = table_name.upper().strip()
    if not table_upper:
        return []

    base = ERP_BASE
    sqlmap = _sqlmap_dir(base)
    java_base = _java_base(base)

    if not os.path.isdir(sqlmap):
        return [{'error': f'ERP 소스 경로 없음: {sqlmap}'}]

    # Java 파일 인덱스 미리 로드
    java_idx = _get_java_index()

    results: List[Dict[str, Any]] = []

    for xml_path in glob.glob(os.path.join(sqlmap, '*.xml')):
        try:
            raw = _read_file(xml_path)
        except Exception:
            continue

        if table_upper not in raw.upper():
            continue

        ns_m = re.search(r'namespace\s*=\s*"([^"]+)"', raw)
        namespace = ns_m.group(1) if ns_m else ''
        module = namespace.split('.')[-1] if namespace else Path(xml_path).stem

        stmts = _extract_statements(raw, table_upper)
        if not stmts:
            continue

        # DAO: 네임스페이스 기반 먼저, 없으면 XML 파일명 기반
        dao_info = _find_class_by_name(java_idx, java_base, f'{module}Dao')

        # Service: DAO 클래스명 포함한 ServiceImpl 탐색
        svc_info = None
        if dao_info:
            svc_info = _find_class_containing(java_idx, java_base, dao_info['file'].replace('.java', ''), '*ServiceImpl.java')
        if not svc_info:
            svc_info = _find_service_by_name(java_idx, java_base, module)

        # Controller: ServiceImpl 파일명 포함한 WebController 탐색
        ctrl_info = None
        if svc_info:
            # ServiceImpl → 인터페이스명 추론 (XxxServiceImpl → XxxService or IXxxService)
            svc_base = svc_info['file'].replace('ServiceImpl.java', '').replace('Service.java', '')
            ctrl_info = _find_class_containing(java_idx, java_base, svc_base, '*WebController.java')
            if not ctrl_info:
                ctrl_info = _find_class_containing(java_idx, java_base, svc_base, '*Controller.java')
        if not ctrl_info:
            ctrl_info = _find_controller_by_name(java_idx, java_base, module)

        results.append({
            'xml_file':   os.path.basename(xml_path),
            'namespace':  namespace,
            'module':     module,
            'statements': stmts,
            'dao':        dao_info,
            'service':    svc_info,
            'controller': ctrl_info,
        })

    return results


# ------------------------------------------------------------------ #
#  SQL 구문 파싱 (sql 텍스트 포함)                                      #
# ------------------------------------------------------------------ #
def _extract_statements(xml: str, table_upper: str) -> List[Dict[str, Any]]:
    stmts = []
    pat = re.compile(
        r'<(select|insert|update|delete)\b[^>]*\bid\s*=\s*"([^"]+)"[^>]*>(.*?)</\1>',
        re.DOTALL | re.IGNORECASE,
    )
    for m in pat.finditer(xml):
        sql_type = m.group(1).upper()
        stmt_id  = m.group(2)
        body     = m.group(3)
        if table_upper not in body.upper():
            continue

        # XML 태그 제거 후 공백 정리
        clean = re.sub(r'<!--.*?-->', '', body, flags=re.DOTALL)
        clean = re.sub(r'<[^>]+>', ' ', clean)
        clean = re.sub(r'[ \t]+', ' ', clean)
        clean = '\n'.join(line.rstrip() for line in clean.splitlines() if line.strip())

        stmts.append({
            'id':     stmt_id.split('.')[-1],
            'full_id': stmt_id,
            'type':   sql_type,
            'access': 'READ' if sql_type == 'SELECT' else 'WRITE',
            'sql':    clean[:4000],
        })
    return stmts


# ------------------------------------------------------------------ #
#  Java 클래스 탐색 헬퍼                                                #
# ------------------------------------------------------------------ #
def _rel(path: str, java_base: str) -> str:
    return os.path.relpath(path, java_base).replace('\\', '/')

def _find_class_by_name(idx: Dict[str, str], java_base: str, class_name: str) -> Optional[Dict]:
    """class_name.java 파일 직접 탐색."""
    target = f'{class_name}.java'
    for p in idx:
        if os.path.basename(p) == target:
            return {'file': target, 'path': _rel(p, java_base)}
    return None

def _find_class_containing(
    idx: Dict[str, str], java_base: str,
    keyword: str, glob_pattern: str
) -> Optional[Dict]:
    """glob_pattern 에 맞는 파일 중 keyword 를 본문에 포함하는 첫 번째 반환."""
    suffix = glob_pattern.lstrip('*')   # e.g. 'ServiceImpl.java'
    for p, content in idx.items():
        if p.endswith(suffix) and keyword in content:
            return {'file': os.path.basename(p), 'path': _rel(p, java_base)}
    return None

def _find_service_by_name(idx: Dict[str, str], java_base: str, module: str) -> Optional[Dict]:
    """모듈명 기반 Service 파일 탐색 (이름 매칭 fallback)."""
    for suffix in [f'{module}ServiceImpl.java', f'{module}Service.java', f'I{module}Service.java']:
        r = _find_class_by_name(idx, java_base, suffix.replace('.java', ''))
        if r:
            return r
    return None

def _find_controller_by_name(idx: Dict[str, str], java_base: str, module: str) -> Optional[Dict]:
    """모듈명 기반 Controller 파일 탐색 (이름 매칭 fallback)."""
    for suffix in [f'{module}WebController', f'{module}Controller']:
        r = _find_class_by_name(idx, java_base, suffix)
        if r:
            return r
    return None


# ------------------------------------------------------------------ #
#  Java 소스 읽기                                                       #
# ------------------------------------------------------------------ #
def read_java_source(rel_path: str) -> str:
    """java_base 상대 경로로 Java 파일 내용 반환."""
    base = ERP_BASE
    java_base = _java_base(base)
    # 경로 순회 방지
    safe = rel_path.replace('..', '').lstrip('/\\')
    full = os.path.join(java_base, safe.replace('/', os.sep))
    if not os.path.isfile(full):
        return None
    try:
        return _read_file(full)
    except Exception as e:
        return f'읽기 오류: {e}'
