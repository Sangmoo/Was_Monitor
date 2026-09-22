FROM python:3.11-slim

WORKDIR /app

# 시스템 패키지
# - libffi-dev  : paramiko(SSH) 의존
# - libaio1t64  : Oracle Instant Client 의존 (Debian 12 Bookworm 기준 패키지명)
# - unzip, curl : Instant Client 설치 시 필요
RUN apt-get update && apt-get install -y --no-install-recommends \
    libffi-dev \
    libaio1t64 \
    unzip \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    # Debian 12 에서 libaio1t64 는 libaio.so.1t64 를 제공하나
    # Oracle 11.2 클라이언트는 libaio.so.1 을 찾으므로 compat symlink 생성
    && ln -sf /usr/lib/x86_64-linux-gnu/libaio.so.1t64 \
              /usr/lib/x86_64-linux-gnu/libaio.so.1

# -------------------------------------------------------
# Oracle Instant Client – Thick mode
#
# [방법 A] Oracle 공식 사이트에서 Linux x86-64 Basic Lite zip 을 다운로드 후
#          backend/ 디렉터리에 복사하고 아래 블록 주석 해제:
#   https://www.oracle.com/database/technologies/instant-client/linux-x86-64-downloads.html
#
ARG IC_ZIP=instantclient-basiclite-linux.x64-11.2.0.4.0.zip
COPY ${IC_ZIP} /tmp/ic.zip
RUN mkdir -p /opt/oracle && \
    unzip /tmp/ic.zip -d /opt/oracle && \
    rm /tmp/ic.zip && \
    IC_DIR=$(ls -d /opt/oracle/instantclient* | head -1) && \
    echo "Installed: $IC_DIR" && \
    ls "$IC_DIR"/*.so* 2>/dev/null || true && \
    # libclntsh.so 심볼릭 링크 생성 (11.2 basiclite 에 누락된 경우 대비)
    if [ ! -f "$IC_DIR/libclntsh.so" ] && [ -f "$IC_DIR/libclntsh.so.11.1" ]; then \
        ln -sf libclntsh.so.11.1 "$IC_DIR/libclntsh.so"; \
    fi && \
    echo "$IC_DIR" > /etc/ld.so.conf.d/oracle-instantclient.conf && \
    ldconfig
#
# [방법 B] 빌드 시 Oracle CDN 에서 직접 다운로드 (외부 네트워크 필요):
#
# RUN curl -Lo /tmp/ic.zip \
#     "https://download.oracle.com/otn_software/linux/instantclient/2113000/instantclient-basiclite-linux.x64-21.13.0.0.0dbru.zip" && \
#     mkdir -p /opt/oracle && \
#     unzip /tmp/ic.zip -d /opt/oracle && \
#     rm /tmp/ic.zip && \
#     sh -c "ls -d /opt/oracle/instantclient* | head -1 > /etc/ld.so.conf.d/oracle-instantclient.conf" && \
#     ldconfig
#
# 설치 후 backend/.env 에 아래 항목 추가:
#   ORACLE_CLIENT_PATH=/opt/oracle/instantclient_21_13
# -------------------------------------------------------

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV APP_PORT=8088
EXPOSE 8088

CMD ["python", "app.py"]
