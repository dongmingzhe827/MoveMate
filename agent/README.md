# Hermes 插件（可选）

本地试算、登录后的任务管理、按最低价生成草稿、人工确认和待办都能离线使用。只有调用 AI 时才需要 Hermes Gateway 和可用的模型。

## 安装两个插件

选择一个独立的 Hermes 配置目录。以下路径相对于该目录。将两个插件放在同一层，避免将整个 agent 目录当作一个插件安装。

| 仓库文件 | Hermes 配置目录下的目的路径 |
| --- | --- |
| agent/__init__.py 和 agent/plugin.yaml | plugins/movemate/ |
| agent/movemate_planner/__init__.py 和 plugin.yaml | plugins/movemate_planner/ |

在 Hermes 中启用这两个插件和对应工具集，确认已注册 movemate_quote、move_conditions、move_items、move_compare 和 move_save_draft。插件所需的 hermes_cli 由 Hermes 环境提供。

## 连接本地服务

1. 将 MoveMate 后端和 Gateway 运行在同一个本地网络环境。插件访问 127.0.0.1 的 18080 端口，Gateway 默认地址为 http://127.0.0.1:8643/v1 。
2. 开启 Hermes 的 API 服务，设置 API_SERVER_KEY。复制 backend/.env.example 为 backend/.env，将 HERMES_API_KEY 设为相同的值。按实际情况修改 HERMES_BASE_URL 和 HERMES_MODEL。
3. 另外生成一个独立密钥，例如在本机执行下面的命令。把结果设为 Hermes 配置目录中 .env 与 backend/.env 里的 MOVEMATE_TOOL_KEY。请勿把真实密钥提交到仓库。
4. 重启两端。登录后，在已有搬家任务中发送“请查报价”。运行记录应出现 move_compare 和对应的结果，资料不全时会列出缺项。使用付费模型会产生费用。

~~~sh
python -c "import secrets; print(secrets.token_hex(32))"
~~~

## 故障排查

- 出现“请配置 HERMES_API_KEY”时先检查后端 .env，修改后重启后端。
- Gateway 返回 403 时检查 API_SERVER_KEY，并确认支持通过 X-Hermes-Session-Id 继续会话。
- 业务工具返回 403 时检查双方 MOVEMATE_TOOL_KEY 和 Hermes 会话标识。运行 ID 由后端在每轮生成，不能复用。
- 插件只负责查询、物品操作和保存草稿。方案确认需要登录用户在页面上完成。
