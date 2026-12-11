# 本轮：5 分钟录音上传与好友对话窗口

## 录音上传

- 上传音频最长 **5 分钟（300 秒）**，文件上限提升到 **100MB**；浏览器录音也支持最长 5 分钟，计时显示为 `分:秒`。
- 为符合现有克隆链路的样本要求，上传后校验整段录音，实际提交其中 **10–30 秒**。可在浏览器读出时长后选择片段起点，或使用当前试听位置；默认从开头选取。浏览器无法读取时长时，由服务器校验并默认选开头片段。
- 页面显示整段时长、选中的起止位置及生成后实际使用的片段。原始录音与转换文件只作为私有临时文件处理，结束后清理；不会长期保存整段声音。
- 低于 10 秒、超过 5 分钟、起点无效或片段剩余不足 10 秒会明确提示；不会把完整 5 分钟录音直接塞给只接受短参考样本的服务。
- 支持格式沿用上一轮，压缩格式需要 FFmpeg；合规 PCM WAV 可以直接读取。没有修改现有模型或密钥配置。

## 好友对话窗口

`/friend/` 改成左侧会话列表、右侧聊天窗口：

- 列表包含头像、角色名、最近回复摘要、时间、搜索和会话操作；摘要在数据库查询时截取到 120 字符，不额外逐好友查询消息。
- 聊天窗口有固定头部、独立滚动记录区和固定输入区；支持表情、语音回复、麦克风、搜索已加载记录、复制、导出和停止生成。
- 手机端在列表和聊天之间切换，通过左上角返回按钮回到会话列表。
- 切换好友保留各自草稿和已加载记录；最多缓存 8 个会话的记录，避免频繁切换时重复读取历史。草稿和缓存仅在当前页面生命周期中保留；服务端原有消息持久化继续使用。需要检查其他设备的新消息时，点击“刷新聊天记录”。
- 切换时终止旧回复的接收，迟到请求不会覆盖新窗口；加载历史失败或还没加载完成的空会话不会被误当成有效缓存。
- 原有首页等入口仍可使用弹窗；好友页面使用普通窗口布局，不再用模态框遮挡整个网站。
- 使用网站的主题、字体和组件变量，已在隔离数据中检查桌面、手机、简约、科技和淡蓝动漫主题的显示。播放音乐时预留底部空间。

## 上传命令

已完成本地生产打包。假设此前功能已部署，本地 PowerShell 执行：

```powershell
cd D:\LLM\AIFriends\backend
scp web/services/voice_audio.py ali:backend/web/services/voice_audio.py
scp web/services/voice_enrollment.py ali:backend/web/services/voice_enrollment.py
scp web/views/create/character/voice/custom/create_voice.py ali:backend/web/views/create/character/voice/custom/create_voice.py
scp web/views/create/character/voice/clone_voice/clone_voice.py ali:backend/web/views/create/character/voice/clone_voice/clone_voice.py
scp web/views/friend/get_list.py ali:backend/web/views/friend/get_list.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

本轮**无需数据库迁移、无需新增 Python/npm 包**。不要上传本地 `db.sqlite3`、`media/`、`.env`、`private/`、`var/` 或知识库。服务器原有好友、聊天、音色等数据保留。

上传后重启原 Gunicorn。若此前使用前台启动，先在原终端 `Ctrl+C` 停止旧进程，再执行一次：

```bash
cd /home/acs/backend
gunicorn --workers 3 --worker-connections 1000 --timeout 600 --graceful-timeout 30 --bind unix:/home/acs/backend/gunicorn.sock backend.wsgi:application
```

若由服务管理器运行，使用原服务的重启方式。随后浏览器强制刷新。

## 大文件与克隆服务

5 分钟时长与文件大小是两个不同限制。常见压缩音频通常较小，WAV 可能达到数十 MB。若返回 **413**，说明请求在到达接口前被上传限制拦截，应先检查 Nginx：

```bash
sudo nginx -T 2>&1 | grep -n client_max_body_size
```

只有确实需要调整大小限制时，再由管理员在相应 `http/server` 配置中设置足够的上限，例如 `client_max_body_size 128m;`，检查 `sudo nginx -t` 后重载。**不需要修改已有 `/static/`、`/media/`、`/assets/`、`/` 的 location。** 如暂不调整，可先上传更小的 MP3/M4A。

本轮沿用上一轮的 `ALI_KEY` 与音色复刻 `VOICE_URL`。若此前仍有服务配置问题，见 [VOICE_CLONE_FIX_DEPLOY.md](VOICE_CLONE_FIX_DEPLOY.md)；不要将聊天接口 `/chat/completions` 当作音色复刻接口。

## 验证

- 197 项后端、84 项前端回归测试通过；覆盖 300 秒接收、301 秒拒绝、所选片段内容、起点校验、好友摘要权限、窗口切换、输入法、草稿和历史缓存。
- 使用生成的 5 分钟 WebM 完成真实解码，准确截取从第 90 秒开始的 30 秒样本；私有临时文件清理通过。未使用用户声音或真实密钥调用克隆平台。
- `npm run build` 成功，256 个模块；模板与静态资源入口同步。既有第三方 CSS `@property` 和资源块大小提示仍存在。
