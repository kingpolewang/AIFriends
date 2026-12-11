# 本轮更新：博客图片清理、音乐分享与同步影院

> 后续新增的视频格式、音乐定时关闭与迁移 0026，见 [VIDEO_TIMER_DEPLOY.md](VIDEO_TIMER_DEPLOY.md)。本文保留影院基础功能的完整部署清单。

> 最新播放网页解析、观影聊天与迁移 0027，见 [CINEMA_PAGE_CHAT_DEPLOY.md](CINEMA_PAGE_CHAT_DEPLOY.md)。

## 已完成的功能

### B 站视频转音乐

修复了本次链接的两个实际问题：页面缺少 yt-dlp 预期的 `initial state`；音频 CDN 使用 8082 端口，原校验只允许 80/443。

现在在该类页面解析失败时，使用同一任务的 Cookie、yt-dlp 请求链路和签名实现读取 B 站元信息。仅视频处理器允许 B 站 `*.bilivideo.cn` / `*.bilivideo.com` CDN 的高端口；DNS、公网 IP、重定向和大小限制继续检查，普通图片与用户输入链接仍采用原端口限制。实现参考 [yt-dlp 官方 B 站提取器](https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/bilibili.py)。不会回退到其他用户或服务器的共享 Cookie。

导入记录现在显示任务编号、错误分类和 yt-dlp 版本，便于区分 DNS、网络、风控、格式及解析器兼容问题。封面链接可以选择保存到服务器或仅保存 URL。

已在隔离数据库、临时目录中，用 `https://www.bilibili.com/video/BV19hH66fEWP/` 完成真实下载、转换和封面保存：MP3 时长 222 秒，音频文件 5,324,634 字节。没有使用真实 Cookie，没有在本地项目音乐库或服务器上新增测试歌曲，临时文件已随测试清理。

### 博客发布与图片

- 发布接口支持 JSON、普通表单与 multipart；兼容没有标签的请求，并修复缺少用户资料记录时无法发布的问题。
- 发布按钮会明确提示缺少的标题或正文；保留一个发布入口，去掉重复的发布、保存草稿按钮，继续自动保存本机草稿。
- **博客正文与封面的 URL 输入只保存链接，不调用图片下载或上传接口。** 正文中直接写 `![描述](https://example.com/image.jpg)` 同样直接加载外站图片。
- 只有粘贴图片文件、选择本地图片上传时才保存文件；正文上传关联到用户及当前草稿编号，发布或更新后检查哪些上传仍被引用。
- 本次草稿上传但从正文移除的图片，会在成功发布后清理；修改文章删除已使用的上传图片后也会清理。其他草稿、其他用户和仍被文章引用的图片会保留。
- 编辑旧文章时会识别此前按本站规则保存的正文图片，接入同一清理机制。无法归属到文章的历史未关联文件可用后面的预览命令检查。
- 外站链接可能受防盗链、过期、HTTPS 混合内容等因素影响；只保存 URL 不会把外站图片变成本地文件。

### 全站旧文件清理

统一的模型信号覆盖当前接口、模型 `save()`、admin 修改、清空文件和删除操作，适用于头像、网站背景、角色图片、博客封面、音乐音频/封面、歌单封面、电影视频/封面等文件字段。

清理在数据库事务提交后执行，重新检查所有模型中的文件引用和博客正文引用。事务回滚保留旧文件，仍有引用的文件、默认头像和外部 URL 不删除。更换文字字段会更新原记录；不会清空用户、博客、聊天室记录等正常业务数据。

博客替换或移除标签时，也会清理不再关联任何文章的旧标签，保留共享标签和预先创建的备用标签。导入任务的 Cookie、临时下载目录仍沿用之前的任务结束清理机制。

存储服务异常时保留文件并记录警告，避免把已成功的编辑显示为失败；可通过后面的审计命令重试清理。直接 SQL 或 `QuerySet.update()` 修改文件字段不会触发 Django 保存信号，后续扩展代码应通过模型保存接口替换文件。

### 歌单与单曲分享

- 创建、编辑歌单时选择公开或私密，支持名称、简介、本地/URL 封面。
- 歌单面板支持全部、我的、公开筛选；详情可播放、移除、上移/下移、删除和复制为自己的私密歌单。
- 修改、排序和删除仍只允许歌单所有者，私密歌单不能被其他用户读取或复制。
- 歌单列表采用轻量摘要，播放或管理时再读取完整歌曲列表；摘要不携带整段歌词。
- 歌曲更多操作中可复制 `/music/share/<歌曲ID>` 分享链接。该页面及专用读取接口允许未登录用户播放、查看歌词；不能借分享接口修改或删除歌曲。删除原歌曲后分享链接返回不存在。

### 紧凑布局与折叠

缩小首页、博客、角色创作、音乐和聊天室等页面上方的介绍区域。视频提取、一起听歌房间、博客发布设置与大纲、同步影院房间等区域支持折叠，展开/收起选择保存在当前浏览器，折叠不会销毁表单或中断后台任务。

