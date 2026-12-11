# AI 好友实时语音通话部署

## 现有项目审计

- 前端使用 Vue 3、Vite、Vue Router；好友聊天入口是 `/friend/`，聊天窗口由 `ChatField.vue` 提供。
- 后端使用 Django REST Framework 与 JWT 用户身份。现有好友和人格分别由 `Friend`、`Character` 管理，用户侧关系从 `Friend.me` 校验。
- 文字互动保存在既有 `Message` 表。已有对话会将好友人格、系统提示词、好友记忆和近 20 条消息组合后交给 LangGraph 聊天流程。
- 长期记忆通过已有 `update_memory(friend)` 与 `MemoryGraph` 汇总更新；单条语音消息已有 Gummy ASR 任务式入口和 CosyVoice TTS。它们适用于“说一句/发一条”，不是持续全双工电话。
- 因此新通话不会复制好友、用户、记忆或消息模型；只为通话元数据增加 `VoiceCall`，并在原 `Message` 上标注 `source`、`voice_call` 和轮次序号。
- 角色音色分别保存 CosyVoice ID 与 Omni-Realtime ID，不混用模型绑定的音色编号。创建克隆音色时可选择同步生成实时通话音色。

## 实现方式

通话使用 Qwen-Omni-Realtime WebRTC（原生实时模式）。浏览器先协商双向音频轨道和 DataChannel，发送会话指令并等 `session.updated` 后，才将麦克风轨道接入；这样模型初始化期间不会提前传音频。浏览器通过 WebRTC 传送音频，通过 DataChannel 接收转写和模型事件；Django 负责用户/好友归属校验、服务端 API Key 鉴权的 SDP 转发、通话记录与转写同步。Qwen 内置 VAD、ASR、对话生成和语音合成，避免逐轮上传录音的串行延迟。音频媒体不经过 Django，也不会保存原始音频。通话结束后，现有好友长期记忆流程会基于共享的 `Message` 记录进行更新。

不启用任务式 ASR→LLM→TTS 作为连续通话的自动回退：现有这条语音链路是单消息模式，不能保证实时分段、双工和打断。若 Realtime 服务不可用，界面会显示连接错误；项目已有的文字聊天和单条语音消息照常保留。

该链路依赖 Model Studio 已开通的 Realtime 模型与业务空间，不会自动回退成录音文件上传。项目中原有的单条语音消息功能仍走原来的 ASR/聊天/TTS 路径。

## 配置

在服务器 `backend/.env` 添加以下配置，并用百炼控制台的实际区域、业务空间 ID、API Key 替换占位值：

```dotenv
FRIEND_REALTIME_API_BASE=https://<WorkspaceId>.cn-beijing.maas.aliyuncs.com
FRIEND_REALTIME_API_KEY=<server-side-bailian-api-key>
FRIEND_REALTIME_MODEL=qwen3.8-omni-flash-realtime
FRIEND_CALL_SUMMARY_MODEL=deepseek-chat
```

Realtime API Key 只能放在服务端环境中。若未配置 `FRIEND_REALTIME_API_KEY`，后端兼容读取 `DASHSCOPE_API_KEY` 或项目已有的 `ALI_KEY`。实时音色复刻和通话共用同一组业务空间域名、密钥与模型。普通朗读音色仍使用原有 CosyVoice 配置。

语音通话需要角色绑定与当前模型匹配的实时音色。在编辑页选择支持通话的音色后，点击“应用选中音色”即可单独保存。尚未同步的音色可选择“同步选中音色到通话”，上传此前用于朗读克隆的录音，成功后自动应用到当前角色。已有的 `FRIEND_REALTIME_VOICE` 配置不再参与音色选择。

创建新音色时默认同步到实时通话。后端用同一音频片段分别创建 CosyVoice 和 Omni-Realtime 音色。创建实时音色可能按百炼平台规则计费。

## 部署步骤

在服务器项目 `backend` 目录执行：

```bash
python manage.py migrate
python manage.py check
```

随后按原有方式重启 Gunicorn。该实现通过已有 HTTPS REST 入口完成 SDP 交换，浏览器与百炼之间使用 WebRTC 媒体连接；不需要为 Django 增加 Channels 或修改现有 Nginx WebSocket 代理配置。浏览器麦克风采集要求 HTTPS 安全上下文（localhost 开发环境除外）。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET/POST | `/api/friend/voice-calls/` | 查询指定好友通话记录 / 创建并确认文字记录的通话 |
| POST | `/api/friend/voice-calls/<id>/sdp/` | 使用当前用户身份校验后，服务端转发 Offer SDP |
| POST | `/api/friend/voice-calls/<id>/turns/` | 幂等写入语音转写到现有好友消息表 |
| POST | `/api/friend/voice-calls/<id>/end/` | 保存时长、状态、性能指标、更新长期记忆并生成摘要 |
| GET/DELETE | `/api/friend/voice-calls/<id>/` | 读取记录及文本 / 删除通话和关联的语音来源消息 |

前端用户在开始通话前确认文字记录说明。用户转写和 AI 回复会同步到该好友已有的文字聊天历史，模型人格、用户资料、好友长期记忆和最近十轮聊天在建立实时会话时注入。百炼确认角色的 Realtime 音色后，浏览器才启用通话音频。界面和通话记录显示角色音色名称。通话原始音频不保存。

## 验证

```bash
python manage.py test web.test_voice_call web.test_friend_chat
```

自动化测试覆盖 API Key 不下发前端、SDP 代理、好友上下文复用、通话隔离、转写幂等、摘要/记忆更新及删除级联。测试不能替代实际百炼模型账号的麦克风、弱网和打断验收；部署前需使用已授权的 Realtime 模型配置做真人端到端试通。
