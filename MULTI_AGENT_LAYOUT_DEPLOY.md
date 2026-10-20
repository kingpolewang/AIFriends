# Agent 聊天室布局与暂停控制

聊天页面采用「房间列表 + 聊天区」布局。聊天区固定高度，消息列表独立滚动；单条长发言桌面端最多 240px、手机端最多 200px，超出部分在消息框内滚动。用户向上阅读时停止自动跟随，并提供「查看最新消息」。移动端房间列表横向滚动。

「房间配置」打开可滚动的弹窗，系统提示词、聊天频率和每位 Agent 的详细设置分别折叠。名称、模型和 API 来源保留在摘要中；地址、密钥、角色提示词和连接测试展开后编辑。网站的主题、字体和颜色变量继续生效。

## 讨论控制

- 暂停：保留当前发言位置，暂停向页面输出和后续 Agent 调度。
- 继续：接着输出同一条消息，不重发用户消息，不新建一轮。
- 打断：结束本轮讨论，保留已收到的内容，不再启动下一位 Agent；可继续发送新的问题。
- 本轮发起人、房主或后台管理员可以控制讨论，其余已授权用户可以查看。
- 切换到其他房间或离开页面会结束自己发起的当前讨论；点击正在讨论的同一房间不会清空消息。
- 正在讨论或暂停时不能保存房间配置；请先打断或等待完成。

讨论状态由数据库共享，支持多个 Gunicorn 进程。输出内容会周期性保存，暂停和结束时也会保存。异常退出的讨论通过租约释放，不会永久锁住房间。每个房间同时只允许一轮活动讨论，防止重复启动。

暂停控制的是本网站的输出与发言调度；普通 Chat Completions 接口没有通用的「暂停模型计算」协议，上游可能继续计算少量内容。服务端使用有界队列限制缓存；打断会关闭上游连接。控制状态检查约每 200ms 一次。

## 上传命令

本次已运行前端构建，产物位于 `backend/static/frontend/`，匹配模板位于 `backend/web/templates/index.html`。以后修改前端后，先在 `frontend` 执行 `npm.cmd run build`。

下面命令在本地 PowerShell 执行，继续使用服务器别名 `ali`。包含前几轮新增的在线听歌及 API 服务依赖，避免只上传路由文件后缺少导入模块。

```powershell
cd D:\LLM\AIFriends\backend
scp web/models/collaboration.py ali:backend/web/models/collaboration.py
scp web/models/__init__.py ali:backend/web/models/__init__.py
scp web/models/listening.py ali:backend/web/models/listening.py
scp web/services/multi_agent_runs.py ali:backend/web/services/multi_agent_runs.py
scp web/services/multi_agent_permissions.py ali:backend/web/services/multi_agent_permissions.py
scp web/services/ai_sse.py ali:backend/web/services/ai_sse.py
scp web/views/multi_agent.py ali:backend/web/views/multi_agent.py
scp web/views/listening.py ali:backend/web/views/listening.py
scp web/views/user/account/get_user_info.py ali:backend/web/views/user/account/get_user_info.py
scp web/admin.py ali:backend/web/admin.py
scp web/urls.py ali:backend/web/urls.py
scp web/migrations/0019_listeningentry_listeningroom_listeningentry_room_and_more.py ali:backend/web/migrations/0019_listeningentry_listeningroom_listeningentry_room_and_more.py
scp web/migrations/0020_multiagentmessage_status_multiagentrun_and_more.py ali:backend/web/migrations/0020_multiagentmessage_status_multiagentrun_and_more.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

先上传静态资源，再上传匹配的模板。命令只上传代码、迁移和构建资源，不上传本地 `db.sqlite3`、`.env`、`media/` 或向量数据。新迁移添加讨论状态表、消息状态和关联，旧消息保留；没有清空数据的操作。服务器应已具有 0001–0018 的原有迁移文件。

随后在服务器执行：

```bash
cd /home/acs/backend
python3.14 manage.py migrate
```

完成后重启 Gunicorn。原来的 `sync` 每个 worker 同时处理一个请求，多个暂停的 SSE 连接可能占满 worker，让控制按钮的请求排队。建议把现有启动命令改为下面的线程模式，Socket 路径与 Nginx 配置保持一致。`gthread` 和 `threads` 的用途见 [Gunicorn 官方设置说明](https://gunicorn.org/reference/settings/#threads)。

```bash
gunicorn --workers 3 --worker-class gthread --threads 8 \
  --worker-connections 1000 --timeout 600 --graceful-timeout 30 \
  --bind unix:/home/acs/backend/gunicorn.sock backend.wsgi:application
```

如果用 systemd 管理 Gunicorn，把其 `ExecStart` 中的启动参数改为上述参数，再重新加载并重启原有服务。不要同时在同一个 Socket 上启动第二个 Gunicorn。线程数量可按服务器资源与并发量调整。

## 验证

新增后端测试 `web.test_multi_agent_runs`，覆盖暂停/继续、首字前打断、保存部分输出、禁止下一位发言、断线释放、权限、重复启动、租约过期、讨论中修改配置及房间删除。上游 API 使用模拟响应，不调用真实账号。

```bash
python manage.py test web.test_multi_agent_runs web.test_ai_sse web.test_multi_agent_permissions
```

若需在服务器执行测试，额外上传对应的 `web/test_multi_agent_runs.py`、`web/test_ai_sse.py` 和 `web/test_multi_agent_permissions.py`；这些文件不是正常运行所必需。

本地前端测试命令：

```powershell
cd D:\LLM\AIFriends\frontend
node --import ./tests/register-music-loader.mjs --test tests/*.test.mjs
```
