# 本轮：多格式视频链接、音乐定时关闭

> 后续增加的播放网页解析、观影聊天与迁移 0027，见 [CINEMA_PAGE_CHAT_DEPLOY.md](CINEMA_PAGE_CHAT_DEPLOY.md)。该文包含最新的增量上传命令。

## 使用方式

同步影院的“上传 / 添加视频”中填写**媒体直链**，选择“链接播放类型”。默认根据扩展名或 `format/type/mime/content_type` 参数识别；无后缀、签名地址识别不准时手动选择 HLS、DASH、HTTP-FLV、MPEG-TS 或原生视频。

| 类型 | 本轮播放方式 |
| --- | --- |
| MP4、WebM、Ogg/OGV、M4V 等浏览器支持的媒体 | HTML video 原生播放 |
| M3U8 / HLS | 浏览器原生 HLS 优先，否则按需加载 hls.js |
| MPD / MPEG-DASH | 按需加载 dash.js |
| HTTP-FLV、HTTP MPEG-TS | 按需加载 mpegts.js |

协议选择存入 `Movie.source_type`，编辑视频、重新进入和共同观影均保留。旧视频默认 `auto`，不改动视频文件与地址。切换片源或离开页面销毁旧播放引擎，较晚返回的组件加载不会覆盖新视频。

这不等于支持任意容器或网站页面：B 站网页地址仍不是视频直链；AVI/MKV 不会自动转码；受 DRM 保护的资源需要相应授权。外站清单、分片、密钥请求须允许网页跨域，视频编码也须受浏览器支持；HTTPS 网站应使用 HTTPS 媒体。投屏还取决于电视与浏览器对片源的支持。

组件依据官方能力接入：[hls.js](https://github.com/video-dev/hls.js)、[dash.js](https://github.com/Dash-Industry-Forum/dash.js)、[mpegts.js](https://github.com/xqq/mpegts.js)。本次验证覆盖协议识别、引擎初始化/销毁和切换竞态；未声称完成所有浏览器、真实流地址及电视的兼容实测。

音乐开始播放后，底部播放栏点击“⏱ 定时”：

- 预设 15 / 30 / 60 / 90 / 120 分钟，或自定义 1–240 分钟。
- 选择“播完当前歌曲后关闭”，本首结束不再自动播放下一首。
- 支持修改、取消；按钮显示剩余时间。
- 到时清空本机播放队列并收起播放器；一起听歌时仅退出当前用户，不向房间发送暂停或结束指令。
- 使用绝对截止时间，页面切换保留计时；回到页面会检查是否超时。浏览器完全冻结时无法保证在冻结期间准点执行，恢复后立即检查。
- 定时仅属于本次播放器会话，不保存数据库；刷新网页不会恢复计时。手动关闭播放器会取消计时。

## 本轮上传命令

以下假设**之前的同步影院和迁移 0024 / 0025 已上传**。若还没上传，先按照 [CONTENT_CINEMA_DEPLOY.md](CONTENT_CINEMA_DEPLOY.md) 的完整清单操作。服务器缺少影院基础模型时，不能只上传本轮文件。

本地已安装三个播放器依赖、完成打包，无需服务器安装 Node 或这些 npm 包。Windows PowerShell 执行：

```powershell
cd D:\LLM\AIFriends\backend
scp web/models/cinema.py ali:backend/web/models/cinema.py
scp web/views/cinema.py ali:backend/web/views/cinema.py
scp web/migrations/0026_movie_source_type.py ali:backend/web/migrations/0026_movie_source_type.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

必须上传**整个** `static/frontend`，其中新增了独立 HLS、DASH、MPEG-TS 播放器资源块；仅上传入口 JS 会导致点击播放才出现缺失资源。`scp -r` 合并上传，不删除服务器旧资源块；完成迁移、重启后浏览器强制刷新。

本轮没有修改 Nginx 配置，没有新增 Python 依赖。`frontend/package.json` 与 `package-lock.json` 用于保留源码依赖，本地构建好的静态目录上传后，服务器不需要这两个文件。之后重建可执行：

```powershell
cd D:\LLM\AIFriends\frontend
npm.cmd ci
npm.cmd run build
```

服务器备份 SQLite 数据库后迁移：

```bash
cd /home/acs/backend
mkdir -p /home/acs/backups
python3.14 - <<'PY'
import sqlite3
from datetime import datetime
from pathlib import Path
source = Path('/home/acs/backend/db.sqlite3')
if not source.is_file():
    raise SystemExit('未找到 SQLite 数据库；若使用其他数据库，请先用相应工具备份。')
target = Path('/home/acs/backups') / ('before-video-type-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.sqlite3')
with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
    src.backup(dst)
print('备份完成：', target)
PY
python3.14 manage.py migrate
python3.14 manage.py showmigrations web
```

随后重启现有 Gunicorn。若仍按之前的方式在终端前台运行，先在原终端按 `Ctrl+C` 停止旧进程，再执行一次：

```bash
cd /home/acs/backend
gunicorn --workers 3 --worker-connections 1000 --timeout 600 --graceful-timeout 30 --bind unix:/home/acs/backend/gunicorn.sock backend.wsgi:application
```

不要同时启动两组 Gunicorn 争用同一个 socket。若服务器通过服务管理器启动，应使用该服务原有的重启方式。

**不要上传本地 `db.sqlite3`、`media/`、`.env`、`private/`、`var/` 或向量库目录。** 本轮迁移只增加视频类型字段，不清空用户或媒体数据；替换媒体文件仍沿用项目现有的提交后引用检查与旧文件清理。

## 本地验证

- 后端隔离 SQLite 测试：168 项通过，覆盖影院协议字段、权限与房间元信息等。
- 前端测试：72 项通过，覆盖协议/片源切换、定时截止、队列停止、共同听歌退出及迟到响应。
- `npm run build` 成功，256 个模块；播放器库生成独立按需加载资源块。
- 已备份本地数据库并应用 0026，对比原有 41 张表的原字段与行数据，全部保留。
- 构建仍有第三方 DaisyUI `@property` 优化提示及大资源块提示，不影响本次构建成功。
