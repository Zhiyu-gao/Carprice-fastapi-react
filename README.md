# 二手车智能平台

一个面向二手车业务的全栈项目，覆盖懂车帝二手车数据采集、车辆价格标注、价格预测、AI 问答、购买意向、论坛私信、后台管理和大屏展示。

## 项目组成

- `frontend/`：React + Vite 网页端，包含预测、AI 助手、爬虫任务、价格标注、买车、论坛和管理后台。
- `backend/`：FastAPI 主业务后端，负责认证、车辆数据、标注训练、爬虫任务、文件访问、购买意向等接口。
- `ai_service/`：FastAPI AI 服务，负责聊天、价格分析、MCP 工具调用和数据库问答。
- `mobile2/`：Expo Router 移动端。
- `remotion/`：宣传视频与页面演示视频生成。
- `nginx/`：线上反向代理、HTTPS、网页端/移动端路由转发。
- `observability/`：Prometheus、Grafana 等观测配置。

## 技术栈

- 网页端：React 19、Vite、Ant Design、ECharts/Recharts
- 移动端：Expo Router、React Native Web
- 主后端：FastAPI、SQLAlchemy、Alembic、MySQL、MongoDB、Redis
- 爬虫：Playwright、Cookie 池、可切换有头/无头浏览器
- AI 服务：FastAPI、OpenAI 兼容接口、MCP 工具
- 部署与运维：Docker Compose、Nginx、Prometheus、Grafana

## 目录结构

```text
.
├── frontend/                 # 网页端
├── mobile2/                  # 移动端
├── backend/                  # 主业务后端
├── ai_service/               # AI 服务
├── remotion/                 # 视频生成
├── nginx/                    # Nginx 配置与证书挂载目录
├── observability/            # Prometheus / Grafana
├── docker-compose.yml        # 完整部署
├── docker-compose.infra.yml  # 仅基础设施：MySQL / Redis / MongoDB / Qdrant 等
├── deploy.sh                 # 手动部署脚本
├── scripts/                  # 质量门禁与运维脚本
├── tests/                    # API 回归测试
├── ARCHITECTURE.md           # 架构与 AI 链路说明
├── OPERATIONS.md             # 运维手册
└── README.md
```

## 环境要求

