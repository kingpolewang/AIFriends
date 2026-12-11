# 图片链接导入与视频链接转音乐

> 当前代码还包含博客图片清理、音乐分享与同步影院更新。部署当前版本请以 [CONTENT_CINEMA_DEPLOY.md](CONTENT_CINEMA_DEPLOY.md) 的文件清单及 `0024` / `0025` 迁移为准；本文保留前一轮说明。

> 视频导入已增加用户 Cookie、本地封面和记录删除。使用指南与本轮增量上传命令见 [VIDEO_IMPORT_COOKIE_DEPLOY.md](VIDEO_IMPORT_COOKIE_DEPLOY.md)。本文完整部署清单已包含新依赖和 `0023`；旧的服务器共享 Cookie 配置不再生效。

## 已实现

- 前台头像、角色头像、角色聊天背景、网站背景、博客封面、博客正文、歌曲封面、歌单封面均支持粘贴图片 URL。原有本地文件上传保留。
- 图片先由服务器验证、下载，再进入现有裁剪/预览/保存流程。点击“导入图片”后仍须完成裁剪或保存；网站背景保存后沿用数据库中的背景、透明度及登录恢复逻辑。
- 图片链接支持 JPG、PNG、WEBP、GIF，最大 8MB；不支持 SVG、网页地址、内网地址或带账号密码的 URL。动态图片验证后保留动画；需要裁剪的头像等会成为静态图片。
- 音乐页面新增“视频转音乐”：输入单个视频 URL，可填写标题、歌手、专辑、流派及封面 URL；留空时尝试使用视频标题、作者与封面。转换为 192kbps MP3 后成为当前用户上传的歌曲，继续使用已有的修改、删除、搜索、歌单和一起听歌功能。
- 数据库保存任务及状态；页面显示解析、下载、转换进度、下载大小、剩余时间，支持取消、失败重试和刷新。离开音乐页面不会停止后台任务，回来后恢复任务记录。每个用户最多两个待处理任务，每小时最多创建 12 次。
- 默认音轨最大 100MB、视频最长 1 小时、单任务最长处理 20 分钟；暂不支持直播、完整播放列表、需要外部下载器的格式。支持的平台和登录条件由 yt-dlp 决定，不能保证所有视频 URL 都可下载。
- admin 增加视频导入任务列表、状态筛选、用户搜索和批量取消。

图片与音轨下载均校验公网地址、重定向及 DNS 解析结果，并将连接固定到已验证地址。FFmpeg 仅处理已下载的本地音视频容器，不直接访问视频 URL。完成、失败、取消会清理本次临时文件；进程被强制终止后留下的任务目录会在后续清理中删除（至少保留一小时，且超过配置的任务时限）。

