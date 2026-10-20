# 本轮更新：博客阅读页与多 Agent 聊天性能

## 页面与交互

- 博客详情页重新整理标题、作者、标签、发布日期、更新时间与封面，使用有留白的正文阅读栏。
- 桌面端提供侧边目录与阅读工具；移动端目录默认折叠。
- 支持阅读进度、当前章节提示、三档字号、宽屏阅读、代码复制、文章链接复制及回到开头。
- 字号与行宽偏好保存在当前浏览器；正文继续支持现有 Markdown、LaTeX 和代码渲染，字体与色彩沿用网站主题。
- 作者 ID 有效时才创建作者主页链接，防止缺少路由参数导致页面渲染失败。

排版参考 [Tailwind 官方博客](https://tailwindcss.com/blog/tailwindcss-v4) 的文章信息层级，并适配本网站的主题和导航。

## 聊天性能修复

- 将短时间内的 SSE 文本增量按约 50ms 合并更新，仍然连续流式显示。
- 使用消息行缓存与稳定的历史消息对象，避免每次增量重新处理历史消息。
- 将滚动布局读取与写入合并到动画帧，保留用户主动上翻和气泡内滚动的位置。
- 历史消息在屏幕外可跳过绘制，正在输出的消息继续正常渲染；去除聊天大面板的背景模糊，降低绘制成本。
- 消息刷新避免重复并发请求，切换房间和离开页面时取消无效请求；隐藏页面暂停轮询。
- 防止发言前发出的旧 GET 响应覆盖刚刚完成的新对话。
- 完成、打断与连接结束前处理剩余文本，避免丢失最后一段输出。

实现参考 [Vue 官方性能指南](https://vuejs.org/guide/best-practices/performance.html)。这些修改针对浏览器渲染与请求竞争，不会改变模型服务商的生成速度。

## 本机上传命令

已完成生产构建。本轮无需新依赖、后端源码更新或数据库迁移。

在本机 PowerShell 执行，先上传静态文件，再上传入口模板：

```powershell
cd D:\LLM\AIFriends\backend
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

上传后重启 Gunicorn，再刷新页面。本轮不修改 Nginx。上述命令不会覆盖数据库、`.env`、`media/` 或其他用户数据。

## 服务器并发设置

此前日志中的 `sync` 模式每个 worker 同时只能处理一个请求。3 个 worker 被 3 条 SSE 长连接占用时，其他请求可能排队，包括暂停和打断操作。`--worker-connections 1000` 不会使 sync worker 同时处理 1000 个请求。工作模式说明见 [Gunicorn 官方文档](https://gunicorn.org/design/)。

若仍使用此前的手动启动方式，停止原有实例后，在服务器上使用线程模式启动；socket 路径保持原样：

```bash
cd /home/acs/backend
gunicorn --workers 3 --worker-class gthread --threads 4 --worker-connections 1000 --timeout 600 --graceful-timeout 30 --bind unix:/home/acs/backend/gunicorn.sock backend.wsgi:application
```

如果由 systemd 或 Supervisor 托管，把对应服务的启动命令改成上述参数后，使用现有服务管理方式重启，不要额外启动第二个实例。每个活跃 SSE 请求仍会占用一个线程；这里的线程数是起点，需要根据实际并发量与服务器资源调整。

## 验证记录

- 32 项前端测试通过。
- 用真实 Vue 聊天组件和模拟接口验证：100 条历史消息、5000 个连续 SSE 片段不会重复计算历史消息时间；流结束前剩余文字不会丢失；迟到的旧请求不会覆盖新消息。
- 生产构建成功，入口模板与静态入口同步；保留已有大分包及 daisyUI `@property` 构建警告。
- 浏览器预览工具初始化失败，未完成实际浏览器视觉和帧率验收；未调用真实模型接口，未验证服务器当前运行参数。
