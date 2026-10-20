# 音乐播放与一起听更新

播放器支持顺序、随机、列表循环和单曲循环。音乐空间新增一起听房间：创建或加入房间后，所有成员共用点歌队列，可以控制播放、暂停、进度、切歌和播放模式。歌曲显示点播人，房主可删除房间；成员可移除自己点的歌，房主可管理整个队列。

点击「邀请朋友」可复制 `/music?listen=房间编号` 链接。刷新网页后，音乐页显示上次房间的加入按钮，需要点击后恢复一起听。切换网站页面不会退出房间。关闭播放器会退出一起听，其他用户继续播放。

同步使用服务器时钟和约 2.5 秒一次的状态请求，网络延迟可能造成短暂误差；检测到约 1.2 秒以上的进度偏差时会校正。连接异常自动重连。浏览器禁止自动播放时，点击播放器中的播放按钮即可继续。音量只影响自己。

房间、成员、点歌队列、模式和播放位置保存在 Django 数据库中。日常同步仅发送播放状态与在线成员；版本变化时才附带歌曲队列，歌词按需单独获取。没有新增前端依赖，也不需要调整现有 Nginx 路由。

## 上传服务器

以下命令从本地 `D:\LLM\AIFriends\backend` 目录执行，沿用 SSH 别名 `ali`：

```powershell
cd D:\LLM\AIFriends\backend
scp web/models/listening.py ali:backend/web/models/listening.py
scp web/models/__init__.py ali:backend/web/models/__init__.py
scp web/views/listening.py ali:backend/web/views/listening.py
scp web/views/music.py ali:backend/web/views/music.py
scp web/urls.py ali:backend/web/urls.py
scp web/admin.py ali:backend/web/admin.py
scp web/migrations/*.py ali:backend/web/migrations/
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

应先上传静态资源，再上传匹配的 HTML 模板。上述命令不上传 `db.sqlite3`、`media/`、`.env` 或向量库，不会替换服务器现有用户数据。

随后在服务器项目的 Python 环境内执行：

```bash
cd /home/acs/backend
python manage.py migrate
```

新迁移为 `0019_listeningentry_listeningroom_listeningentry_room_and_more.py`，在已有数据库上增加一起听相关表。完成后重启现有 Gunicorn 进程或对应的 systemd 服务，启动方式继续沿用原配置。

## 开发检查

```powershell
cd D:\LLM\AIFriends\backend
python manage.py test web.test_listening
cd ..\frontend
node --import ./tests/register-music-loader.mjs --test ./tests/music.test.mjs
npm.cmd run build
```

后端测试覆盖加入/退出、权限、共同点歌、歌单批量点播、四种播放模式、进度同步、重复请求、旧版本冲突、歌曲删除和按版本精简传输。测试使用独立测试数据库。