### 同步影院

左侧导航新增“同步影院”，地址 `/cinema`，登录后使用。

- 片库支持标题/简介搜索、分类、我的上传、收藏、观看记录与排序。
- 可上传 MP4、WEBM、M4V、OGV，或添加浏览器可直接播放的视频 URL。B 站网页地址不是播放器直链，不能直接作为此处视频源。
- 默认应用上传上限 1GB，仍受服务器上传限制约束。支持上传进度、保存状态，上传中防止误切页面。
- 视频可编辑标题、分类、简介、公开状态和封面，也可替换本地视频或直链。更换片源会清理不再使用的旧文件，并重置播放位置；收藏保留。
- 播放器提供进度、音量、倍速、宽屏、全屏、画中画、电视模式与原生投屏。快捷键：空格/K 播放暂停，方向键快进/后退，F 全屏，M 静音。
- 创建/加入观影房间，通过服务端时钟同步播放、暂停、跳转和倍速；房主可选择独占控制或允许成员共同控制。
- 房间提供在线成员、文本聊天、常用表情、邀请链接、退出与房主删除。聊天请求有唯一编号，避免重试重复发送。
- 邀请链接需要登录，登录后返回原邀请页面。单曲分享页面则不要求登录。
- 房间采用版本校验防止并发覆盖；未变化的轮询不重复传输完整片源信息，聊天只读取新消息，离开房间后忽略迟到响应。
- 电影、观影房间、成员、消息、个人观看记录及博客上传图片均已纳入 admin。

