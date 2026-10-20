# 多 Agent 自定义 API 修复

之前所有调用异常都会被替换成「当前模型暂不可用，我会保留这轮讨论」。这句话无法区分密钥无效、模型不存在、参数不支持、限流和网络异常。

本次更新允许输入服务商的真实模型 ID，并保留每位 Agent 的独立模型。自定义 API 地址和密钥成对使用，不会拿系统密钥补齐另一平台的配置。编辑时密钥留空会保留已保存的密钥；勾选「使用系统 API」则在保存后清除自定义配置。修改 Agent 配置会保留其数据库编号和历史消息关联。

请求保持 `stream=true`，移除了强制的 `stream_options` 参数，正确发送 system/user/assistant 消息，并按 UTF-8 解析 SSE。失败会显示具体原因及上游 HTTP 状态，不再生成虚构回复。错误记录不会参与后续模型对话；已收到的部分输出在中断时保留并标注。

## 云知声填写方式

在每位 Agent 的配置中填写：

- API 地址：`https://maas-api.unisound.com/v1/chat/completions`，也支持 `https://maas-api.unisound.com/v1`。
- API Key：云知声该账号的密钥。
- 模型 ID：控制台实际开通的模型，例 `u2-flash`；不要直接套用另一平台的模型名称。
- 使用系统 API：取消勾选，填写地址或密钥时页面会自动切换到自定义 API。

点击「测试连接」验证一条短消息的真实 SSE 输出，成功后再点击「保存配置」。测试使用当前编辑的参数，未填写新密钥时可使用该 Agent 已保存的密钥；只允许房主或后台管理员测试已保存的配置。测试不会保存房间配置或写入对话历史。

云知声的模型及接口说明可查阅[官方快速开始](https://maas.unisound.com/docs/guide/quickstart)和[平台介绍](https://maas.unisound.com/docs/guide/overview)。模型是否可用取决于账号权限和额度。

## 上传服务器

从本地后端目录执行，沿用 `ali`：

```powershell
cd D:\LLM\AIFriends\backend
scp web/services/ai_sse.py ali:backend/web/services/ai_sse.py
scp web/services/multi_agent_permissions.py ali:backend/web/services/multi_agent_permissions.py
scp web/views/multi_agent.py ali:backend/web/views/multi_agent.py
scp web/urls.py ali:backend/web/urls.py
scp -r static/frontend ali:backend/static/
scp web/templates/index.html ali:backend/web/templates/index.html
```

上传前应在本地 `frontend` 目录完成 `npm.cmd run build`，再将静态资源和匹配的模板一起上传。随后重启原有 Gunicorn 服务。

本次没有数据库结构变更，不需要新的数据库迁移。上传命令不包含服务器的 `.env`、`db.sqlite3`、`media/` 或向量库。

## 验证

在后端目录执行 `python manage.py test web.test_ai_sse web.test_multi_agent_permissions`。测试使用模拟上游响应，不调用真实账号的模型 API，覆盖自定义密钥优先、配置不完整、模型保存、UTF-8 SSE、401/403/404/429、流式中断、错误脱敏、历史配置保留和连接测试权限。
