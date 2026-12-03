# 智能出题与教师审校的 Nexent 接入

本目录包含可运行的 MCP 服务、智能体系统提示词、Nexent 导入候选和独立验证脚本。目标环境里的模型、工具和知识库资源需绑定后，再由平台导出提交版 `agent.json`。

## 本地验证

单独验收时，在项目根目录执行以下命令。验证会在临时端口启动应用和 MCP，自动使用一次性数据库和随机令牌。脚本验证认证、跨站请求拒绝和试卷查询的数据范围，退出时关闭服务并清理临时文件。

```bash
python3 -B integrations/nexent/smoke.py --isolated
```

从项目根目录按主 README 启动工作台，默认服务地址为 `127.0.0.1:8177`。另开终端启动 MCP 服务：

```bash
python3 -B integrations/nexent/mcp_server.py
```

保留两个服务，运行：

```bash
python3 -B integrations/nexent/smoke.py
```

脚本检查候选结构和提示词一致性，通过 Streamable HTTP 握手发现工具，再调用真实工作台 API。只核对候选时可使用 `--candidate-only`。工作台改端口后，启动 MCP 时用 `--app-url` 指向对应地址。

MCP 默认监听 `http://127.0.0.1:8117/mcp`。MCP 生成结果为预览草稿。题库持久化、教师审校和文件导出在工作台完成。

MCP 默认用本地出题。已配置工作台的兼容模型后，可以把工具参数 `mode` 设为 `model`，本次会把选定的教材证据片段交给配置的模型端点处理。仅在获准的素材和模型环境中使用该路径。

## 按年级学科预览模拟卷

工具 `browse_school_curriculum` 查询学段、年级和学科，`preview_school_paper` 返回指定学科的学生版卷面和材料。八年级数学用 `middle / 8 / math`。预览不产生卷档。需要归档、教师评分版或 Word 时在「学段命题」操作。

## 在 Nexent 导入并绑定

1. 确认 Nexent 已配置一个支持工具调用的聊天模型。用 **智能体仓库 → 我的智能体 → 导入**，选择 `agent.import-candidate.json`。确认智能体名称为 `question_studio`，并在智能体编辑页配置所选模型。
2. 进入 **MCP 仓库 → 我的 MCP → 添加 MCP 服务**。选择「远程」，服务名填 `question-studio`，URL 填平台可访问的 MCP 地址。若部署页面提供传输方式选择，选 Streamable HTTP；如设置了令牌，填写对应的 Bearer 认证。执行连通性校验后保存。
3. 在智能体编辑页的工具选择中绑定这组 MCP 工具。它们提供教材读取、命题预览、蓝图供给预检与试卷版本概要。
4. 创建名为「教材出题与教师审校知识库」的知识库并上传 `knowledge-seed.md`。索引完成后，在智能体配置中连接该知识库。工具返回的业务字段与引用以工作台的数据为准。
5. 在编辑页验证系统提示词与 `system-prompt.md` 一致。若目标版本在导入时转换了结构化提示词，按同一文件补齐编辑页的职责、约束和示例。测试「请基于示例讲义出四道题，单选、多选、简答、判断各一道，给出证据位置。」并查看工具调用详情。
6. 在验证成功的实例中保存配置，从 **我的智能体 → 导出** 取得平台生成的 JSON 或 ZIP。提交前移除其中可能出现的私有地址、认证头和密钥。配套保留工具代码、知识文档、部署说明和真实测试记录。

### Nexent 在 Docker 时

仅在自有、可信的本机网络开放 MCP。先在当前终端设置随机且至少 24 字符的 `NEXENT_MCP_TOKEN`，再启动服务：

```bash
python3 -B integrations/nexent/mcp_server.py --host 0.0.0.0
```

在 Docker Desktop 的 Nexent 中，服务 URL 可填 `http://host.docker.internal:8117/mcp`，认证填相同令牌。若更换为反向代理或自有域名，使用 `--allowed-host 你的主机名`，并在可信网络或 TLS 代理下开放 MCP。业务 API 继续只监听本地。

### 北向验证

普通发布后，可在同一终端预先设置 `NEXENT_API_KEY`，用以下命令从本地客户端调用已发布版本：

```bash
python3 -B integrations/nexent/smoke.py --nexent-url http://127.0.0.1:5013
```

脚本向 `POST /nb/v1/chat/run` 发起流式对话并检查最终回复。通过网关时补充其 `/api` 前缀；智能体名称改变时加 `--agent-name`。若服务端不返回工具过程事件，平台调试页可用来核对真实的工具轨迹。

## 实测记录与范围

- 候选通过 Nexent v2.8.3 发布源码中导入数据模型的校验。v2.8.5 的模型源码文件与 v2.8.3 逐字节一致。候选保留待配置的目标实例资源。
- 本地用真实工作台、独立 SQLite 数据库和官方 MCP Python SDK 1.30.0 联测，确认 Streamable HTTP 2025-11-25 可用。基础流程读取示例教材及章节，预览单选、多选、简答、判断各 1 题。题库和审计行数保持不变。跨站 Origin 被拒绝，缺少材料号的请求返回明确错误。
- 已有 6 个工具可读取教材、预览命题、查看冻结版本及计算组卷覆盖和候选缺额。预检接受可选优化策略和回避版本。逐题选题依据、题库编号、答案与作答数据留在教师工作台。
- 第 7 个工具 `explain_exam_quality` 接受教师在测验诊断页手动导出的匿名汇总 JSON。工具校验题号、分母和样本条件，复算客观题满分率区间和复核顺序。摘要只传统计值，答卷与试题内容由教师在本机核对。 [诊断操作和口径](../../docs/exam-quality.md)
- 额外使用回环模型测试替身验证了 OpenAI 兼容接口，检查工具到业务服务再到模型端点的请求、限定的教材证据和返回结构。该测试只证明接口和校验，不评价任何真实模型的命题质量。

- 第 8 个工具 `explain_rescore_impact` 接受教师主动下载的匿名试算人数。区分拟升分、拟降分、持平、已发布受影响及尚未完整评分，逐席明细保存在教师工作台。 [计分口径与复核流程](../../docs/exam-rescoring.md)

当前开发环境的 Docker daemon 未运行，也未提供可用的 Nexent 实例或模型凭据。平台导入、模型和知识库绑定、北向对话及正式导出需要在目标实例验证。

## 参考

- [Nexent v2.8.3 导入数据模型](https://github.com/ModelEngine-Group/nexent/blob/v2.8.3/backend/consts/model.py) · [v2.8.5 源码](https://github.com/ModelEngine-Group/nexent/blob/v2.8.5/backend/consts/model.py)
- [Nexent MCP 服务接入](https://modelengine-group.github.io/nexent/zh/integration/integration-in/mcp.html)
- [Nexent 智能体导出](https://modelengine-group.github.io/nexent/zh/integration/integration-out/agents-export.html)
- [Nexent 北向 API](https://modelengine-group.github.io/nexent/zh/integration/integration-out/northbound-api.html)
- [MCP Streamable HTTP 传输规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