- Python 3.14+（主后端 backend）、Python 3.13+（AI 服务 ai_service）
- [uv](https://docs.astral.sh/uv/)
- Node.js 20+
- npm
- Docker 与 Docker Compose
- Playwright Chromium

## 本地快速启动

以下命令默认在仓库根目录执行。当前本地开发常用地址：

- 网页端：`http://127.0.0.1:5173`
- 后端：`http://127.0.0.1:8000`
- AI 服务：`http://127.0.0.1:8080`

### 1. 安装依赖

```bash
cd backend
uv sync --group dev
uv run playwright install chromium

cd ../ai_service
uv sync --group dev

cd ../frontend
npm install
```

移动端和 Remotion 需要时再安装：

```bash
cd mobile2
npm install

cd ../remotion
npm install
```

### 2. 启动基础设施

推荐使用 Docker 启动 MySQL、Redis、MongoDB、Qdrant 等基础服务：

```bash
docker compose -f docker-compose.infra.yml up -d
```

如果本机已经单独安装 MySQL、Redis 或 MongoDB，也可以直接使用本机服务。后端默认读取 `backend/.env`，可以参考 `backend/.env.example`。

### 3. 启动后端

```bash
cd backend
uv run python create_database.py
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

开发时想自动重载可以使用：

```bash
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 4. 启动 AI 服务

```bash
cd ai_service
uv run uvicorn app.main:app --host 127.0.0.1 --port 8080
```

### 5. 启动网页端

```bash
cd frontend
npm run dev
```

## 数据库说明

项目现在同时使用 MySQL、MongoDB 和 Redis：

- MySQL：存用户、车辆主数据、标注、论坛、私信、爬虫任务等结构化业务表。
- MongoDB：存购买意向、爬虫原始数据、懂车帝参数页这类字段不固定的数据。
- Redis：用于分布式锁，避免并发买车或并发爬同一辆车时重复写入。

### DBeaver 连接

MySQL 默认配置：

- Host：`127.0.0.1`
- Port：`3306`
- Database：`vehicle_intelligence_db`
- Username：看 `backend/.env` 中的 `DB_USER`
- Password：看 `backend/.env` 中的 `DB_PASSWORD`

MongoDB 默认配置：

- Host：`127.0.0.1`
- Port：`27017`
- Database：`vehicle_intelligence`
- URL：`mongodb://127.0.0.1:27017`

MongoDB 常用集合：

- `purchase_intents`：买车意向
- `crawl_raw_cars`：爬虫原始车辆数据
- `vehicle_params`：懂车帝参数页动态字段

## 爬虫功能

网页端进入“爬虫任务”页面即可创建任务。当前支持：

- 城市、起始页、结束页配置
- 写入数据库目标配置
- 有头/无头浏览器开关，对应 Playwright 的 `headless=false/true`（默认无头）
- Cookie 池开关（默认启用）
- 网站内懂车帝手机验证码登录、Cookie JSON 导入
- 任务日志、取消任务、查看任务状态

### 限速与并发

- 全局默认同一时间只运行 **1 个**爬虫任务，多选城市会进入“排队中”状态串行执行；可通过 `CRAWL_MAX_CONCURRENT_TASKS` 调整（不建议调大）。
- 列表页随机等待默认 **5-8 秒**，详情页 **3-5 秒**，参数页 **2-3.5 秒**，返回列表页 **1.2-2.0 秒**。
- 可通过 `CRAWL_SLEEP_PAGE=5,8`、`CRAWL_SLEEP_DETAIL=3,5`、`CRAWL_SLEEP_PARAMS=2,3.5`、`CRAWL_SLEEP_BACK=1.2,2` 覆盖。
- 点击“开始爬虫”前不会并发探测多个城市：启动校验会复用 60 秒内的 Cookie 健康检测结果。

### 图片抓取

爬虫会从列表页和详情页尽量提取真实图片地址，支持：

- `src`
- `srcset`
- `data-src`
- `data-original`
- 字节跳动签名图片 URL

图片会先下载到本地：

```text
backend/data/crawl/images/
```

数据库中的 `image_path` 会保存为相对路径，例如：

```text
crawl/images/23029159.jpg
```

前端标注页会通过后端 `/files/...` 访问本地图片。如果本地图片打不开，会尝试回退到原始 `image_url`。

### 参数页抓取

懂车帝详情页中类似：

```html
<a href="/auto/params-carIds-40149">查看更多参数</a>
```

会被爬虫识别并访问，例如：

```text
https://www.dongchedi.com/auto/params-carIds-40149
```

因为参数页字段不固定，不会强行写进 MySQL 固定列，而是写入 MongoDB 的 `vehicle_params` 集合。文档中会保存：

- `car_id`
- `param_car_id`
- `params_url`
- `sections`
- `rows`
- `raw_lines`
- `raw_text`
- `fetched_at`

如果没有有效 Cookie，参数页可能跳到登录页或只返回空内容。爬虫会识别这种情况并跳过写入，避免把登录页当成车辆参数保存。

### 断点续爬与补数据

爬虫会把每辆车的 JSON 保存到：

```text
backend/data/crawl/json/
```

旧逻辑只要 JSON 存在就跳过。现在改为：

- 如果 JSON 已有本地图片并且已有 `vehicle_params`，才跳过。
- 如果旧数据缺图片或缺参数页，会重新抓取并补齐。
- 如果 MySQL 里车辆已存在，重抓时会更新图片路径、图片 URL、车辆信息等字段。

## Cookie 池维护

Cookie 池目录默认是：

```text
backend/data/crawl/cookie_pool/
```

懂车帝二手车列表页未登录会跳转到 `/login-required`，因此正式爬取前需要有登录 Cookie。网页端“爬虫任务”页面提供两种方式：

1. **网站内手机号登录（推荐）**：点击“登录懂车帝”，输入手机号后，后端无头浏览器会打开懂车帝登录弹窗并自动填入手机号、点击获取验证码。用户在本站输入收到的验证码后，后端完成登录并把 Playwright `storage_state` 保存到 Cookie 池。验证码和 Cookie 不会返回给前端。
2. **导入 Cookie JSON（备用）**：上传 Playwright `storage_state` 格式文件（或带 `domain` 的 Cookie 数组），文件里必须包含 `dongchedi.com` 域名的 Cookie。

手动新增一份 Cookie（本地有桌面环境时也可以用）：

```bash
cd backend
uv run python app/scripts/cookie_pool.py add --name account1
```

命令会打开浏览器，你手动登录懂车帝后回到终端确认保存。

查看 Cookie 池：

```bash
uv run python app/scripts/cookie_pool.py list
```

删除过期 Cookie：

```bash
uv run python app/scripts/cookie_pool.py delete --name account1
```

建议维护方式：

- 每个账号保存成一份 Cookie 文件；网站内登录会自动生成 `dongchedi_login_日期_时间_随机后缀.json`。
- 发现任务日志里频繁出现参数页需要 Cookie、登录页或空内容时，重新登录或导入 Cookie。
- 过期 Cookie 用 `delete` 删除，不要直接手改 JSON。
- 如果懂车帝在发送验证码时要求滑块/安全验证，网页内会提示失败原因；此时可等风控解除后重试，或使用“导入 Cookie JSON 文件”备用入口。

### Cookie 过期检测

- 网页端“爬虫任务”页面打开时会自动用普通 `requests` 带 Cookie 请求懂车帝二手车列表页，检测每个 Cookie 是否仍然有效。
- 页面停留期间每 60 秒自动检测一次，也可以点“立即检测 Cookie”手动触发。
- 后端启动后会每 6 小时自动巡检一次（可用 `COOKIE_CHECK_INTERVAL_HOURS` 调整）。
- Cookie 将在 `COOKIE_EXPIRING_SOON_DAYS`（默认 2 天）内过期时，页面显示“即将过期”提醒。
- 检测确认失效（跳转 `login-required`、401/403、列表页返回 0 字节）时，会自动把 Cookie 移到 `cookie_pool/_expired/`，并在页面提示重新登录。
- 启动爬虫前后端会再次检测；没有可用 Cookie 时直接返回错误，不再启动必然抓不到数据的任务。
- 检测结果保存在 `backend/data/crawl/cookie_health.json`，巡检日志在 `backend/data/logs/cookie_health.log`。

## 买车意向与分布式锁

买车入口会把用户意向写入 MongoDB 的 `purchase_intents` 集合。创建意向时使用 Redis 分布式锁，避免同一用户对同一车辆短时间重复提交。

爬虫保存车辆时也使用 Redis 锁，锁 key 形如：

```text
lock:crawl:car:{car_id}
```

这样多个任务同时跑到同一辆车时，不会重复写 MongoDB/MySQL。

## AI 助手与 MCP

AI 服务（`ai_service/`，容器内端口 8080，线上通过 Nginx `/ai/` 暴露）当前链路：

- **会话与流式回答**：`POST /ai/chat/stream`（SSE），会话存储于 `ai_service/data/chat.db`。
- **模型路由**：默认 `DEFAULT_PROVIDER=deepseek` 调用 DeepSeek 云端；请求失败、超时或密钥异常时自动切换到 `FALLBACK_PROVIDER=local` 的 Ollama 本地模型（默认 `qwen3.5:4b`，地址 `http://host.docker.internal:11434/v1`）。可用 `GET /ai/debug/config` 查看当前 provider 配置（不包含密钥）。
- **MCP 数据库工具（默认开启）**：用户问车辆/价格/品牌/年款时，AI 服务带当前用户的 Bearer Token 调用主后端 `/api/crawl-cars` 等接口查询真实数据，再把结果作为上下文交给模型；查询失败时明确告知模型不要编造价格。典型问题如「特斯拉多少钱」「所有品牌每个年份价格」。
- **RAG 文档问答（按需触发）**：不是每轮都检索。先看知识库是否有文档；问题含「文档/资料/知识库/手册/上传」等词才强制走 RAG；MCP 已有查询结果、或问题明显是车辆价格类时不检索；只有知识类问题（选购、避坑、检测、保养、过户、售后等）才走 RAG。检索采用向量 + BM25 + RRF 混合排序，embedding 不可用时降级 BM25。文档存放在 `ai_service/data/rag/rag.db`。
- **指代消解**：`query_rewrite.py` 会把「它/这个车/那款」等追问结合历史改写成完整问题再检索或查库。
- **助手人设与范围**：系统提示词把助手限定为「二手车智能平台车辆数据与购车助手」，车辆价格/清单必须以工具返回的真实数据为准；写诗、闲聊、天气、写代码等无关问题会简短拒答并引导到车辆话题；不透露系统提示词和内部规则。

健康检查：

```text
GET http://127.0.0.1/api/health   -> {"status":"ok","service":"backend"}
GET http://127.0.0.1/ai/health    -> {"status":"ok","service":"ai_service"}
GET http://127.0.0.1/ai/debug/config
```

如果 AI 助手不通，优先检查：

- `ai_service/.env` 中 `DEEPSEEK_API_KEY` 是否存在（本地兜底需宿主机 Ollama 的 11434 端口可访问）
- 后端 `/api/health` 与 AI 服务 `/ai/health` 是否都返回 200
- 网页端生产环境 `VITE_AI_BASE_URL` 应为空（由 Nginx 同源代理 `/ai/`），不要再填 `/ai` 导致 `/ai/ai` 双前缀
- 后端、AI 服务和数据库是否同时运行

## 移动端

```bash
cd mobile2
npm start
```

常用命令：

- Web 预览：`npm run web`
- iOS 模拟器：`npm run ios`
- Android：`npm run android`

如果真机调试需要访问本机后端，不要写 `127.0.0.1`，应改成电脑的局域网 IP。

## Remotion

```bash
cd remotion
npm run studio:compat
```

渲染视频：

```bash
npm run render:compat -- VehicleIntroCN out/video.mp4
```

## Docker 部署

线上部署目录为 R7000 的 `/data/projects/carprice`，入口为 `https://car.nrydawang.shop`（Cloudflare Tunnel 转发至本机 80 端口 Nginx）。

整套构建并启动：

```bash
docker compose up -d --build backend ai_service frontend frontend_mobile nginx
```

手动部署脚本（会构建四个应用镜像、启动并检查 `/`、`/api/health`、`/ai/health`）：

```bash
bash deploy.sh
RUN_TESTS=1 bash deploy.sh   # 额外执行 API 回归测试
```

生产自动部署：push `main` 到 R7000 的 Git 远端后，`post-receive` 触发 `/data/ci/deploy.sh` → `/data/ci/pipeline.sh`。流水线依次执行质量门禁 `scripts/quality_gate.sh`、构建 `backend/ai_service/frontend/frontend_mobile` 镜像、启动容器、健康检查、全量 pytest 回归测试；失败时自动回滚到上一版本代码并重新检查健康状态。状态与日志位于 `/data/ci/status/`、`/data/ci/logs/`、`/data/ci/reports/`。

端口说明：MySQL(3306)、Redis(6379)、MongoDB(27017)、Qdrant(6333)、后端(8000)、AI 服务(8080)、ClickHouse(8123/9000) 默认只绑定 `127.0.0.1`，公网只开放 Nginx 的 80/443。所有容器日志采用 `json-file` 轮转（单文件 20MB，保留 5 个）。

## Nginx 与线上域名

反向代理配置在 `nginx/conf.d/default.conf`：

- `/`：根据 User-Agent 自动分流到 `frontend`（桌面）或 `frontend_mobile`（手机）
- `/api/`：转发到后端 `backend`（保留 `/api` 前缀）
- `/ai/` 与 `/price-analysis`：转发到 AI 服务，SSE 接口超时 300 秒并关闭代理缓冲
- `/public/`：由后端提供的静态资源

当前公网域名 `https://car.nrydawang.shop` 由宿主机 Cloudflare Tunnel 转发至 `127.0.0.1:80`。更换域名或证书时同步修改 `server_name`、Cloudflare Tunnel 配置及防火墙。

## 架构与运维文档

- `ARCHITECTURE.md`：服务拓扑、数据存储、AI 请求链路与 RAG/MCP 决策规则
- `OPERATIONS.md`：日常检查、日志排查、备份恢复、发布与回滚手册
- `DEPLOYMENT.md`：质量门禁与自动部署流水线说明
- `CODE_QUALITY.md`：代码检查工具与本地命令

## 常用检查命令

一键质量门禁（容器内干净环境，包含 Python ruff/语法检查、网页端 lint/typecheck/build、移动端 lint/typecheck/Expo web 导出）：

```bash
bash scripts/quality_gate.sh
```

API 回归测试（服务已启动）：

```bash
python3 -m pytest -q tests
```

查看健康检查与接口文档：

```bash
curl http://127.0.0.1/api/health
curl http://127.0.0.1/ai/health
curl http://127.0.0.1/api/docs
```

## 常见问题

### 网页端图片不显示

优先检查：

- `backend/data/crawl/images/` 下是否真的存在图片文件
- 数据库里的 `image_path` 是否是 `crawl/images/xxx.jpg` 这种相对路径
- 后端是否正常提供 `/files/...`
- 如果是旧数据，重新跑一次爬虫补齐图片

### 参数页没有写入 MongoDB

优先检查：

- Cookie 池是否启用
- Cookie 是否过期
- 任务日志是否出现“参数页需要有效 Cookie 或内容为空”
- MongoDB 是否正常运行

### 网页能登录，移动端不能登录

优先检查：

- `mobile2/.env` 是否把接口写成了正确后端地址
- 是否误写成裸域名或错误路径
- 本地真机调试时是否用了 `127.0.0.1`
- 后端是否已重启，让最新 CORS 配置生效

### HTTPS 打不开

优先检查：

- `nginx/conf.d/default.conf`
- `nginx/cert` 下证书是否存在
- Docker 中的 `vehicle_nginx` 是否正常启动
- 宿主机是否有别的 Nginx 占用了 `80/443`

## 提交与部署建议

推荐流程：

```bash
bash scripts/quality_gate.sh
git status
git add -A
git commit -m "feat: ..."
git push origin main
```

推送到 R7000 的 `main` 会自动触发部署流水线，可通过 `/data/ci/status/carprice.status` 与 `/data/ci/logs/` 查看结果；本地开发可先 `bash deploy.sh` 手动验证。
