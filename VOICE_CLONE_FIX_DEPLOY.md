# 本轮：上传声音克隆被拒绝的修复

> 后续已增加 **5 分钟 / 100MB 上传、片段选择和好友对话窗口**。最新功能及上传命令见 [VOICE_FRIEND_WINDOW_DEPLOY.md](VOICE_FRIEND_WINDOW_DEPLOY.md)。本文保留上一轮的接口配置说明。

## 原因与改动

原实现存在三个可以从代码确认的问题：

1. 将“我的音色”等中文名称直接传给服务的 `prefix`。该字段要求英文字母/数字，最多 10 个字符。现在中文显示名保留在数据库，调用时单独生成合法编号。
2. 允许上传 WebM/OGG/FLAC 等文件，但没有转换；只按文件大小猜测声音时长。现在读取实际音频，必要时转换为单声道、24kHz、16-bit PCM WAV，并校验 10–60 秒时长；建议使用 10–20 秒清晰人声。
3. 所有 HTTP 错误都显示同一句“服务拒绝了本次请求”，隐藏了真正的错误。现在区分接口配置、鉴权、模型权限、额度、限流、音频格式及平台异常，返回安全错误码、上游状态和请求编号；密钥、音频内容与链接会脱敏。

请求改用 `input.audio` 的 WAV Base64 Data URI，不再依赖平台通过公网下载 `media/tmp`。样本仅写入 `backend/private/voice-clone/` 下的随机临时目录，在成功、失败和异常退出流程中清理；不作为用户上传文件长期保存，也不需要修改 Nginx。

参数要求及 Base64 支持参考 [阿里云音色复刻 HTTP API](https://help.aliyun.com/zh/model-studio/voice-clone-design-http-api)，音频要求参考 [声音复刻说明](https://help.aliyun.com/zh/model-studio/voice-cloning-user-guide)。本轮保持目标模型 `cosyvoice-v3-flash`，与现有好友语音合成一致。

前端已同步调整：10–20 秒建议、实际时长检查、小体积压缩录音不再因不足 32KB 被误拒、请求编号展示、防止重复上传，以及离开页面后释放录音设备和忽略迟到结果。

## 服务器配置

在**服务器原有** `/home/acs/backend/.env` 中核对以下项，不要用本地文件覆盖它：

```dotenv
ALI_KEY=保留或填写该语音平台对应的有效密钥
VOICE_URL=https://dashscope.aliyuncs.com/api/v1/services/audio/tts/customization
```

`VOICE_URL` 必须是音色复刻接口，**不能填写 `/v1/chat/completions`**。本轮也修正了 `.env.example` 中错误的聊天接口示例。若账号使用业务空间专属域名，将地址替换为控制台给出的相同地域完整接口，例如：

```dotenv
VOICE_URL=https://你的WorkspaceId.cn-beijing.maas.aliyuncs.com/api/v1/services/audio/tts/customization
```

不要把上面的“你的WorkspaceId”直接照抄到配置里。Key、业务空间、地域与模型授权需要匹配。若 `ALI_KEY` 未配置，也支持读取 `DASHSCOPE_API_KEY`；不会使用 DeepSeek 的 `API_KEY` 或云知声的 `YZS_KEY` 代替语音密钥。

`VOICE_URL` 未配置时使用兼容的北京公共接口；已有自定义地址会保留并校验。Base64 样本需要接口支持当前官方契约；第三方转发若不兼容，会显示其返回的具体错误，不会悄悄改用其他密钥或平台。

MP3、M4A、WebM 等需要 FFmpeg。服务器可检查：

```bash
command -v ffmpeg
ffmpeg -version
```

未安装时，在 Ubuntu 上执行：

```bash
sudo apt update
sudo apt install -y ffmpeg
```

如果已有视频转音乐功能并安装了 FFmpeg，无需重复安装。非 PATH 安装可在服务器 `.env` 指定：

```dotenv
VOICE_FFMPEG_LOCATION=/usr/bin/ffmpeg
```

也兼容项目现有 `MEDIA_IMPORT_FFMPEG_LOCATION`。合规的 16-bit PCM WAV 可直接使用；其余格式缺少转换程序时会提示“服务器缺少 FFmpeg”，而不是把失败归因于克隆平台。

## 本轮上传命令

本地已打包，无需服务器安装新的 Python/npm 包。PowerShell 执行：

```powershell
cd D:\LLM\AIFriends\backend
scp web/services/voice_enrollment.py ali:backend/web/services/voice_enrollment.py
scp web/services/voice_audio.py ali:backend/web/services/voice_audio.py
scp web/views/create/character/voice/custom/create_voice.py ali:backend/web/views/create/character/voice/custom/create_voice.py
scp web/views/create/character/voice/clone_voice/clone_voice.py ali:backend/web/views/create/character/voice/clone_voice/clone_voice.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

本轮**不需要数据库迁移**。不要上传 `db.sqlite3`、`media/`、`.env`、`private/`、`var/` 或本地向量库；已有音色、角色和用户数据保留。

修改服务器配置并上传后，重启原 Gunicorn。若使用此前的前台启动方式，先在原终端 `Ctrl+C` 停止，再启动一次：

```bash
cd /home/acs/backend
gunicorn --workers 3 --worker-connections 1000 --timeout 600 --graceful-timeout 30 --bind unix:/home/acs/backend/gunicorn.sock backend.wsgi:application
```

若使用服务管理器，使用原服务的重启方式。浏览器强制刷新后重新上传 10–20 秒清晰录音。

## 验证与仍需核对的内容

- 193 项后端、79 项前端回归测试通过；包括中文名称、上游错误脱敏、失败不写入音色、临时清理、输入时长与取消交互。
- 使用本地生成的 12 秒音频，真实验证 WebM/MP3/M4A 转换为 24kHz 单声道 PCM16 WAV；临时文件已清理。
- 生产构建成功，256 个模块；第三方 CSS `@property` 与大资源块提示仍存在。
- 没有读取真实密钥或用户声音，没有调用付费克隆 API，也没有修改服务器配置。因此不能仅凭本地测试确认服务器账户授权或余额；若上线后仍失败，页面会显示更具体原因与请求编号，可据此在平台排查。
- 超时不自动重试，避免在结果不确定时重复创建音色。关闭页面只会取消本地等待，不能保证平台已经停止处理。
