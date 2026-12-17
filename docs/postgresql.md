# 自动配置 PostgreSQL

所有命令都在仓库根目录执行。两种方式都自动生成数据库密码、配置 DATABASE_URL 并创建表和演示账号。它们各自保存独立数据，保留已有的 backend/.env 和 SQLite 数据库，不会连接系统里已经运行的 PostgreSQL 服务。默认关闭付费模型调用。

## 用 Docker 启动整个项目

需要已启动的 Docker 和较新的 Compose v2，Windows 请选择 Linux 容器模式。首次运行要联网拉取镜像并下载依赖。

~~~sh
docker compose up -d --build --wait
docker compose exec backend python demo.py credentials
~~~

第二行只在当前终端显示本机随机生成的 alice 和 bob 登录密码。打开 [搬家助手](http://127.0.0.1:5173)，复制相应密码登录。请勿把密码、截图或卷内容分享给其他人。

停止时执行以下命令。普通停止会保留数据，再次启动可继续使用原账号。

~~~sh
docker compose down
~~~

数据库在容器内部网络监听，宿主机不需要空出 5432。FastAPI 和网页只发布到本机 18080、5173 端口。首次启动时 prepare 容器写入随机密钥，正常退出的状态码为 0。数据库只向后端提供独立的普通业务角色。pgdata、credentials、bootstrap 三个数据卷需要一起保留，切勿单独删除密钥卷或使用 down -v。

## 本机已安装 PostgreSQL，可不用 Docker

需要 Python 3.12、PostgreSQL 服务端及其命令行工具 initdb、pg_ctl 和 psql。使用普通用户运行。启动前端另需 Node.js，版本见[首页](../README.md)。

在第一个终端运行以下命令并保持窗口开启。Linux 或 macOS 使用 python3 代替 python。

~~~sh
python tools/start_postgres.py
~~~

首次启动会在 .movemate 目录自动创建虚拟环境、安装后端依赖、初始化独立数据库并运行 FastAPI。数据库只使用本机回环地址的空闲端口。看到 Uvicorn 启动提示后，另开终端执行以下命令。

~~~sh
python tools/start_postgres.py --credentials
cd frontend
npm ci
npm run dev
~~~

打开前端终端显示的网址并用上面显示的随机密码登录。关闭时分别在两个终端按 Ctrl+C，后端会一并停止自己启动的数据库。再次运行相同命令会保留账号和数据。请保护 .movemate 目录，其中包含本机数据、数据库密钥和演示登录密码。

### 常遇到的问题

- **安装依赖时报错**　如果 pip 提示 `ResolutionImpossible`，请核对当前镜像是否能获取 `pydantic-core` 等依赖。脚本为本次安装放宽网络超时并跳过缓存，不改系统 pip 配置。网络恢复后重新执行启动命令即可，安装成功后会复用虚拟环境。

- **找不到 PostgreSQL**　检查是否安装了服务端。脚本会尝试系统 PATH、Windows 安装注册表以及 Linux 和 Homebrew 常用路径。也可指定实际安装目录，例如以下命令。

~~~sh
python tools/start_postgres.py --pg-bin "C:\Program Files\PostgreSQL\17\bin"
~~~

- **只想检查配置**　运行 `python tools/start_postgres.py --check`。它会执行初始化，验证连接、业务角色和账号后自动停止。已在当前环境安装 backend/requirements.txt 时，可加 `--use-current-python` 跳过虚拟环境创建和依赖安装。
- **端口被占用**　先停止自己启动的另一个 MoveMate 实例。请勿同时运行 Docker 方案和本机方案。
- **启动失败**　Docker 方案执行 `docker compose ps -a` 和 `docker compose logs db backend`。本机方案查看 .movemate/postgres.log。分享日志前请先检查个人数据和密钥。
- **需要接入 Hermes 或自建数据库**　按[首页](../README.md)手动运行后端并配置 backend/.env。自动演示环境会隔离这些配置，避免误用原有数据库或模型密钥。
