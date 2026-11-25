# EasyTesting Docker 部署指南

> 本文整理自真实部署过程（宝塔 Linux 服务器、国内网络环境），覆盖从构建到验证、排障的完整流程。
> 文中出现的 IP（`10.10.50.25`）、端口（`8888`）、目录（`/www/wwwroot/default/easy-testing`）仅为示例，请按实际环境替换。
>
> **醒目约定**：标注 **【易错】** 的段落是本项目部署中实际踩过的坑，务必逐条核对。

---

## 目录

1. [架构总览](#一架构总览)
2. [环境要求](#二环境要求)
3. [部署前准备](#三部署前准备)
4. [构建镜像](#四构建镜像)
5. [启动服务](#五启动服务)
6. [验证部署](#六验证部署)
7. [常见故障速查表](#七常见故障速查表)
8. [日常运维](#八日常运维)
9. [数据持久化与迁移](#九数据持久化与迁移)
10. [反向代理与 HTTPS（宝塔）](#十反向代理与-https宝塔)
11. [安全检查清单](#十一安全检查清单)

---

## 一、架构总览

`docker-compose.yml` 共定义 5 个服务：

| 服务 | 镜像 | 作用 | 关键配置 |
|---|---|---|---|
| `redis` | `redis:7-alpine` | Celery 消息代理 + 结果后端 | healthcheck：`redis-cli ping` |
| `web` | 本地构建 `easytest-web:latest` | Gunicorn 运行 Django，负责迁移/静态收集 | 仅容器内暴露 `8000`，不映射宿主机 |
| `nginx` | `nginx:1.25-alpine` | 反向代理、静态/媒体文件 | 宿主机端口映射（默认 `80:80`） |
| `celery-worker` | `easytest-web:latest` | 执行异步任务（测试执行、报告生成） | `RUN_INIT=0` |
| `celery-beat` | `easytest-web:latest` | 定时任务调度（DatabaseScheduler） | `RUN_INIT=0` |

请求链路：

```
浏览器 → nginx:80 → upstream django(web:8000) → SQLite / Redis
                                  ↑
              celery-worker / celery-beat → Redis(broker)
```

命名卷（数据全部持久化）：

| 卷 | 挂载点 | 内容 |
|---|---|---|
| `sqlite_data` | `/app/data` | SQLite 数据库 `db.sqlite3` |
| `static_volume` | `/app/staticfiles` | `collectstatic` 产物（nginx 只读挂载） |
| `media_volume` | `/app/media` | 上传附件、PDF 报告（nginx 只读挂载） |
| `logs_volume` | `/app/logs` | 应用日志 |
| `screenshots_volume` | `/app/screenshots` | UI 测试截图 |
| `redis_data` | `/data` | Redis 持久化 |

> **【易错】SQLite 的挂载点是 `/app/data`，不是 `/app`。**
> 如果把命名卷挂到 `/app`，会把镜像里的代码整个覆盖掉，容器直接无法启动。当前编排已规避，自定义 compose 时不要改回。

---

## 二、环境要求

| 项目 | 要求 |
|---|---|
| Docker | ≥ 20.10，使用 Compose v2（`docker compose` 而非旧版 `docker-compose`） |
| 磁盘 | ≥ 10 GB（镜像含 Python 依赖 + Playwright Chromium + headless-shell + ffmpeg，约 2~3 GB，构建过程还要临时空间） |
| 内存 | 构建 ≥ 2 GB；运行建议 ≥ 2 GB（4 个 Gunicorn worker + 4 并发 Celery） |
| 网络 | 默认走国内源（`mirrors.aliyun.com`、`cdn.npmmirror.com`）；海外环境见[构建镜像](#四构建镜像)的覆盖参数 |

> **【易错】1 GB 内存的小机器**构建阶段容易 OOM 或 pip 超时，建议先在本地/CI 构建好镜像再推送，或临时加 swap。

确认环境：

```bash
docker version
docker compose version
```

---

## 三、部署前准备

### 3.1 同步代码并确认目录

```bash
cd /www/wwwroot/default/easy-testing
ls Dockerfile docker-compose.yml nginx.conf .env
```

> **【易错】服务器上可能同时存在两份代码目录**（例如 `/www/wwwroot/default/easy-testing` 与 `/www/wwwroot/default/EasyTesting/easy-testing`）。若构建时 Dockerfile 行为与本地不一致，先确认 `docker compose` 实际执行的是哪个目录——曾出现服务器目录里是旧版 Dockerfile（pip 直连 pypi.org 导致构建超时）。
>
> 快速自检：
> ```bash
> grep -n "PIP_INDEX_URL\|APT_MIRROR" Dockerfile
> grep -n "resume-retries" Dockerfile
> ```
> 应能看到镜像源参数和 `--resume-retries`；看不到说明文件是旧版。

### 3.2 配置 `.env`

compose 通过 `env_file: .env` 把配置注入 `web` / `celery-worker` / `celery-beat`。必填键（只列键名，值请自行填写）：

| 键 | 说明 |
|---|---|
| `DJANGO_DEBUG` | 生产必须为 `False` |
| `DJANGO_SECRET_KEY` | 随机长字符串，**不能**用 `change-me` 等示例值 |
| `DJANGO_ALLOWED_HOSTS` | 允许访问的主机名/IP，逗号分隔，**不带协议、不带端口** |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | 允许的提交来源，逗号分隔，**必须带协议和端口** |
| `DJANGO_SUPERUSER_USERNAME` / `_PASSWORD` / `_EMAIL` | 可选，首次启动自动创建管理员；创建后可删除密码 |
| `EMAIL_*`、`DASHSCOPE_API_KEY`、`DEEPSEEK_API_KEY` 等 | 按需配置 |

生成密钥：

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

示例（以 IP + 8888 端口访问为例）：

```ini
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost,10.10.50.25
DJANGO_CSRF_TRUSTED_ORIGINS=http://10.10.50.25:8888
```

> **【易错】非 DEBUG 模式下 `DJANGO_SECRET_KEY` 留空或使用示例值，容器启动即失败**：
> `ImproperlyConfigured: 非调试环境必须通过 DJANGO_SECRET_KEY 配置 SECRET_KEY` / `不能使用示例或默认值`。
> 见 [settings.py:47-58](../EasyTesting/settings.py#L47-L58)。

> **【易错】`DJANGO_ALLOWED_HOSTS` 漏掉实际访问用的 IP/域名 → 页面返回 400**：
> `Invalid HTTP_HOST header: '10.10.50.25'. You may need to add '10.10.50.25' to ALLOWED_HOSTS.`
> 注意 `ALLOWED_HOSTS` 条目**不带端口**，写 `10.10.50.25` 即可。

> **【易错】登录/提交表单返回 403 `Forbidden (Origin checking failed - http://10.10.50.25:8888 does not match any trusted origins.)`**：
> **必须把「协议 + 主机 + 端口」完整写入 `DJANGO_CSRF_TRUSTED_ORIGINS`**。
> 根因：nginx 用 `proxy_set_header Host $host;`（[nginx.conf:100](../nginx.conf#L100)）转发时会**丢掉端口**，Django 推断的同源地址是 `http://10.10.50.25`，而浏览器提交的 `Origin` 是 `http://10.10.50.25:8888`，两者不相等，只能靠 `CSRF_TRUSTED_ORIGINS` 白名单放行。

> **【易错】改了 `.env` 后执行 `docker compose restart` 不生效**：
> `env_file` 只在**创建容器**时注入环境变量，必须重建：
> ```bash
> docker compose up -d --force-recreate web celery-worker celery-beat
> ```
> （只改 web 相关的配置时，重建 `web` 即可；涉及 Celery 用的键则三个一起重建。）

`.env` 建议权限收紧、且不要提交到 git：

```bash
chmod 600 .env
```

### 3.3 确认端口

默认 `nginx` 映射宿主机 `80` 端口（[docker-compose.yml:60-61](../docker-compose.yml#L60-L61)）。

> **【易错】宿主机 80 端口被宝塔 nginx 占用 → 启动报错**：
> `failed to bind host port for 0.0.0.0:80:172.x.x.x:80/tcp: address already in use`
>
> 两种处理方式（二选一，这属于宿主机入口规划，需自行决定）：
> 1. **改映射**：compose 里写 `- "8888:80"`，浏览器访问 `http://IP:8888`；
> 2. **停用占用者**：停掉宝塔 nginx，由容器 nginx 接管 80。
>
> 改端口后，`DJANGO_ALLOWED_HOSTS` 与 `DJANGO_CSRF_TRUSTED_ORIGINS` 必须按新访问地址同步（端口只影响 CSRF 来源，不影响 ALLOWED_HOSTS）。

---

## 四、构建镜像

```bash
docker compose build web
# 或一步到位（构建 + 启动）
docker compose up -d --build
```

首次构建约 10~30 分钟，主要耗时在 Playwright 浏览器下载与 Python 依赖安装。

### 4.1 构建参数（国内源）

| 构建参数 | 默认值 | 用途 |
|---|---|---|
| `APT_MIRROR` | `mirrors.aliyun.com` | 替换 Debian apt 源 |
| `PIP_INDEX_URL` | `https://mirrors.aliyun.com/pypi/simple/` | pip 源 |
| `PLAYWRIGHT_DOWNLOAD_HOST` | `https://cdn.npmmirror.com/binaries/playwright` | ffmpeg 等产物 |
| `PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST` | `https://cdn.npmmirror.com/binaries/chrome-for-testing` | Chromium / headless-shell |

海外环境构建时覆盖为官方源：

```bash
docker compose build \
  --build-arg APT_MIRROR=deb.debian.org \
  --build-arg PIP_INDEX_URL=https://pypi.org/simple \
  --build-arg PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.playwright.dev \
  --build-arg PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST=https://cdn.playwright.dev \
  web
```

### 4.2 Dockerfile 关键设计（不要随意删改）

| 设计 | 原因 |
|---|---|
| 升级 pip 后再安装依赖 | 基础镜像自带 pip 25.0.1，**不支持 `--resume-retries`**；大文件断流需要断点续传 |
| 三处 pip install 都带 `--resume-retries 10` | 国内链路下载大包（如 ddddocr 76 MB）中途断流是常态 |
| Chromium 与 ffmpeg 使用**两个**不同 host | npmmirror 的 `binaries/playwright` 目录**缺失** Playwright 1.58 对应版本的 Chromium，而 `binaries/chrome-for-testing` 目录**缺失** ffmpeg；Playwright 只对 chromium 开头的产物读 `PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST`，ffmpeg 等其他产物**只认全局** `PLAYWRIGHT_DOWNLOAD_HOST` |
| 最后覆盖 `pydantic==1.10.27` | httprunner 4.3.5 元数据钉 `pydantic>=1.8,<1.9`，但 1.8.x 在 Python 3.12 上 import 即崩溃（`ForwardRef._evaluate() missing 'recursive_guard'`） |

> **【易错】只改一个 Playwright host，必然有一类产物 404**：
> - Chromium/headless-shell 报 `404 NoSuchKey .../chrome-linux64.zip` → 检查 `PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST` 是否指向 `chrome-for-testing`；
> - ffmpeg 报 `404 .../builds/ffmpeg/1011/ffmpeg-linux.zip` → 检查 `PLAYWRIGHT_DOWNLOAD_HOST` 是否指向 `playwright` 目录。

> **【易错】`ERROR: THESE PACKAGES DO NOT MATCH THE HASHES`（Expected/Got 两个 sha256 不同）**：
> 这不是源被篡改，而是**下载中途截断**（常见于清华源大文件）。本项目默认走阿里云 pip 源并启用 `--resume-retries`；若仍失败，换源重试即可：
> ```bash
> docker compose build --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple web
> ```

> **【易错】`BrokenPipeError / ProtocolError`（下载到一半连接断开）**：
> 确认 Dockerfile 中 pip 已升级且 install 命令带 `--resume-retries`（[Dockerfile](../Dockerfile) 第 38-40、74-76 行附近）。构建中断后**直接重跑同一条构建命令**即可，之前成功的层会命中缓存，不需要 `--no-cache` 从头再来。

> **【易错】容器启动即崩：`TypeError: ForwardRef._evaluate() missing 1 required keyword-only argument: 'recursive_guard'`**：
> pydantic 1.8.x 与 Python 3.12 不兼容。确认 Dockerfile 最后一行 pip 安装的 `pydantic==1.10.27` 覆盖**没有被删掉**。

> **【易错】Celery 启动即崩：`VersionMismatch: Redis transport requires redis-py versions 6.1.0 or later. You have 5.0.1`**：
> `celery==5.3.4` 未钉死 `kombu`，安装到新 kombu（5.6+）后要求 `redis-py >= 6.1.0`。`requirements.txt` 中必须保持 `redis==6.4.0`，不要回退到 5.x。

---

## 五、启动服务

```bash
docker compose up -d
docker compose ps
docker compose logs -f web
```

### 5.1 启动时的初始化流程

`web` 容器的入口脚本 [scripts/entrypoint.sh](../scripts/entrypoint.sh) 按 `RUN_INIT` 决定行为：

- `web`（`RUN_INIT=1`）：执行 `migrate` → `collectstatic` → 按需创建超管 → 启动 Gunicorn（`0.0.0.0:8000`）；
- `celery-worker` / `celery-beat`（`RUN_INIT=0`）：跳过初始化，直接 `exec` 传入的 celery 命令。

> **【易错】不要给 celery 容器设 `RUN_INIT=1`**：worker/beat 会与 web 并发执行数据库迁移，SQLite 下极易报 `database is locked`。compose 中已固定为 `0`，不要改。

### 5.2 启动顺序与依赖

`celery-worker` / `celery-beat` 依赖 `redis` 健康 + `web` 健康后才启动；`nginx` 依赖 web 启动。正常等待 1~2 分钟全部就绪。

> **【易错】页面 502：`connect() failed (111: Connection refused) while connecting to upstream ... http://172.x.x.x:8000`，但 web 自身健康检查 200**：
> 原因是 **nginx 只在启动时解析一次 `web` 的容器 IP**（[nginx.conf:60-63](../nginx.conf#L60-L63) 的 `upstream django { server web:8000; }`）。重建 web 容器（`--force-recreate`、`up --build`、编辑代码后重建）后 web 会换新 IP，nginx 仍指向旧 IP，于是连接被拒。
>
> 修复：**重启 nginx 让它重新解析 DNS**：
> ```bash
> docker compose restart nginx
> ```
>
> **运维铁律：任何重建 web 的操作之后，都要跟一次 `docker compose restart nginx`。**
>
> 可选永久方案（需改 [nginx.conf](../nginx.conf)，代价是失去 upstream keepalive 连接复用）：
> ```nginx
> resolver 127.0.0.11 valid=10s;
> set $backend http://web:8000;
> proxy_pass $backend;
> ```

---

## 六、验证部署

按顺序执行：

```bash
# 1. 容器状态：全部 Up，redis/web 为 healthy
docker compose ps

# 2. Web 健康检查（宿主机端口按实际映射调整）
curl -I http://127.0.0.1:8888/health/          # 期望 200

# 3. httprunner 冒烟（验证 pydantic 覆盖生效，否则 web 会在 import 阶段崩溃）
docker compose exec web python -c "import httprunner; print(httprunner.__version__)"

# 4. Celery 与 broker 连通（验证 kombu/redis-py 版本门禁通过）
docker compose exec celery-worker celery -A EasyTesting inspect ping   # 期望 pong

# 5. 浏览器验证
#    - 打开首页（验证 ALLOWED_HOSTS）
#    - 登录并提交表单（验证 CSRF 来源）
#    - 跑一条 UI 用例（验证 Playwright + 截图写入 screenshots 卷）
```

---

## 七、常见故障速查表

| 现象 | 根因 | 处理 |
|---|---|---|
| `Invalid HTTP_HOST header` → 400 | `DJANGO_ALLOWED_HOSTS` 缺当前访问 IP/域名 | `.env` 补齐（不带协议端口）→ 重建 web |
| `Forbidden (Origin checking failed ... does not match any trusted origins)` → 403 | `DJANGO_CSRF_TRUSTED_ORIGINS` 缺「协议+主机+端口」完整来源 | `.env` 补齐 → 重建 web |
| `connect() failed (111: Connection refused) ... 502` | nginx 缓存了 web 的旧 IP | `docker compose restart nginx` |
| `address already in use`（80 端口） | 宿主机已有 nginx（如宝塔）占用 | 改映射 `8888:80`，或停用占用者 |
| `VersionMismatch: Redis transport requires redis-py >= 6.1.0` | redis-py 版本过低 | 保持 `redis==6.4.0` 重建镜像 |
| `ForwardRef._evaluate() missing 'recursive_guard'` | pydantic 1.8 + Python 3.12 | 保持最后覆盖 `pydantic==1.10.27` |
| `THESE PACKAGES DO NOT MATCH THE HASHES` | 大包下载截断 | 依赖 `--resume-retries`；重跑构建；必要时换源 |
| `BrokenPipeError` / `ProtocolError` | 下载中途断流 | 重跑构建（命中缓存）；确认 pip 已升级 |
| `404 NoSuchKey .../chrome-linux64.zip` | Chromium 镜像 host 配置错误 | 检查 `PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST` |
| `404 .../builds/ffmpeg/1011/ffmpeg-linux.zip` | ffmpeg 走了不存在的目录 | 检查 `PLAYWRIGHT_DOWNLOAD_HOST` 指向 `binaries/playwright` |
| `database is locked` | 多个容器并发迁移 | 确保 celery 容器 `RUN_INIT=0` |
| 改了 `.env` 不生效 | `restart` 不会重灌环境变量 | `up -d --force-recreate <服务>` |

---

## 八、日常运维

```bash
# 查看日志（web / nginx / celery）
docker compose logs -f --tail=200 web
docker compose logs -f --tail=200 nginx

# 进入容器
docker compose exec web bash

# 手动执行管理命令（entrypoint 已自动迁移，一般无需手动）
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser

# 重启单个服务（不重建、不换 IP）
docker compose restart nginx
```

### 8.1 代码更新 / 升级

```bash
# 1. 同步代码到服务器（确认目录正确）

# 2. 重建并替换 web 与 celery 容器
docker compose build web
docker compose up -d --force-recreate web celery-worker celery-beat

# 3. 重建 web 后必须重启 nginx（否则 502，见 5.2）
docker compose restart nginx
```

> **【易错】升级后忘记重启 nginx**：web 换了 IP，nginx 仍指向旧地址，表现为 502 且 web 日志一切正常，极易误判为应用故障。

### 8.2 备份 SQLite

卷名带 compose 项目前缀（默认取目录名，如 `easy-testing_sqlite_data`），先用 `docker volume ls` 确认真实名称：

```bash
docker volume ls | grep sqlite

docker run --rm \
  -v easy-testing_sqlite_data:/data \
  -v "$(pwd)":/backup \
  alpine tar czf /backup/sqlite-backup-$(date +%F).tgz -C /data .
```

> **【易错】卷名不是 `sqlite_data`**，而是 `<项目名>_sqlite_data`。直接写 `sqlite_data` 会挂载一个空卷，备份出空包。

---

## 九、数据持久化与迁移

- 数据库：`sqlite_data` 卷 → `/app/data/db.sqlite3`（由 `DJANGO_DB_PATH` 指定，见 compose 与 [settings.py:128](../EasyTesting/settings.py#L128)）；
- 静态/媒体：`static_volume`、`media_volume`，nginx 只读挂载；
- 截图/日志：`screenshots_volume`、`logs_volume`。

> **【易错】从旧版 compose 迁移数据**：旧版本曾把命名卷挂到 `/app`（覆盖镜像代码），现版本数据库固定在 `/app/data`。若沿用旧卷，需要把旧库复制到新卷：
> ```bash
> docker run --rm \
>   -v <旧卷名>:/old \
>   -v <新卷名>:/new \
>   alpine cp /old/db.sqlite3 /new/db.sqlite3
> ```
> 迁移前先停掉 web / celery，避免写入竞争。

---

## 十、反向代理与 HTTPS（宝塔）

两种上线方式：

1. **直接暴露端口**：浏览器访问 `http://IP:8888`，配置最简单，适合内网/测试；
2. **宝塔反代**：新建站点 → 反向代理到 `http://127.0.0.1:8888`，对外用域名 + HTTPS。

使用域名/HTTPS 时同步调整：

```ini
DJANGO_ALLOWED_HOSTS=easytesting.top,www.easytesting.top
DJANGO_CSRF_TRUSTED_ORIGINS=https://easytesting.top,https://www.easytesting.top
```

> **【易错】HTTPS 场景下 `CSRF_TRUSTED_ORIGINS` 必须写成 `https://...`**，写成 `http://` 仍会 403。
>
> **【易错】经宝塔反代后 Django 默认感知不到真实协议**（当前 settings 未配置 `SECURE_PROXY_SSL_HEADER`）。如果后续启用 secure cookie、绝对 URL 等依赖协议的功能，需要同时在 settings 中增加：
> ```python
> SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
> ```
> 并确保外层代理透传 `X-Forwarded-Proto`（容器内 nginx 已透传，[nginx.conf:103](../nginx.conf#L103)）。

---

## 十一、安全检查清单

- [ ] `DJANGO_DEBUG=False`
- [ ] `DJANGO_SECRET_KEY` 为随机值，且与其它环境隔离
- [ ] `DJANGO_ALLOWED_HOSTS` 只包含实际使用的域名/IP（正式对外时建议**只保留域名**，避免 Host 头伪造面变大）
- [ ] `DJANGO_CSRF_TRUSTED_ORIGINS` 精确到「协议+主机+端口」，不要使用通配
- [ ] `.env` 权限 `600`，且未提交进 git
- [ ] `web` 的 8000 端口未映射到宿主机（当前编排只 `expose`，正确）
- [ ] 首次部署创建管理员后，从 `.env` 删除 `DJANGO_SUPERUSER_PASSWORD`
- [ ] 数据库已有定期备份（见 8.2）

---

## 附：相关文件

| 文件 | 说明 |
|---|---|
| [Dockerfile](../Dockerfile) | 镜像构建（国内源、Playwright 分源、pydantic/redis 修正） |
| [docker-compose.yml](../docker-compose.yml) | 5 服务编排、卷与健康检查 |
| [nginx.conf](../nginx.conf) | 反向代理、静态/媒体、WebSocket 头 |
| [scripts/entrypoint.sh](../scripts/entrypoint.sh) | 启动初始化（migrate / collectstatic / 超管） |
| [.env.example](../.env.example) | 环境变量模板（键名与说明） |
