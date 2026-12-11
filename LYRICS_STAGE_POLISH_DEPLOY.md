# 唱片音柱与歌词特效调整

本轮只改前端，无新依赖，无数据库迁移。

- 音柱移出唱片透视倾斜区域，单独占一行，预留 16px 间距和 32px 高度，避免环绕歌词叠在音柱上。
- 唱片大小随桌面视口高度调整，减小内容区内边距，减少音柱落到首屏下方的问题；手机使用独立宽度规则。
- LRC 当前行加入轻微淡入和按行时间区间渐进着色。着色进度随播放、拖动进度条和点击歌词更新；这是行时间估算，不是逐字时间标签。纯文本歌词不生成假的时间进度。
- 歌词保留原文与按钮无障碍名称，着色覆盖层对读屏隐藏；系统减少动态效果时显示静态高亮。
- 鼠标柔光半径由 180px 缩至 64px，降低亮度；唱片倾斜幅度减半，光环从三个减到两个，常驻粒子从 68 减到 42。
- 点击光波最大半径由约 128px 减至约 73px，最多同时保留四组；保留引力/流星切换及控件点击排除。

92 项前端测试全部通过，生产构建成功。

桌面与 390×844 手机合成数据预览确认音柱间距约 16px，无横向溢出。桌面 720px 高度预览中音柱完整位于首屏。

## 本轮源码

```text
frontend/src/components/music/MusicStage.vue
frontend/src/js/utils/stage_effects.js
frontend/tests/music-stage.test.mjs
```

## 上传

构建完成后：

```powershell
cd D:\LLM\AIFriends\backend
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

先上传静态资源，再上传入口模板，随后浏览器强制刷新。无需上传数据库、`.env`、`media/` 或向量库。
