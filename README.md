# MoveMate · 搬家规划与入住助手

把一份搬家清单、几家报价和最迟搬完时间放在一起比较。先看哪些商家能在预算和时间内完成，再保存草稿、人工确认、逐项跟进待办。

Vue 3 + TypeScript 前端通过同源 `/api` 访问 FastAPI。可选的 Hermes Agent 插件可以查询任务、维护清单、比较报价和保存草稿。确认方案由用户在网页完成。

![MoveMate 快速估价，6 箱费用预估为 620 元](docs/estimate.png)

## 快速启动，自动配置 PostgreSQL

安装 Docker 和 Compose v2，启动 Docker 后执行以下命令。首次运行需要联网拉取镜像。Windows 请使用 Linux 容器。

~~~sh
git clone https://github.com/dongmingzhe827/MoveMate.git
cd MoveMate
docker compose up -d --build --wait
docker compose exec backend python demo.py credentials
~~~

打开 [MoveMate](http://127.0.0.1:5173)，点击右上角“登录”。最后一条命令会显示本机生成的 `alice` 和 `bob` 密码。请勿公开这些密码。

启动时会自动创建 PostgreSQL 数据库、普通业务账号和表，把 `DATABASE_URL` 传给后端进程。无需手写 `.env`，也不用在本机安装 Python、Node.js 或 PostgreSQL。数据库仅在容器内部开放。自动演示模式关闭外部 AI 调用，照常支持试算、比价、生成草稿和确认待办。

停止使用 `docker compose down`。再次启动可用 `docker compose up -d --wait`，数据与账号保留。请保留全部数据卷，避免丢失本机生成的密码。

### 已安装 PostgreSQL 的本机启动方式

需要 Python 3.12、PostgreSQL 服务端工具和 Node.js。终端一在仓库根目录运行以下命令，Linux 或 macOS 可将 `python` 换成 `python3`。

~~~sh
python tools/start_postgres.py
~~~

脚本会在 `.movemate/` 中准备 Python 环境和独立 PostgreSQL 实例，使用本机空闲端口并自动配置 `DATABASE_URL`。看到后端启动成功后，在仓库根目录另开终端。

~~~sh
python tools/start_postgres.py --credentials
cd frontend
npm ci
npm run dev
~~~

访问前端终端显示的地址。关闭时在两个终端分别按 Ctrl+C。详见[数据库自检、路径设置与常见问题](docs/postgresql.md)。

<details>
<summary>手动启动，使用 SQLite 或已有数据库</summary>

需要 Python 3.12 和 Node.js 22.18+（22.x）或 24.12+。在仓库根目录打开两个终端。

**终端一**　先启动后端。

~~~sh
cd backend
python -m venv .venv
~~~

- Windows PowerShell 执行 `.\.venv\Scripts\Activate.ps1`。如本机不允许运行激活脚本，可将下面的 `python` 换为 `.\.venv\Scripts\python.exe`。
- Linux 或 macOS 可用 `python3` 创建环境，再执行 `. .venv/bin/activate`。

~~~sh
python -m pip install -r requirements.txt
python init_db.py
python main.py
~~~

初始化时为 `alice`、`bob` 分别设置 8 到 200 个字符的本地密码，输入时终端不回显。重复初始化会保留已有账号。默认数据保存在 `backend/movemate.db`。可访问 [API 文档](http://127.0.0.1:18080/docs) 或 [6 箱估价接口](http://127.0.0.1:18080/api/quote?boxes=6)。

**终端二**　运行前端。

~~~sh
cd frontend
npm ci
npm run dev
~~~

打开终端显示的地址，默认是 [localhost:5173](http://localhost:5173)。如后端另用其他端口，在启动前端前设置 `MOVEMATE_BACKEND`。详见[前端说明](frontend/README.md)。

</details>

## 试一笔搬家报价

1. 登录 `alice`，创建任务，按默认值添加 6 箱纸箱。按“件”记录的物品不计入箱数。
2. 添加商家，填写基础费 380 元、每箱 30 元、楼层费 60 元、明天 09:00 开始、时长 60 分钟。
3. 在“搬家条件”里保存预算 700 元、明天 12:00 前完成。页面时间按北京时间填写。
4. 点击“生成最低价可行草稿”。预计总价为 **620 元**，10:00 搬完。确认后展开待办，勾选一项再刷新检查进度。

[查看工作台示例](docs/workspace.png) · [查看手机布局](docs/mobile.png)

快速估价使用内置示例费率。草稿取自当前任务已保存的报价，缺少费用或时间时需要补齐。修改清单、报价或条件后，旧草稿会标示过期。

## 可选配置

- **连接现有 PostgreSQL**　手动启动时，复制 `backend/.env.example` 为 `backend/.env`，设置专用数据库的 `DATABASE_URL`，再运行初始化脚本。未设置时，手动启动默认使用 SQLite。
- **对话与工具**　按 [Hermes 插件说明](agent/README.md) 配置本地网关、工具和密钥。未配置时仍可使用上面的完整手动流程。Agent 的运行轨迹可通过 SSE 跟踪。请保管好密钥和运行记录，避免提交个人地址或真实订单。

## 回归测试

在已激活虚拟环境的 `backend` 目录执行 `python -m pytest -q`，默认创建临时 SQLite 数据库。测试 PostgreSQL 时，设置 `MOVEMATE_TEST_DATABASE_URL` 指向专用的 `movemate_test` 数据库，测试会创建并清理独立 schema。用例不需要付费模型。

在 `frontend` 目录执行 `npm test` 和 `npm run build`，分别检查箱数、事件流、代理行为以及 TypeScript 和生产构建。

- [报价和版本规则](backend/plan_service.py) · [草稿与待办接口](backend/moves_api.py)
- [工具执行与超时管理](backend/plan_runs.py) · [运行记录及事件流](backend/run_api.py)
- [页面入口](frontend/src/App.vue) · [规划与待办](frontend/src/components/PlanDesk.vue)