投屏使用浏览器原生 Remote Playback / AirPlay，实际支持取决于浏览器、电视和同一网络中的设备；电视模式也支持更大的控件及焦点提示。参见 [Remote Playback API](https://developer.mozilla.org/en-US/docs/Web/API/Remote_Playback_API)。没有实现通用 DLNA 服务或需要额外 SDK 的投屏协议。没有进行实体电视和真实浏览器视觉验收。

公开视频可用于共同观影；私密视频只出现在自己的片库中。上传文件继续通过既有 `/media/` 静态路径提供，片库私密不等于媒体直链加密或签名授权，这与此前博客图片的可见性规则一致。

## 本轮上传与迁移

以下假定上轮 `0023` 已部署，服务器目录仍为 `/home/acs/backend`，SSH 别名为 `ali`。没有自动上传或修改服务器。

### 1. 服务器暂停导入处理进程并备份

若已使用之前注册的服务：

```bash
sudo systemctl stop aifriends-media-import
```

若在终端前台运行 `run_media_imports`，在该终端按 Ctrl+C 暂停。然后备份服务器自己的 SQLite：

```bash
cd /home/acs/backend
python3.14 - <<'PY'
import sqlite3
from pathlib import Path
from datetime import datetime
folder = Path('backups')
folder.mkdir(exist_ok=True)
target = folder / f'before-content-cinema-{datetime.now():%Y%m%d-%H%M%S}.sqlite3'
with sqlite3.connect('db.sqlite3') as source, sqlite3.connect(target) as backup:
    source.backup(backup)
print(target)
PY
```

### 2. 本机 PowerShell 上传代码与构建产物

```powershell
cd D:\LLM\AIFriends\backend
ssh ali "mkdir -p /home/acs/backend/web/management/commands"
scp requirements-media.txt ali:backend/requirements-media.txt
scp backend/settings.py ali:backend/backend/settings.py
scp web/apps.py ali:backend/web/apps.py
scp web/admin.py ali:backend/web/admin.py
scp web/urls.py ali:backend/web/urls.py
scp web/models/__init__.py ali:backend/web/models/__init__.py
scp web/models/image_field.py ali:backend/web/models/image_field.py
scp web/models/blog_image.py ali:backend/web/models/blog_image.py
scp web/models/cinema.py ali:backend/web/models/cinema.py
scp web/models/media_import.py ali:backend/web/models/media_import.py
scp web/models/blog.py ali:backend/web/models/blog.py
scp web/models/character.py ali:backend/web/models/character.py
scp web/models/music.py ali:backend/web/models/music.py
scp web/models/user.py ali:backend/web/models/user.py
scp web/migrations/0024_cinema_blog_assets_and_image_links.py ali:backend/web/migrations/0024_cinema_blog_assets_and_image_links.py
scp web/migrations/0025_cinema_blog_assets_and_image_links.py ali:backend/web/migrations/0025_cinema_blog_assets_and_image_links.py
scp web/services/blog_images.py ali:backend/web/services/blog_images.py
scp web/services/content_cleanup.py ali:backend/web/services/content_cleanup.py
scp web/services/image_inputs.py ali:backend/web/services/image_inputs.py
scp web/services/remote_media.py ali:backend/web/services/remote_media.py
scp web/services/video_audio_import.py ali:backend/web/services/video_audio_import.py
scp web/services/search.py ali:backend/web/services/search.py
scp web/views/blog/blog/create_blog.py ali:backend/web/views/blog/blog/create_blog.py
scp web/views/blog/blog/update_blog.py ali:backend/web/views/blog/blog/update_blog.py
scp web/views/blog/blog/remove_blog.py ali:backend/web/views/blog/blog/remove_blog.py
scp web/views/blog/upload_image.py ali:backend/web/views/blog/upload_image.py
scp web/views/user/profile/update.py ali:backend/web/views/user/profile/update.py
scp web/views/create/character/create.py ali:backend/web/views/create/character/create.py
scp web/views/create/character/update.py ali:backend/web/views/create/character/update.py
scp web/views/utils/photo.py ali:backend/web/views/utils/photo.py
scp web/views/music.py ali:backend/web/views/music.py
scp web/views/cinema.py ali:backend/web/views/cinema.py
scp web/views/media_imports.py ali:backend/web/views/media_imports.py
scp web/management/commands/cleanup_blog_images.py ali:backend/web/management/commands/cleanup_blog_images.py
scp web/management/commands/cleanup_uploads.py ali:backend/web/management/commands/cleanup_uploads.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

前端已经构建到 `backend/static/frontend/` 并同步入口模板，服务器不需要再构建前端，也没有新增前端依赖。

**不上传或覆盖 `.env`、`db.sqlite3`、`media/`、`private/`、`var/`、备份、向量数据库、Cookie 文件和加密密钥。** 不清空服务器的静态目录；旧浏览器页面仍可能需要缓存期内的旧分包，这些不属于此次替换的用户上传数据。

### 3. 服务器安装依赖并迁移

```bash
cd /home/acs/backend
python3.14 -m pip install -U -r requirements-media.txt
python3.14 manage.py migrate
python3.14 manage.py showmigrations web
```

`0024` 扩展原图片字段以支持外链，新增博客图片归属及同步影院表；`0025` 增加视频导入诊断和封面链接选项。保留既有数据，Django 为新增模型添加内容类型和 admin 权限。

### 4. 重启 Web 与视频处理进程

按现有管理方式重启 Gunicorn。如果此前在前台运行，在原终端 Ctrl+C 后重新执行原启动命令，例如：

```bash
cd /home/acs/backend
gunicorn --workers 3 --worker-connections 1000 --timeout 600 --graceful-timeout 30 --bind unix:/home/acs/backend/gunicorn.sock backend.wsgi:application
```

在另一个终端重启已经注册的视频处理服务：

```bash
sudo systemctl restart aifriends-media-import
sudo systemctl status aifriends-media-import --no-pager
journalctl -u aifriends-media-import -n 50 --no-pager
```

如果没有 systemd 服务，在独立终端执行 `python3.14 manage.py run_media_imports`。必须重启此进程，旧进程不会自动使用此次 B 站修复。同步影院不需要单独的后台进程、Redis 或 WebSocket 服务。

现有 Nginx 的 `/static/`、`/assets/`、`/media/`、`/` 配置保持不变。上传视频仍受现有服务器上传上限影响；若出现 413，可使用视频直链或选择现有上限以内的文件。应用设置 `CINEMA_MAX_UPLOAD_BYTES` 只能控制 Django 的上限，不会提升 Nginx 的上限。

## 历史冗余文件审计

日常替换文件、发布/修改博客会自动清理。历史未关联文件或曾因存储失败遗留的文件，可先在服务器预览，不删除任何文件：

```bash
cd /home/acs/backend
python3.14 manage.py cleanup_uploads --older-than-hours 168 --limit 2000
```

此命令只检查指定上传目录内超过 7 天且未被数据库文件字段或博客正文引用的文件，不检查默认静态资源、数据库、私有 Cookie 目录或向量数据。未发布的旧草稿图片也可能属于这些候选文件，因此先核对输出。确认需要清理后运行：

```bash
python3.14 manage.py cleanup_uploads --older-than-hours 168 --limit 2000 --delete
```

只检查有归属记录的博客图片，可用：

```bash
python3.14 manage.py cleanup_blog_images --older-than-hours 168
```

添加 `--delete` 才删除候选图片；外站图片不会被下载或删除。

## 验证结果

- 166 项后端、63 项前端测试全部通过，模型与迁移一致。
- 覆盖博客发布、图片外链不请求服务器、草稿归属、旧正文图片清理、跨模型共享引用、事务回滚、级联删除、旧标签清理、歌单权限和排序、匿名单曲分享、观影权限/时钟/版本冲突、消息去重、轻量轮询与迟到响应。
- 完成上述 B 站链接的真实完整音轨提取、MP3 转换与封面下载。此验证使用隔离内存数据库和临时目录。
- 前端生产构建成功，247 个模块；入口模板与构建资源同步。仍有既有大分包、daisyUI `@property` 提示。
- 本机已备份并迁移 `0024`、`0025`，35 张原有表的既有行与原有列核对一致，外键检查通过。新增模型权限不影响既有权限记录。
- 本机备份位置：`D:\LLM\.tmp\database-backups\aifriends-before-0024-20261023-222057.sqlite3`。
