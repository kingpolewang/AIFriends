# 导航隐藏、舞台增强与好友语音波形

后续版本已移除导航内部按钮、缩短面板，并新增鼠标/点击特效，详见 [INTERACTIVE_STAGE_DEPLOY.md](INTERACTIVE_STAGE_DEPLOY.md)。以下保留本阶段功能说明。

本轮仅修改前端，无新依赖、无数据库迁移。

## 使用

- 顶部菜单按钮可完全隐藏或展开左侧导航，桌面端记住当前浏览器偏好；导航自身也有收起按钮。
- 手机端默认隐藏，展开后显示遮罩；点击遮罩、收起按钮、Escape 或切换路由均可关闭。背景内容在抽屉打开时不可聚焦。
- 沉浸舞台新增“光效增强”开关，包含粒子星场、地平线光带、柔光流动和立体轨道光环，继承主题色。开关保存到当前浏览器。
- Canvas 特效约 30 FPS，上限 68 粒子，像素比最高 1.5；暂停、后台标签页或系统减少动态效果时停止循环，关闭舞台后释放监听与帧回调。光效是视觉装饰，不代表音乐的实时频谱。
- 好友聊天开启“语音回复”后，新回复显示波形播放条，支持暂停、继续和播放时间。支持 Web Audio 的浏览器使用实际音频频段更新波形，否则保留静态波形和普通播放。
- 波形只对应当前窗口中最近生成的一轮语音，语音音频未新增服务器持久化。历史记录不会凭空出现音频；下一轮、切换好友或关闭聊天会释放旧音频及分析器。暂停语音不会停止文本生成。
- 麦克风说话指示改用网站主题色，系统减少动态效果时使用静态指示。

## 验证

前端 91 项测试通过。覆盖导航隐藏/桌面偏好/手机路由收起、语音真实分析数据/暂停继续/资源清理、流式回复中的波形控件、特效暂停/后台/减少动态效果和销毁；桌面及 390×844 手机合成数据预览无横向溢出。

## 本轮源码

```text
frontend/src/components/navbar/NavBar.vue
frontend/src/components/music/MusicStage.vue
frontend/src/js/utils/stage_effects.js
frontend/src/components/character/chat_field/ChatField.vue
frontend/src/components/character/chat_field/input_field/Microphone.vue
frontend/src/js/utils/friend_audio.js
frontend/tests/navigation-voice-effects.test.mjs
frontend/tests/friend-chat-component.test.mjs
```

## 上传

已打包时，执行：

```powershell
cd D:\LLM\AIFriends\backend
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

后续若修改源码，应先在 `D:\LLM\AIFriends\frontend` 执行 `npm run build`。

先上传静态资源，再上传入口模板；浏览器强制刷新。若生产服务缓存模板，按原有方式重启 Gunicorn。无需修改 nginx location；不上传 `.env`、数据库、`media/`、`private/` 或向量库。
