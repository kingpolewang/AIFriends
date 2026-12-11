# 视频转音乐：用户 Cookie、本地封面与导入记录

> 当前代码还包含博客图片清理、音乐分享与同步影院更新。部署当前版本请以 [CONTENT_CINEMA_DEPLOY.md](CONTENT_CINEMA_DEPLOY.md) 的文件清单及 `0024` / `0025` 迁移为准；本文保留前一轮说明。

## 本轮改动

- 每次导入可以粘贴 Netscape Cookie 文本，也可以上传 `cookies.txt`；两种方式任选一种。不提供时匿名访问，不再读取服务器的共享 `MEDIA_IMPORT_COOKIE_FILE`。
- 用户本次提交的 Cookie 仅用于自己的任务；校验格式、大小、域名和过期时间，不写入数据库或浏览器持久存储，不在任务接口和 admin 中回显。
- 封面支持“视频封面 / 本地图片 / 图片链接”。本地图片支持 JPG、PNG、WEBP、GIF，最大 8MB；本次选择的本地封面优先使用。
- 导入记录支持全部、进行中、已结束筛选、滚动列表、单条删除及清空已结束记录。删除记录会保留已生成的歌曲和音频文件。进行中的任务应先取消，再删除记录。
- 重试会展开配置表单，可以重新提交 Cookie、封面、修改歌曲信息；不会使用已经清理的旧凭据或自动重复提交。
- 错误提示区分登录要求、平台拒绝、格式不支持、网络失败和缺少依赖，避免将所有失败都归因于 Cookie。

## 用户操作：Get cookies.txt LOCALLY 0.7.2

