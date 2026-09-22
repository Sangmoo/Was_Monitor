# ===== 빌드 스테이지 =====
FROM node:20-alpine AS builder

WORKDIR /app

COPY package.json .
RUN npm install

COPY . .

# 프로덕션 빌드 (API는 nginx 프록시를 통해 /api/ 로 접근)
RUN npm run build

# ===== 서빙 스테이지 =====
FROM nginx:alpine

# 빌드 결과물 복사
COPY --from=builder /app/dist /usr/share/nginx/html

# nginx 설정 덮어쓰기 (API 프록시 + SPA 라우팅)
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
