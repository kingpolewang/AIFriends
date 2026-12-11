# 互动舞台与紧凑导航

后续音柱布局、歌词着色和缩小特效的调整见 [LYRICS_STAGE_POLISH_DEPLOY.md](LYRICS_STAGE_POLISH_DEPLOY.md)，其中的粒子与光波数量为最新配置。

本轮仅更新前端，无新依赖、无数据库迁移，已完成生产构建。

## 使用

- 点击顶部菜单按钮展开或隐藏左侧导航；内部收起按钮已移除。手机端顶部按钮始终可用，也支持点击遮罩或 Escape 收起。
- 导航改为顶部栏下方的 208px 宽浮动面板，高度随内容变化，最高 550px；小屏幕或底部播放器打开时进一步限制高度并允许内部滚动。桌面展开状态仍在当前浏览器保存。
- 在歌曲详情中开启“沉浸舞台”和“光效增强”，移动鼠标会牵引粒子、移动柔光，并让唱片产生轻微透视倾斜。
- 点击舞台空白区域释放光波与粒子；手机轻触同样适用。点击歌词、按钮、表单及其他控件不触发特效，仍执行原有操作。
- “引力星场 / 流星爆发”按钮可切换粒子吸引、排斥及点击爆发的形态。
- 音乐暂停后也可点击释放一次短暂光波。关闭光效增强、切到后台或开启系统减少动态效果时停止互动动画。
- 常驻粒子 68 个，同时最多保留 6 组点击效果，每组约 1.2 秒；渲染最高约 30 FPS，像素比最高 1.5。关闭舞台会清理事件、观察器与帧回调。

## 验证

91 项前端测试全部通过，生产构建成功。补充测试覆盖空白点击、控件点击排除、暂停时点击、关闭互动、外部导航按钮与内部按钮移除。

桌面预览确认无横向溢出，导航面板高度约 488px、宽 208px。手机导航交互通过组件测试；最后一次手机浏览器实测因浏览器连接异常未完成。

## 本轮源码

```text
frontend/src/components/navbar/NavBar.vue
frontend/src/components/music/MusicStage.vue
frontend/src/js/utils/stage_effects.js
frontend/tests/navigation-voice-effects.test.mjs
```

## 上传命令

```powershell
cd D:\LLM\AIFriends\backend
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

先上传静态文件，再上传模板，完成后浏览器强制刷新。无需上传数据库、`media/`、`.env` 或向量库，无需修改 nginx location；如果生产服务缓存入口模板，按服务器现有方式重启 Gunicorn。
