# 本轮更新：好友聊天与博客隐私

## 功能

好友页改为响应式卡片、名字和介绍搜索、明确的加载和失败重试状态。聊天面板使用网站主题与字体，新增表情、消息复制、已加载记录搜索、已加载记录导出、回到最新、语音回复开关和停止接收操作。不同好友的未发送草稿分别暂存于当前页面，关闭后再次打开可恢复；刷新页面后不保留。

流式文字合并更新，阻止重复并发发送，并兼容中文输入法确认。关闭聊天会取消网页请求、停止本地音频和录音。后端保留已接收的部分回复，长回复最多保存 20000 字符；关闭语音回复时走纯文字路径，不调用语音合成。生成进程的退出仍取决于上游请求何时返回，取消网页请求不代表服务商立即停止计费。

语音流程补齐 `finish-task` 结束事件，协议依据：[CosyVoice 官方 WebSocket 文档](https://help.aliyun.com/en/model-studio/cosyvoice-websocket-api)。长期记忆恢复为注释约定的每五轮更新，近期多轮历史继续参与每轮对话。模型及 API 配置保持项目现有方式。

博客新增 `is_public` 字段与大厅排序组合索引：

- **公开展示**：进入博客大厅和搜索，所有用户可阅读。
- **仅自己可见**：不进入大厅和搜索；详情接口仅作者及管理员可访问，其他人收到与不存在文章相同的 404。
- 创建页、编辑页和管理页均可调整可见范围；管理页支持直接切换，不传输全文。
- 私密文章详情禁用浏览器及共享缓存；admin 可按公开状态筛选。
- 已有文章默认保持公开，旧客户端编辑时未提供可见范围不会意外公开私密文章。

**权限范围**：本轮控制文章正文接口与列表的可见性。现有 `/media/` 图片仍由静态服务提供；已分享的图片直链不会随正文权限变更被撤回。页面选择私密时也会提示这一点。

## 1. 先在服务器备份 SQLite 数据库

服务器执行，备份文件使用时间戳，不覆盖现有数据：

```bash
cd /home/acs/backend
python3.14 - <<'PY'
import sqlite3
from datetime import datetime
from pathlib import Path
folder = Path('backups')
folder.mkdir(exist_ok=True)
target = folder / f'before-blog-privacy-{datetime.now():%Y%m%d-%H%M%S}.sqlite3'
with sqlite3.connect('db.sqlite3') as source, sqlite3.connect(target) as backup:
    source.backup(backup)
print(target)
PY
```

## 2. 本机 PowerShell 上传本轮文件

本轮有后端改动，不能只上传前端。以下命令假定之前的 0020 迁移及功能已部署：

```powershell
cd D:\LLM\AIFriends\backend
scp web/admin.py ali:backend/web/admin.py
scp web/urls.py ali:backend/web/urls.py
scp web/models/blog.py ali:backend/web/models/blog.py
scp web/models/friend.py ali:backend/web/models/friend.py
scp web/services/blog_visibility.py ali:backend/web/services/blog_visibility.py
scp web/views/blog/get_all_blog.py ali:backend/web/views/blog/get_all_blog.py
scp web/views/blog/blog/create_blog.py ali:backend/web/views/blog/blog/create_blog.py
scp web/views/blog/blog/update_blog.py ali:backend/web/views/blog/blog/update_blog.py
scp web/views/blog/blog/get_blog_detail.py ali:backend/web/views/blog/blog/get_blog_detail.py
scp web/views/blog/blog/get_my_list.py ali:backend/web/views/blog/blog/get_my_list.py
scp web/views/blog/blog/visibility.py ali:backend/web/views/blog/blog/visibility.py
scp web/views/friend/get_list.py ali:backend/web/views/friend/get_list.py
scp web/views/friend/message/get_history.py ali:backend/web/views/friend/message/get_history.py
scp web/views/friend/message/chat/chat.py ali:backend/web/views/friend/message/chat/chat.py
scp web/migrations/0021_blog_is_public.py ali:backend/web/migrations/0021_blog_is_public.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

不上传本地 `db.sqlite3`、`.env`、`media/`、备份或向量数据库；不覆盖服务器上的用户数据。不需要安装新依赖。

## 3. 服务器执行迁移并重启

```bash
cd /home/acs/backend
python3.14 manage.py migrate
```

成功后按原有方式重启 Gunicorn，使用 systemd/Supervisor 时重启相应服务，再刷新浏览器。不修改 Nginx。继续沿用上一轮建议的 gthread 启动参数，避免 SSE 长连接占满 sync worker。

迁移 0021 添加公开状态和索引，并调整好友回复的最大保存长度；不删除文章、用户、好友或历史消息。

## 验证

- 96 项后端回归测试通过，覆盖博客权限、大厅和搜索、作者与管理员访问、好友历史、中断保存、语音结束协议以及已有功能。
- 最后修改后再次通过 13 项相关后端测试；模型与迁移状态一致。
- 37 项前端测试通过，包括实际 Vue 聊天组件的输入法、防重复发送、取消请求、保留流式末尾和好友草稿隔离。
- 生产构建成功。现有大分包和 daisyUI `@property` 警告仍存在。
- 本机数据库已备份到 `D:\LLM\.tmp\database-backups\aifriends-before-0021-20261020-122823.sqlite3` 后完成迁移；34 张既有表的行数保持一致，外键检查通过。
- 浏览器工具初始化失败，未完成实际浏览器视觉、麦克风和音频播放验收；未调用真实模型或语音服务。