扩展入口：[Chrome 应用商店](https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc)。版本参考：[官方 v0.7.2 发布页](https://github.com/kairi003/Get-cookies.txt-LOCALLY/releases/tag/v0.7.2)。

1. 安装扩展后，在浏览器打开目标视频网站并登录，确认当前账号可以播放目标视频。
2. 停留在该视频网站的视频页面，打开扩展。如果浏览器要求授权站点访问，允许扩展读取当前站点。
3. 将 `Export Format` 设为 **Netscape**，使用 `Export` 导出当前站点，或用 `Copy` 复制内容。不要使用导出全部网站 Cookie 的选项。
4. 打开本站音乐页面，展开“视频链接转音乐”，填写单个视频 URL。
5. 展开“平台 Cookie”，选择“粘贴内容”或“上传 cookies.txt”。粘贴时包含文件头，保留原始制表符、行分隔；不要粘贴 JSON 或开发者工具中的 `Cookie:` 请求头。
6. 如需指定封面，在“歌曲封面”中选择“本地图片”上传，或选择“图片链接”。填写其他信息后点击“开始提取音频”。
7. 任务接受后清空本次 Cookie 和本地文件选择，后台继续处理；可以离开页面。失败后点击“重试”，按需要重新导出 Cookie、重新选择图片，再提交。

扩展支持 Netscape 和 JSON 导出；本功能使用 Netscape。扩展本身在本地导出，而**在本站提交表单后，Cookie 会上传到本站服务器用于下载对应视频**。参见[扩展官方说明](https://github.com/kairi003/Get-cookies.txt-LOCALLY)。页面内也有可展开的导出指南。

### Cookie 格式和限制

- 文件使用 UTF-8，最大 128KB，仅包含当前视频网站的 Cookie；最多 500 个条目。
- 第一行为 `# Netscape HTTP Cookie File` 或 `# HTTP Cookie File`。
- 数据行有七列，使用真正的 TAB 分隔：域名、是否包含子域、路径、是否仅 HTTPS、过期时间、名称、值。
- 支持 `#HttpOnly_` 前缀、会话 Cookie、UTF-8 BOM；已过期条目会被过滤。所有有效条目均过期或为空时拒绝创建任务。
- B 站视频和 `b23.tv` 链接接受 B 站域名的 Cookie；不要将浏览器全部网站的导出文件提交到这里。
- Cookie 失效时重新登录、重新导出。有效 Cookie 也不能解决账号本身没有权限、付费限制、服务器 IP 被限制、网络问题或 yt-dlp 暂不支持等情况。

Cookie 相当于登录凭据，不要分享给其他人或放进博客、代码仓库、公开链接。已公开的登录 Cookie 应先在平台使旧会话失效，再重新导出。

## 导入记录

页面优先显示进行中的任务，再显示最新的已结束记录，最多 20 条；记录区域内部滚动。

- “取消”：停止任务，后台下一次检查到取消后结束处理。
- “删除记录”：只删除当前用户的该条已结束记录，保留歌曲。
- “清空已结束记录”：确认后删除当前用户的全部已结束记录，包括未显示在最近 20 条中的旧记录，保留进行中的任务及音乐库。
- “重试”：展开原任务信息；Cookie 和本地封面需要重新提供。原记录可以保留或单独删除。

## 数据如何保存和清理

| 数据 | 位置 | 生命周期 |
| --- | --- | --- |
| 任务元信息、进度、是否提供 Cookie/本地封面 | 现有数据库 `web_mediaimportjob` | 用户或管理员删除记录时移除 |
| 加密后的任务 Cookie、待处理本地封面 | `backend/private/media-imports/<任务 UUID>/` | 完成、失败、取消、删除时清理 |
| Cookie 加密密钥 | `backend/private/media-imports/.cookie-key` | 第一次需要时自动生成并保留，部署不能覆盖 |
| 下载音轨、处理中的 Cookie 副本等 | `backend/var/media-imports/aifriends-video-*/` | 正常结束后删除；异常终止遗留目录由后台定期清理 |
| 最终 MP3 与歌曲封面 | 现有 `backend/media/music/` | 继续由歌曲管理逻辑处理，删除任务记录不影响 |

Cookie 使用 Fernet 加密，密钥独立于 Django `SECRET_KEY`；数据库只增加两个布尔字段，没有保存明文 Cookie 的字段。私有目录权限为 700，输入文件及密钥为 600（支持这些权限的系统上）。导入私有目录、工作目录不得位于公开的 `media/`、`static/` 之下。

API 和视频处理进程需要使用相同的私有目录，并以有权限读取该目录和密钥的用户运行；现有部署均使用 `acs` 即可。不要公开映射 `private/`、`var/`，也不要用本地同名目录覆盖服务器目录。

正常任务结束立即清理私有输入。后台处理命令还会每 5 分钟检查遗留输入；等待超过 24 小时的活动任务默认过期，私有输入随之清理。若进程被强制终止，处理中任务在租约过期后标记中断；临时工作目录至少保留一小时且超过处理时限后清理。因此应持续运行独立视频处理进程。

## 本轮增量部署

以下以前两轮视频导入及搜索功能已部署、服务器目录为 `/home/acs/backend` 为前提。若尚未部署初版，先查看 [MEDIA_URL_IMPORT_DEPLOY.md](MEDIA_URL_IMPORT_DEPLOY.md) 的完整文件清单；搜索功能见 [SEARCH_OPTIMIZATION_DEPLOY.md](SEARCH_OPTIMIZATION_DEPLOY.md)。本轮不更改 Nginx。

### 1. 服务器暂停视频处理进程并备份

如已注册此前文档中的服务，先执行：

```bash
sudo systemctl stop aifriends-media-import
```

如果处理进程在终端前台运行，在对应终端按 Ctrl+C 停止。部署期间暂停新的导入操作。

在服务器备份 SQLite，使用服务器实际运行 Django 的 Python：

```bash
cd /home/acs/backend
python3.14 - <<'PY'
import sqlite3
from datetime import datetime
from pathlib import Path
folder = Path('backups')
folder.mkdir(exist_ok=True)
target = folder / f'before-media-user-inputs-{datetime.now():%Y%m%d-%H%M%S}.sqlite3'
with sqlite3.connect('db.sqlite3') as source, sqlite3.connect(target) as backup:
    source.backup(backup)
print(target)
PY
```

### 2. 本机 PowerShell 上传

前端已经构建到 `backend/static/frontend/`，模板也已同步。以下只覆盖本轮代码和构建资源：

```powershell
cd D:\LLM\AIFriends\backend
scp requirements-media.txt ali:backend/requirements-media.txt
scp backend/settings.py ali:backend/backend/settings.py
scp web/admin.py ali:backend/web/admin.py
scp web/models/media_import.py ali:backend/web/models/media_import.py
scp web/migrations/0023_mediaimportjob_user_inputs.py ali:backend/web/migrations/0023_mediaimportjob_user_inputs.py
scp web/services/import_inputs.py ali:backend/web/services/import_inputs.py
scp web/services/remote_media.py ali:backend/web/services/remote_media.py
scp web/services/video_audio_import.py ali:backend/web/services/video_audio_import.py
scp web/views/media_imports.py ali:backend/web/views/media_imports.py
scp web/management/commands/run_media_imports.py ali:backend/web/management/commands/run_media_imports.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

不上传本地 `.env`、`db.sqlite3`、`media/`、`private/`、`var/`、备份、向量数据库或真实 `cookies.txt`。不要先删除服务器已有静态资源；旧页面仍可能需要旧分包。

### 3. 服务器安装依赖、迁移和重启

```bash
cd /home/acs/backend
python3.14 -m pip install -U -r requirements-media.txt
python3.14 manage.py migrate
```

`requirements-media.txt` 新增 `cryptography>=44`，并保留 yt-dlp、Pillow。系统仍需 FFmpeg/ffprobe，首次安装按初版部署文档操作。迁移 `0023` 只增加 `cookie_supplied`、`cover_uploaded` 两个布尔字段，历史记录默认均为 false，不替换已有业务数据。

按目前的部署方式重启 Gunicorn，然后重启视频处理服务：

```bash
sudo systemctl restart aifriends-media-import
sudo systemctl status aifriends-media-import --no-pager
journalctl -u aifriends-media-import -n 50 --no-pager
```

如果没有使用 systemd，更新代码后在独立终端重新执行 `python3.14 manage.py run_media_imports`。不要只重启 Gunicorn 而继续使用旧版本的视频处理进程。

### 4. 可选配置

默认不需要改 `.env`；旧的 `MEDIA_IMPORT_COOKIE_FILE` 不再生效。若确需调整，手动追加到服务器现有 `.env`，然后重启 API 与处理进程：

```dotenv
MEDIA_IMPORT_PRIVATE_DIR=/home/acs/backend/private/media-imports
MEDIA_IMPORT_INPUT_TTL=86400
MEDIA_IMPORT_WORK_DIR=/home/acs/backend/var/media-imports
```

加密密钥在第一次带 Cookie 的任务创建时生成，API 与 worker 共用，不需要手动生成或传入 Cookie 密钥。若该文件损坏或丢失，旧的待处理 Cookie 无法解密，需要重新提交任务；不要在部署中替换密钥。

## 验证

- 138 项后端回归测试、58 项前端测试全部通过，模型与迁移一致。
- 前端生产构建成功，239 个模块编译完成，构建入口与 Django 模板一致；仍有既有大分包及 daisyUI `@property` 提示，不影响本次构建。未进行真实浏览器视觉验收。
- 包含 Cookie 格式/过期/域名检查、私有输入加密与清理、跨用户访问隔离、失败回滚、取消、删除历史保留歌曲、过期清理、前端 multipart 提交和旧响应竞态测试。
- 使用真实 FFmpeg/ffprobe 转换本地 1 秒 WAV，验证用户 Cookie 文件传入、CookieJar 域名限制、本地封面优先、歌曲入库与临时文件删除。平台下载使用测试替身，未使用真实 Cookie，未验证 B 站等平台的实际下载成功率。
- 本机已备份并迁移 `0023`，35 张表的既有行及原有列逐项核对保持一致，外键检查通过。备份：`D:\LLM\.tmp\database-backups\aifriends-before-0023-20261021-093557.sqlite3`。
