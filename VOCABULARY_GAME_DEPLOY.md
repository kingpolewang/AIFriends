# 六级词汇游乐场：使用与部署

入口：左侧导航“词汇游乐场”，页面路径 `/vocabulary`，需要登录。初始260个用户提供的词项、短语与长句，包含词性、中文释义和翻译提示。扩充v2后共1319项，扩充及上传方法见 `VOCABULARY_EXPANSION_DEPLOY.md`。仅进行英译汉，不标称官方统一词频表。

## 已实现

- 闪电选义：英文选中文，限时、连击、速度加分，单人或多人对战。
- 翻牌配对：每轮四个英文与四个中文选项，先选英文，再匹配中文。每词一次机会，错误后给出讲解。较长句子请用另外两种玩法。
- 协作打怪：同一套题，全队正确翻译次数达到总词次70%即击败遗忘怪，全部轮次完成后结算。
- 1—8人房间：邀请码和邀请链接、公开/不公开、分类、轮数、限时、准备、开局、实时分数、在线状态、房主移出等待中的玩家、退出和房主转交、删除房间、再来一局。
- 刷新时根据 URL 房间码重连。已经开始的游戏仅原有活跃成员可重连，其他用户需等下一局。
- 个人词库：英文/中文/翻译提示检索、分类、收藏、错词、到期复习、点击翻看中文、记忆等级和统计。词库按24条分页，不一次传完整词库。
- 服务器判分；答案提交幂等，拒绝过期题目和旧局请求。题目揭晓前不向其他玩家发送答案映射。所有人作答或计时结束后，揭晓4秒，再自动下一轮。
- 使用已有 Vue、Django 和数据库，无需新增依赖、Redis、WebSocket 或后台常驻任务；兼容现有 Gunicorn/nginx。前端游戏中约1.2秒轮询，等待中3.5秒，后台标签页10秒；revision未变化时省去题目和讲解，旧响应不会覆盖新答案。
- 学习进度保存在数据库。答错/超时后等级归零，5分钟后到期；连续答对后复习间隔为1、3、7、14、30天。3级以上计为稳固记忆。出题优先取房主的错词和到期词，再补充其他词。多人共用同一套题。
- 房间删除、最后一人退出时级联删除临时游戏记录；个人学习进度保留。再来一局时替换旧题组与上一局答题明细。
- 六种外观沿用网站 Design Tokens，支持手机。界面预览使用模拟数据，不写入现有用户数据。

## 数据库与 admin

新增 `VocabularyWord`（词库）、`VocabularyProgress`（个人学习）、`VocabularyRoom`（房间/本局题组）、`VocabularyMember`（成员/分数）、`VocabularyAnswer`（本局作答）五个模型。

admin 可维护词项、释义、分类、提示和例句，可通过“启用”开关停用词项。词项采用停用而不是删除，防止破坏正在进行的游戏；房间可删除。游戏题组、计分与答题明细只读，避免手改产生重复计分。

迁移0028创建新表；0029读取 `web/data/cet6_seed_v1.txt` 导入初始词库，只补充不存在的词项，不覆盖已存在的词项。不要删除该种子文件，其他环境首次迁移需要读取它。

## 本轮上传命令（本地 PowerShell）

前端已构建到 `backend/static/frontend`，并同步到 Django 模板。先上传资源，最后上传模板。

```powershell
cd D:\LLM\AIFriends\backend
ssh ali "mkdir -p /home/acs/backend/web/data"
scp web/models/vocabulary.py web/models/__init__.py ali:backend/web/models/
scp web/services/vocabulary.py ali:backend/web/services/
scp web/views/vocabulary.py ali:backend/web/views/
scp web/admin.py web/urls.py ali:backend/web/
scp web/data/cet6_seed_v1.txt ali:backend/web/data/
scp web/migrations/0028_vocabularyword_vocabularyroom_vocabularymember_and_more.py web/migrations/0029_seed_vocabulary_v1.py ali:backend/web/migrations/
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

服务器执行（使用运行该项目的 Python 环境）：

```bash
cd /home/acs/backend
python3.14 manage.py migrate
```

然后重启当前 Gunicorn 服务，浏览器 Ctrl+F5。无需更改 nginx，不需覆盖 `db.sqlite3`、`media/`、`.env` 或其他用户数据。新增表与词库由迁移创建，不能上传本地数据库替代服务器数据库。

## 验证

前端99项测试通过；后端211项隔离内存数据库测试通过（含本模块14项）。覆盖房间权限、准备/开始、双人同步、统一超时、重复提交、配对、错词、隐私、容量、房主转交和再开一局。构建成功；浏览器检查桌面/手机及科技、自然主题，手机未出现横向溢出。

本轮未连接或修改服务器数据库，也未自动上传或重启服务器。部署前应按现有运维流程备份数据库。
