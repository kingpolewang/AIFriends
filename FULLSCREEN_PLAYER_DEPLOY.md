# 全屏播放与隐藏控件

本轮仅修改前端，无数据库迁移、无新依赖。

- 展开的播放页覆盖整个网站视口，唱片、歌词和视频使用主要空间；背景页面暂停滚动并不可交互。
- 顶部收起/舞台开关、底部播放条、视频/光效设置不占用内容布局，平时不显示标志。桌面移入对应边缘区域时出现，手机轻触后短暂显示；键盘聚焦也可唤出控件。
- 视频设置使用悬浮折叠面板。队列、错误信息按需显示；收起播放页可继续浏览网站，音乐保持播放。
- 悬浮设置区新增“隐藏歌词 / 显示歌词”。隐藏时移除整个歌词面板，唱片支持鼠标或触屏自由拖动，位置保存在当前浏览器；设置内可回到中央，方向键可微调、Home 居中；显示状态保存到当前浏览器，再次展开舞台时恢复，切换不影响音乐进度。
- 视频全屏遮罩由原来的重度暗化改为轻度遮罩，歌词区域完全透明，去掉底色、投影和模糊，使用文字阴影及细描边提高亮色视频上的可读性。
- 全屏播放页与图片禁用文字选择和图片拖拽，视频地址输入框保留正常编辑、选中能力。
- 手机竖屏采用上下布局；低高度窄屏优先显示歌词，隐藏唱片以避免挤压。

94 项前端测试通过；桌面和 390×844 手机合成视频预览确认舞台填满视口、默认播放条透明隐藏、无横向溢出，视频明亮且歌词可读。

## 上传

```powershell
cd D:\LLM\AIFriends\backend
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

先上传静态目录，再上传模板，浏览器强制刷新。无需上传数据库、`.env`、`media/`、向量库，无需修改 nginx location。

## 源文件

```text
frontend/src/App.vue
frontend/src/assets/main.css
frontend/src/components/music/MusicPlayer.vue
frontend/src/components/music/MusicStage.vue
frontend/src/js/utils/disc_drag.js
frontend/tests/music-stage.test.mjs
frontend/tests/disc-drag.test.mjs
```

唱片拖动使用指针捕获，限定在舞台范围内；窗口缩放时按归一化位置重新定位。显示歌词时恢复正常布局，关闭舞台会清理拖动监听与观察器。
