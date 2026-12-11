# 星光与动态歌词舞台

后续精简：展开的播放页面已移除歌曲名、歌手、专辑、上传者，以及舞台标题、交互说明和歌词模式说明。大字动态歌词与切换入口已删除，直接展示普通歌词列表，保留 LRC 同步高亮、自动滚动与点击跳转。底部收起状态的播放器仍显示歌曲信息，便于浏览其他页面时识别正在播放的歌曲。以下保留最初版本记录。

本轮只修改前端，无新依赖、无数据库迁移。

- 移除“流星爆发”入口和渲染分支，仅保留星光牵引与轻触光波。
- 常驻星光增加到 80 颗，尺寸增大；跟随柔光仍为小范围 64px。维持约 30 FPS、后台停止和减少动态效果适配。
- 唱片本体由图形区宽度的 65% 增至 74%，图形区也适当放大。下方音柱保持独立布局，预留 16px 间距，避免唱片或环绕文字压到音柱。
- 歌词默认使用“大字动态焦点”：当前行逐字淡入、轻微柔光，上下保留前后歌词。每行最多为前 96 个字符单独创建效果节点，剩余文字完整保留。
- 可点击“列表歌词”查看全部歌词并跳转播放；切回“动态歌词”恢复焦点模式。LRC 按时间切行，纯文本显示首行和完整列表，不编造时间轴。
- 本版本首次加载时将沉浸舞台设为开启；用户随后主动关闭的选择仍会保存。打开歌曲详情即进入舞台，不强制在每次播放歌曲时覆盖当前浏览页面。

92 项前端测试通过，生产构建成功。桌面与 390×844 手机预览确认唱片与音柱间距约 16px，歌词模式切换正常，无横向溢出。

## 上传

```powershell
cd D:\LLM\AIFriends\backend
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

先上传静态资源，再上传模板，浏览器强制刷新。不上传数据库、`.env`、`media/` 或向量库。

## 源码

```text
frontend/src/components/music/MusicPlayer.vue
frontend/src/components/music/MusicStage.vue
frontend/src/js/utils/stage_effects.js
frontend/tests/music-stage.test.mjs
frontend/tests/navigation-voice-effects.test.mjs
```
