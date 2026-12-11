# 本轮：播放网页解析、观影聊天与影院布局

## 修复内容与使用方式

`https://zhuiying5.cc/play/KeGQZ8LAlX-1-1.html` 是 HTML 播放网页，不是 MP4 或 M3U8 地址。之前直接把网页赋给 `<video>`，浏览器无法解码，因此播放失败。

现在在“添加视频”中粘贴该地址，类型选“自动识别”或“视频网页”。可点击“检查 / 解析网页链接”预览解析结果并补全空标题，然后保存。已保存为自动识别的 `.html` / `/play/` 地址也会进入网页解析；若之前手动选成“原生视频”，编辑后改为“视频网页”。

播放时，后端按原站公开播放器配置获取实际媒体地址，再交给已有 HLS / DASH / 原生播放引擎。**数据库保存原始网页地址，临时媒体地址不写入数据库**；重新打开时重新获取，失效时也可点击“刷新片源”。加载和失败都有提示，并保留“原站打开”入口。

已针对该示例做真实网络验证：解析出 HLS 片源，M3U8 清单 HTTP 200、以 `#EXTM3U` 开头，跨域响应为 `Access-Control-Allow-Origin: *`。本次读取的是页面、公开播放器接口和小型清单，没有下载整部电影，也没有使用账户 Cookie。不同地区网络、源站变动、分片或浏览器解码仍会影响最终播放，不宣称已在全部设备完整播放验证。

解析器还支持包含 `<video>/<source>`、媒体元信息、常见 MacCMS JSON 配置或有限层级 iframe 的公开页面。不会执行第三方 JavaScript，不支持所有网站、登录限制或 DRM 资源；页面结构不兼容时会明确报错。所有远程请求沿用公网 DNS/IP 检查、连接地址固定、重定向检查、大小与超时限制。

## 边看边聊

- 选择公开视频后，播放器旁点击“开启边看边聊”，会用当前视频创建观影房间；也可加入已有房间或通过邀请链接进入。
- 房间还未选片时也能聊天，不再因没有视频而隐藏整个聊天区。
- 发送后立即展示服务端确认消息；相同请求编号重试返回原消息，避免重复显示。
- 输入支持中文输入法、Enter 发送、Shift+Enter 换行、表情、字数提示；发送期间继续输入的新草稿不会被迟到回执清空。
- 固定高度消息区滚动，支持收起、查看更早消息、自己的消息样式、时间与在线成员。
- 查看历史时不会自动滚到底部，出现新消息提示后可点击回到最新。
- 当前采用**每秒一次的增量轮询**，发送回执立即合并，不依赖长连接或 WebSocket；后台标签页暂停轮询，回到页面立即刷新。服务端约 45 秒未收到心跳后不再统计为在线。
- 单页保留最多 250 条消息，服务端仍保留完整历史；房主删除房间时按原有级联关系删除房间聊天，不删除片库中的电影。

## 布局

桌面端播放器与聊天区并排；聊天区可收起，宽屏模式改为上下布局。手机端自然排列并保持固定聊天高度，避免长记录撑高页面。视频控制、片库筛选、双行标题、上传表单与可折叠封面选项均已调整，颜色和边框继续使用网站主题变量。

使用隔离测试数据检查了桌面与手机布局、简约/科技/淡蓝动漫主题，不连接生产接口。单元与回归测试共 178 项后端、75 项前端通过，`npm run build` 成功；构建仍有此前第三方 CSS `@property` 和大资源块提示。

## 本轮上传命令

假设此前影院基础文件已上传；若尚未部署同步影院，先按 [CONTENT_CINEMA_DEPLOY.md](CONTENT_CINEMA_DEPLOY.md) 的完整清单上传。本清单同时携带上一轮 0026 迁移，避免漏传依赖。

本地 Windows PowerShell：

```powershell
cd D:\LLM\AIFriends\backend
scp web/urls.py ali:backend/web/urls.py
scp web/models/cinema.py ali:backend/web/models/cinema.py
scp web/views/cinema.py ali:backend/web/views/cinema.py
scp web/services/cinema_sources.py ali:backend/web/services/cinema_sources.py
scp web/services/remote_media.py ali:backend/web/services/remote_media.py
scp web/migrations/0026_movie_source_type.py ali:backend/web/migrations/0026_movie_source_type.py
scp web/migrations/0027_movie_playback_page.py ali:backend/web/migrations/0027_movie_playback_page.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

本地已经打包。上传整个 `static/frontend`，不要只挑入口 JS；其中包含 HLS、DASH、MPEG-TS 的独立资源块。`scp -r` 合并上传，不会删除服务器旧静态资源。服务器不需要安装新 Python/npm 依赖。

先在服务器备份，再迁移：

```bash
cd /home/acs/backend
mkdir -p /home/acs/backups
python3.14 - <<'PY'
import sqlite3
from pathlib import Path
from datetime import datetime
source = Path('/home/acs/backend/db.sqlite3')
if not source.is_file():
    raise SystemExit('未找到 SQLite 数据库；若使用其他数据库，请先使用对应工具备份。')
target = Path('/home/acs/backups') / ('before-cinema-page-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.sqlite3')
with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
    src.backup(dst)
print('数据库备份：', target)
PY
python3.14 manage.py migrate
python3.14 manage.py showmigrations web
```

0027 只调整视频类型的可选值，不删除任何表或业务记录。随后重启原有 Gunicorn；若一直使用前台命令，在原终端 `Ctrl+C` 停止旧进程后启动一次：

```bash
cd /home/acs/backend
gunicorn --workers 3 --worker-connections 1000 --timeout 600 --graceful-timeout 30 --bind unix:/home/acs/backend/gunicorn.sock backend.wsgi:application
```

若使用服务管理器，使用原服务的重启方式。无需更改 Nginx。浏览器强制刷新后，再重新打开已保存的视频。

**不要上传本地 `db.sqlite3`、`media/`、`.env`、`private/`、`var/` 或知识库。** 本轮新功能不清理用户历史电影、聊天和上传文件。媒体被替换或删除时仍走项目已有的引用检查与提交后清理逻辑。
