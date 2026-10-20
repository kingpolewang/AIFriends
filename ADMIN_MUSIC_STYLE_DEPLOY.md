# Admin 多 Agent 授权与音乐悬浮文字修复

## 管理员授权

登录 `/admin/`，进入「认证和授权 → 用户」，搜索并打开账号。在「多 Agent 对话权限」中勾选「允许使用和配置多 Agent 对话」，保存即可。

用户列表还支持「授权所选用户使用多 Agent 对话」和「撤销所选用户的多 Agent 授权」批量操作。用户资料列表支持按用户名、邮箱搜索并直接修改该授权。执行用户列表的授权操作需要同时拥有修改用户和修改用户资料的后台权限；超级管理员默认拥有。

复用现有 `UserProfile.can_configure_multi_agent` 字段，授权同时允许对话和创建、配置自己的房间。已有授权继续生效，后台工作人员默认拥有权限。撤销后下一次接口请求即被拒绝；未授权账号无法读取房间对话或触发模型调用。前端展示权限提示，用户可点击「刷新权限」重新检查，无需退出登录。

本次没有数据库结构变更。音乐歌曲行、操作菜单、按钮和弹窗改用主题配对的文字与背景色；六种主题的悬浮文字颜色通过 4.5:1 对比度检查。

## 上传服务器

从本地后端目录执行，沿用 `ali` 别名：

```powershell
cd D:\LLM\AIFriends\backend
scp web/admin.py ali:backend/web/admin.py
scp web/services/multi_agent_permissions.py ali:backend/web/services/multi_agent_permissions.py
scp web/views/multi_agent.py ali:backend/web/views/multi_agent.py
scp web/views/user/account/get_user_info.py ali:backend/web/views/user/account/get_user_info.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

随后重启服务器现有 Gunicorn 进程或对应服务。静态资源与 HTML 模板应作为同一版本一起上传，先上传静态文件，再更新模板。上述命令不会上传或替换 `db.sqlite3`、`media/` 或 `.env`。本次修改无需调整 Nginx 配置。

如果上一版一起听功能尚未部署，应先完成 `MUSIC_LISTENING_DEPLOY.md` 中的上传和 `0019` 数据库迁移。

## 验证

权限测试：`python manage.py test web.test_multi_agent_permissions`。

前端音乐对比度检查：在 `frontend` 目录执行 `node --test tests/music-contrast.test.mjs`。
