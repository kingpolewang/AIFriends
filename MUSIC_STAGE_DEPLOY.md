# 播放器遮挡修复与沉浸舞台

本轮仅修改前端，不需要数据库迁移或新依赖，不涉及服务器用户数据。

## 使用

- 正在播放歌曲时，点击底部歌曲封面或标题打开播放详情。
- 点击顶部“开启沉浸舞台”，在普通详情与沉浸舞台之间切换。偏好保存在当前浏览器，下次打开恢复。
- 舞台显示环绕歌词、旋转唱片、柔光和装饰音柱；暂停音乐时动画暂停。音柱为视觉装饰，不是音频频谱分析。
- LRC 时间标签支持同步高亮、滚动和点击跳转。纯文本歌词显示完整原文，环绕区域使用首句，不生成虚假的逐句时间轴。
- “视频背景”可填写 HTTP/HTTPS 视频直链，复用已有 HLS/DASH/FLV/TS 播放组件，也支持浏览器原生 MP4/WebM 等格式。视频网页本身不作为 iframe 嵌入。
- 视频静音、循环，与歌曲播放/暂停联动；视频不要求与音乐时间轴同步，作为视觉背景使用。
- 直链按歌曲 ID 保存在当前浏览器；本地文件通过 Object URL 使用，不上传服务器，关闭舞台后释放。不同设备不会自动同步这些视频设置。
- “收起”或 Escape 返回原页面，音乐继续播放。关闭舞台、切换歌曲时释放视频解码器和本地 URL。

## 遮挡处理

- ResizeObserver 测量播放器实际高度，页面动态预留底部空间，包括一起听状态、错误提示和播放队列等额外高度。
- 普通 open 弹窗所在的内容层级提高到播放器上方；原生 showModal 弹窗仍使用浏览器顶层。
- 弹窗按动态视口、安全区域限制高度，内部可滚动，提交操作区域保持在窗口底部可见。
- 提供移动端布局和减少动态效果适配，沿用网站字体与六套主题变量；视频上叠加深色遮罩确保文字可读。

## 本轮源文件

```text
frontend/src/components/music/MusicPlayer.vue
frontend/src/components/music/MusicStage.vue
frontend/src/js/utils/music_stage.js
frontend/src/assets/main.css
frontend/tests/music-stage.test.mjs
```

## 构建与上传

构建已完成时直接上传静态产物与入口模板；若继续改源码，请先重新构建。

```powershell
cd D:\LLM\AIFriends\frontend
npm run build
cd D:\LLM\AIFriends\backend
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

先上传静态目录，再上传模板。浏览器强制刷新。如果 Gunicorn 缓存了模板，按服务器现有方式重启服务。

不上传或覆盖 `.env`、数据库、`media/`、`private/`、向量库；不需要修改现有 nginx location。

## 验证

前端 87 项测试全部通过，`npm run build` 成功。新增测试覆盖 LRC 时间解析/偏移/多时间标签、URL 协议校验、视频按歌曲隔离、播放暂停联动、本地 URL 释放、播放器实际高度与关闭清理，以及舞台切换不改变音乐进度。

浏览器使用合成歌曲和长表单检查桌面、390×844 手机视口；保存按钮位于屏幕内且能命中，沉浸舞台无横向溢出。该预览不连接真实业务 API。
