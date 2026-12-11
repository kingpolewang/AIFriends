# 词库扩充 v2：1319个词项与短语

本轮仅更新后端数据和词库来源说明，不需重新打包或上传前端。服务器原有数据库、学习记录和管理员修改的释义均保留。

## 收录范围

- 原有260个词项、短语和长句全部保留。
- 增加59个材料中涉及的搭配、词形和构句要点，包括 `without doing`、`take into account`、`regard A as B`、`tell whether`、`refrain from doing`，以及 `demonstrate` / `demonstrates` 等词形。
- 新增1000个核心扩充词，按名词、动词、形容词、副词和逻辑衔接分类。仍然只进行英译汉，自动用于现有三种游戏、词库检索、收藏和复习。
- 对其中39个词进行阅读语境的优先义整理，例如 `sector`（部门、行业、领域）、`chip`（芯片、碎片、薄片）、`assessment`（评估、评价、估价）。其余词保留简短的词典核心义。
- 全新数据库执行全部迁移后为1319项。已有数据库若存在相同词项则跳过，因此新增数以实际数据库为准，管理员自建的其他词项也会继续保留。

## 筛选依据与来源

扩充词来源：[skywind3000/ECDICT](https://github.com/skywind3000/ECDICT)，字段说明见其 [README](https://github.com/skywind3000/ECDICT/blob/master/README.md)。

选择带 `cet6` 且不带 `cet4` 标签的进阶词项，排除原有词、无中文义项、无有效词频的项目及非标准拼写。按 `frq`（当代语料库频次顺序）升序筛选1000项，以 `bnc` 和拼写作为同频次的排序依据。这是语料库常用度参考，不表示2020—2025年六级真题出现次数，也不宣称官方统一1000词。

原始CSV仅用于本地生成，未放入运行时目录，不会在用户访问网站时下载。冻结的 `cet6_seed_v2.json` 包含筛选方法、原始CSV SHA-256、词项词频参考和本次计数。许可保留在 `web/data/ECDICT_LICENSE.txt`。

原始数据SHA-256：`d1ecbdf9ee2b920afb6f430ca6b6bb9f559588cf0dff86e04bd255f9390843cc`。

本地维护文件：

- `web/data/cet6_supplement_v2.txt`：搭配与词形补充。
- `web/data/cet6_reading_overrides_v2.txt`：阅读优先义整理。
- `scripts/build_vocabulary_seed_v2.py`：从本地ECDICT CSV生成冻结JSON的脚本，无额外依赖。

已经部署过的冻结JSON和迁移不应重新改写来更新词义。后续词义修改使用 admin；后续再次扩充应新增版本与迁移。

## 已上传上一轮模块时，本轮上传命令

本地 PowerShell：

```powershell
cd D:\LLM\AIFriends\backend
scp web/data/cet6_seed_v2.json web/data/ECDICT_LICENSE.txt ali:backend/web/data/
scp web/migrations/0030_expand_vocabulary_v2.py ali:backend/web/migrations/
scp web/views/vocabulary.py ali:backend/web/views/
```

服务器终端：

```bash
cd /home/acs/backend
python3.14 manage.py migrate
```

然后按现有方式重启 Gunicorn 并刷新词汇页面。数据库迁移0030会批量新增缺少的词项，不更改任何已有词项的ID、中文释义、分类、停用状态或学习进度。重复执行迁移不会重复插入；按忽略大小写和规范化空白后的词项去重。

若上一轮整个游戏模块尚未上传，请先按 `VOCABULARY_GAME_DEPLOY.md` 的完整上传命令上传模块，再上传本轮这些文件，最后一起执行迁移。

无需上传本地 `db.sqlite3`、`media/`、`.env`，无需清空旧数据或修改 nginx。

## 验证

17项词汇模块测试覆盖原260项完整保留、明确指定的词项和搭配、1000个有词频参考的核心词、格式和去重、重复迁移保护，以及房间、同步、计分、复习等既有功能。测试使用隔离内存数据库，不读取或修改实际用户数据库。
