# 房间加载修复与后台管理更新

本地检查确认：此前数据库只迁移到 0018，尚未执行 0019、0020。新代码读取 `MultiAgentRun` 和消息状态字段时会查询失败。服务器是否有同样问题，应通过下面的 `showmigrations` 命令确认。

本地已先备份数据库，再应用这两项迁移，原有业务表的记录数量保持不变。服务器仍需单独执行迁移；不要上传本地数据库。

## 本次修改

- 房间接口在读取房间、创建房间和发送消息之前检查必要的数据表与字段。未升级时返回可识别的 503 和迁移提示，不会先创建房间再报错。
- 前端分别处理加载失败与未授权，失败时可以重新加载；检测非预期接口内容并设置加载超时。
- 批量查询活动讨论和参与者，避免房间数量增加后逐个查询数据库。
- 后台完善用户外观、博客/标签、角色/音色、好友/对话、系统提示词、Agent 房间/消息/讨论记录、在线聊天室/成员/消息、音乐/歌单/一起听歌的管理入口。
- 后台支持关键词搜索、筛选、分页、歌单歌曲与房间成员的关联编辑、Agent 折叠配置。讨论记录可批量暂停、继续和打断，打断保留已生成内容。
- Agent 密钥使用密码框，不回显已保存值；留空保留，切换系统 API 并保存时清除自定义配置。活动讨论期间禁止修改或删除当前 Agent 配置。
- 后台修改歌曲或听歌队列会更新听歌房间版本，使在线用户能刷新相关信息。

## 本轮上传命令

本轮前端构建已完成。下面在本地 PowerShell 执行，沿用 `ali`。0019、0020 如果此前已上传，可省略对应两条上传命令，但仍应检查服务器的迁移状态。

```powershell
cd D:\LLM\AIFriends\backend
scp web/admin.py ali:backend/web/admin.py
scp web/services/multi_agent_schema.py ali:backend/web/services/multi_agent_schema.py
scp web/views/multi_agent.py ali:backend/web/views/multi_agent.py
scp web/migrations/0019_listeningentry_listeningroom_listeningentry_room_and_more.py ali:backend/web/migrations/0019_listeningentry_listeningroom_listeningentry_room_and_more.py
scp web/migrations/0020_multiagentmessage_status_multiagentrun_and_more.py ali:backend/web/migrations/0020_multiagentmessage_status_multiagentrun_and_more.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

这些命令以此前的多 Agent 布局更新代码已同步为前提。若此前未上传，请先按 `MULTI_AGENT_LAYOUT_DEPLOY.md` 同步相关模型、服务和路由。

## 服务器操作

在服务器后端目录执行，解释器沿用当前服务使用的 Python：

```bash
cd /home/acs/backend
python3.14 manage.py showmigrations web
python3.14 manage.py migrate
python3.14 manage.py showmigrations web
```

确认 0019、0020 前均显示 `[X]`，再重启原有 Gunicorn 服务并刷新浏览器。若要检查后台配置：

```bash
python3.14 manage.py check --tag admin
```

不需要修改 Nginx，不上传 `.env`、`db.sqlite3`、`media/`、向量数据或本地备份。迁移新增表和字段，不清空已有业务数据。本轮没有新增第三方依赖，也没有新增迁移文件。

## 测试

新增 `web/test_room_loading_admin.py`：覆盖缺表/缺字段时的诊断、禁止未迁移时创建房间、授权状态、批量查询数量、所有业务模型后台列表、后台搜索与编辑页、密钥保留、讨论控制和队列更新。

测试使用独立测试数据库和模拟 API，不调用真实模型服务。