音频提取需要系统中的 **FFmpeg 和 ffprobe 可执行文件**，不是同名 Python 包。参见 [yt-dlp 官方依赖说明](https://github.com/yt-dlp/yt-dlp#dependencies)。本功能没有使用浏览器 Cookie 读取接口；可选的 Cookie 文件只保存在服务器私有目录，不发给前端。

## 1. 服务器备份数据库

以下假定此前 `0021_blog_is_public` 已部署，服务器目录仍为 `/home/acs/backend`。

```bash
cd /home/acs/backend
python3.14 - <<'PY'
import sqlite3
from datetime import datetime
from pathlib import Path
folder = Path('backups')
folder.mkdir(exist_ok=True)
target = folder / f'before-media-url-import-{datetime.now():%Y%m%d-%H%M%S}.sqlite3'
with sqlite3.connect('db.sqlite3') as source, sqlite3.connect(target) as backup:
    source.backup(backup)
print(target)
PY
```

## 2. 本机 PowerShell 上传本轮文件

前端已执行生产构建，输出在 `backend/static/frontend/`，入口模板已同步。

```powershell
cd D:\LLM\AIFriends\backend
ssh ali "mkdir -p /home/acs/backend/web/management/commands"
scp requirements-media.txt ali:backend/requirements-media.txt
scp backend/settings.py ali:backend/backend/settings.py
scp web/admin.py ali:backend/web/admin.py
scp web/urls.py ali:backend/web/urls.py
scp web/models/__init__.py ali:backend/web/models/__init__.py
scp web/models/media_import.py ali:backend/web/models/media_import.py
scp web/migrations/0022_mediaimportjob.py ali:backend/web/migrations/0022_mediaimportjob.py
scp web/migrations/0023_mediaimportjob_user_inputs.py ali:backend/web/migrations/0023_mediaimportjob_user_inputs.py
scp web/services/import_inputs.py ali:backend/web/services/import_inputs.py
scp web/services/remote_media.py ali:backend/web/services/remote_media.py
scp web/services/video_audio_import.py ali:backend/web/services/video_audio_import.py
scp web/views/remote_images.py ali:backend/web/views/remote_images.py
scp web/views/media_imports.py ali:backend/web/views/media_imports.py
scp web/management/__init__.py ali:backend/web/management/__init__.py
scp web/management/commands/__init__.py ali:backend/web/management/commands/__init__.py
scp web/management/commands/run_media_imports.py ali:backend/web/management/commands/run_media_imports.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

不上传本地 `db.sqlite3`、`.env`、`media/`、`private/`、`var/`、备份和向量数据库。上述命令只上传代码和构建产物；不要删除服务器上已有的静态资源，否则仍打开旧页面的用户可能无法加载旧分包。不需要修改现有 Nginx 配置。

## 3. 服务器安装依赖并迁移

使用运行 Django 的同一个 Python 环境执行：

```bash
cd /home/acs/backend
python3.14 -m pip install -U -r requirements-media.txt
sudo apt update
sudo apt install -y ffmpeg
ffmpeg -version
ffprobe -version
python3.14 manage.py migrate
```

`0022` 仅新增视频导入任务表及索引；Django 同时会为新模型增加内容类型及四项 admin 权限。`0023` 增加是否提交 Cookie/本地封面两个布尔字段。不删除或替换原有用户、博客、音乐。

按目前部署方式重启 Gunicorn。前端仍走现有全局 API 配置；这些接口不使用外部音视频 API Key。

## 4. 启动独立的视频处理进程（必须）

仅启动 Gunicorn 不会处理视频任务。可先在服务器终端运行以下命令，验证配置与一次任务：

```bash
cd /home/acs/backend
python3.14 manage.py run_media_imports
```

该命令会持续处理队列，按 Ctrl+C 停止。停止时正在处理的任务会在租约过期后显示中断，用户可以重试；未开始的任务仍保留。`--once` 则只尝试处理一个任务后退出。

长期运行建议注册 systemd 服务，以下在服务器执行。命令会把当前 `python3.14` 的实际路径写入服务，继续使用 `acs` 用户的 Python 包和项目 `.env`：

```bash
cd /home/acs/backend
MEDIA_IMPORT_PYTHON="$(command -v python3.14)"
test -n "$MEDIA_IMPORT_PYTHON" || exit 1
sudo tee /etc/systemd/system/aifriends-media-import.service > /dev/null <<EOF
[Unit]
Description=AIFriends video audio import worker
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=acs
WorkingDirectory=/home/acs/backend
Environment=PYTHONUNBUFFERED=1
Environment=PATH=/home/acs/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=${MEDIA_IMPORT_PYTHON} /home/acs/backend/manage.py run_media_imports
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now aifriends-media-import
sudo systemctl status aifriends-media-import --no-pager
```

启动服务后结束前面用于验证的前台 worker，避免无意启动多个进程。之后更新 worker 代码或其 `.env` 配置时执行：

```bash
sudo systemctl restart aifriends-media-import
journalctl -u aifriends-media-import -n 100 --no-pager
```

## 5. 用户 Cookie、FFmpeg 路径和限制

默认无需修改 `.env`。Cookie 现在由用户在音乐页面按任务粘贴或上传；导出说明见 [VIDEO_IMPORT_COOKIE_DEPLOY.md](VIDEO_IMPORT_COOKIE_DEPLOY.md)。不再读取共享 `MEDIA_IMPORT_COOKIE_FILE`，不要将一个账号的 Cookie 用于所有用户的任务。

以下可选配置仅在需要调整时加入服务器现有 `.env`，不要用本地 `.env` 覆盖：

```dotenv
MEDIA_IMPORT_PRIVATE_DIR=/home/acs/backend/private/media-imports
MEDIA_IMPORT_INPUT_TTL=86400
MEDIA_IMPORT_WORK_DIR=/home/acs/backend/var/media-imports
# ffmpeg 和 ffprobe 所在目录；安装到 PATH 时可留空
MEDIA_IMPORT_FFMPEG_LOCATION=/usr/bin
MEDIA_IMPORT_MAX_BYTES=104857600
MEDIA_IMPORT_MAX_DURATION=3600
MEDIA_IMPORT_MAX_SECONDS=1200
```

用户 Cookie 使用导出的 Netscape 格式文本，最大 128KB。服务器自动创建私有任务目录与加密密钥，数据库不存放 Cookie 内容。正常任务结束、取消或删除后清理私有输入；API 和 worker 应使用同一用户、相同私有目录。不要公开、上传或覆盖服务器的 `private/`、`var/` 和密钥文件。

临时目录默认为 `backend/var/media-imports/`，不应设置为公开静态目录。最终 MP3 与封面仍存储到现有 `media/music/`，任务记录位于数据库中。普通图片更换继续沿用现有的旧文件清理逻辑。

## 验证情况

- 110 项后端回归测试通过；最终补充临时目录清理后，26 项相关测试再次通过，包含 15 项本轮新增测试。模型与迁移一致。
- 43 项前端测试通过，其中新增 6 项覆盖图片类型与体积校验、JSON 错误、重复导入、离开时取消、旧进度响应覆盖新任务及完成刷新。
- 使用真实 FFmpeg/ffprobe 将本地 1 秒 WAV 转换为 MP3，验证所有者、时长、标题、入库与临时目录清理；网络下载器使用替身，因此未验证真实 B 站等平台的下载可用性，也未读取或使用真实 Cookie。
- 前端生产构建成功，模板与静态入口一致；现有大分包和 daisyUI `@property` 警告仍存在。未完成真实浏览器视觉验收。
- 本机迁移前备份：`D:\LLM\.tmp\database-backups\aifriends-before-0022-20261020-182130.sqlite3`。34 张既有表的原有行逐项核对保持一致；新增 1 条内容类型、4 条权限，外键检查通过。
