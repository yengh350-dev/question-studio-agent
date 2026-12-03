# 题研工坊 · 智能出题助手

题研工坊是给中小学教师使用的本地命题工作台，也是 ModelEngine 第 17 题「智能出题助手」的实现。老师可以从年级和学科开始备一份纸卷，也可以带着自己的教材来，从原文选题、审校入库，再组卷开考。

**先翻一份作品。** 八年级数学学生卷留有阅卷栏、几何图和作答空间，教师卷给出同题的答案和评分依据。两份文件都由工作台生成，可以直接下载查看。[学生卷 PDF](docs/school-samples/八年级数学-学生卷.pdf) · [教师卷 Word](docs/school-samples/八年级数学-教师卷.docx) · [更多年级样卷](docs/school-papers.md)

![题研工坊实际首页，可从小学、初中、高中进入分科命题，也可以凭纸面印发号找回原卷](docs/navigation-home.png)

### 在本机试一份卷

下载并解压整个仓库，进入包含 `main.py` 的目录。使用 Python 3.9 或更新版本运行下面的命令，然后在浏览器打开 [教师工作台](http://127.0.0.1:8177/)。

```sh
python3 main.py --port 8177
```

Mac 用户也可以双击「打开工作台.command」。想独立演练时，可在「现场试用」文件夹打开试用工作台。分科命题可离线运行；导入文本型 PDF 需要安装项目的 `requirements.txt`。

## 一份试卷怎样走完一堂课

[![教学工作流。分科纸卷从选学段到按班印发、按号勘误；自有教材从选取证据到审校入库、冻结蓝图并开展课堂讲评](docs/github/teaching-workflow.svg)](docs/github/teaching-workflow.svg)

### 分科纸卷 · 从八年级数学到按班补印

1. **决定出什么。** 在「初中 → 八年级 → 数学」选择卷型。命题底稿列出题组、分值和建议用时，可展开试排第一题。小学低年级及实践课程还提供活动单和教师观察依据。[分科命题底稿](docs/school-setting.png)
2. **校订卷面。** 生成后先看学生卷，再切到教师卷核对解答。教师可改题干、选项、答案或评分依据，另存为 V2，V1 仍可重开。[教师校订实拍](docs/school-revision.png)
3. **分给两个班。** 在「班级印发与补印」登记班级，分别下载学生用卷和教师留存卷。每页印有版本与印发号。如果一班用了 V1、二班用了 V2，补印时按各自纸面编号取回当时的原文件。[班级印发实拍](docs/class-issue.png)
4. **处理印后错题。** 保存修订后，打开「印后勘误」，按印发号核对哪些班的题面或评分依据受影响。确认后生成对应的勘误单，线下转交后登记。已经印出的原卷和历史勘误单仍可核查。[印后勘误实拍](docs/issued-errata.png)

### 自有教材 · 从一句原文到逐题讲评

1. 在教材书架导入 DOCX、TXT、Markdown 或可提取文本的 PDF。按章节与知识点选择出题范围，在证据台核对原句、位置和条件。[教材证据说明](docs/evidence-upgrade.md)
2. 指定题型、难度和数量后生成草稿。打开每道题检查题意、答案、解析与教材出处，订正后由教师送审、确认入库。[逐题审校实拍](docs/navigation-question.png)
3. 在「试卷与课堂」配置蓝图并预检题源。缺题时可以补充题库或调整配额，满足要求后再冻结版本。要给两个班准备平行卷，还可以设置共用题上限。[组卷与预检](docs/assessment-upgrade.md) · [平行卷](docs/parallel-upgrade.md)
4. 用冻结卷安排考试场次，给每位考生发放自己的作答邀请。交卷后批阅简答，用题目表现和选项分布组织讲评。发现答案键疑点时，可先查看不同给分方案对本场成绩的影响。[考试场次](docs/exam-sessions.md) · [逐题诊断](docs/exam-quality.md) · [答案键复核](docs/exam-rescoring.md)

## 后端如何保留教学依据

[![题研工坊后端结构。教师通过本机 HTTP 服务调用分科卷本、教材题库与测评模块；三组业务使用 SQLite 保存版本、印发原件和课堂记录。考生入口独立运行，Nexent MCP 与外部模型按需启用](docs/github/backend-architecture.svg)](docs/github/backend-architecture.svg)

| 要追查的问题 | 代码入口 | 可以核对的依据 |
| --- | --- | --- |
| 题目出自哪里，教师改过哪一版？ | [教材生成](engine.py) · [证据定位](evidence.py) · [教材修订](revisions.py) | 选定原文、草稿和审校记录，以及教材换版后需要人工复核的题目 |
| 某班实际拿到哪一份卷？ | [卷本与校订](school_papers.py) · [班级印发](school_issues.py) · [印后勘误](school_proofs.py) | 原印发号、独立保存的两份 Word、历次签发和转交记录 |
| 诊断和评分对应哪一次考试？ | [冻结组卷](assessments.py) · [考试场次](exam_sessions.py) · [题目分析](quality.py) · [改分试算](rescoring.py) | 卷档版本、个人作答、批阅状态、有效样本量及备选给分结果 |

默认教师服务监听本机 `8177` 端口，业务数据保存在 SQLite。需要学生联网作答时，另启考生入口并分别发放邀请。外部模型仅在选择模型出题且配置端点后使用相应教材证据；教学适用性和评分口径由教师核定。Nexent 接入目录含 MCP 服务、系统提示词和导入候选，目标实例需要绑定自身的模型与工具。[独立考生入口](docs/learner-gateway.md) · [Nexent 接入与隔离烟测](integrations/nexent/README.md) · [工作区备份与恢复](docs/workspace-recovery.md)


[图解与界面索引](docs/github/README.md) · [版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE)

[查看印后勘误图解](docs/github/issue-correction.svg)

---

## 完整操作与开发文档

第 17 题「智能出题助手」的独立工作台。教师可以按学段和年级直接生成分科课堂卷，也可以使用自己的教材命题。教材出题支持上传资料，按章节、知识点、题型、难度和总量生成题目，逐条核对原文，通过人工审校后入库。可检索并批量导出 Excel、Word 或 Markdown。已入库题可按蓝图组卷并冻结版本。冻结版可用于独立练习、班级计时考试、简答批阅和逐题讲评。

首页从学段打开年级和学科。手上已有纸卷的老师也可以输入印发号，找回该班原件，对照后续修订，分别生成学生和教师勘误单。[命题首页实拍](docs/navigation-home.png) · [班级勘误说明](docs/school-papers.md)

采购方可在现场核验后记录试点决定、适用范围、跟进人和下一步。依据有变化时，页面会提示复议。[采购评审说明](docs/pilot-meeting.md)

## 从 Finder 打开

本机需要 Python 3.9 或更新版本。两种工作区可以同时打开。

| 用途 | 从项目文件夹进入 | 停止与排查 |
| --- | --- | --- |
| 日常工作 | 双击「打开工作台.command」继续使用原工作库 | 在同一目录双击「停止工作台」或「试用自检」 |
| 现场演练 | 在「现场试用」文件夹双击「打开试用工作台.command」，页顶会显示「现场试用库」 | 在「现场试用」内双击「停止试用工作台」或「试用库自检」 |

试用库首次打开会载入随包样例，重开可继续上次演练。关闭浏览器后服务仍会运行。 [打开本机试用库](http://127.0.0.1:8277/)

在分科卷校订好题目后，展开「班级印发与补印」登记班级。学生用卷和教师留存文件分别下载，每页都有印发号。凭纸面编号可从卷档取回当时的两份原文件。 [操作与样例](docs/school-papers.md)

采购方可以从页面底部打开「试用验收」，运行固定样例、记录实际用时和问题，导出 JSON 或打印。下一位评估者可导入上轮记录，重新核验并对照两轮意见。 [试用验收](http://127.0.0.1:8277/static/pilot.html) · [复验实拍](docs/pilot-comparison.png)

## 按学段出模拟卷

打开首页，选择「小学」「初中」或「高中」，再进入年级和学科。生成前可查看学习主题、题组、分值和建议用时；生成后可切换学生卷、教师卷，打印 A4 或下载 Word。纸笔卷提供作答区与阅卷栏，低年级及实践课程提供活动任务和教师观察依据。

要改题时可在卷面点「校订此卷」，逐题调整题干、选项、参考答案和评分依据，再另存为下一版。教师可从卷本记录找回已打印的旧卷。

[分科命题说明与三套可打印样卷](docs/school-papers.md) · [本机进入学段目录](http://127.0.0.1:8177/#school)

## 启动

需要 Python 3.9 或更新版本。以 Python 3.12 验证。HTML、CSS 和 JavaScript 由同一服务提供，无需前端构建。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python main.py --port 8177
```

打开 <http://127.0.0.1:8177>。工作台自动准备原创算法教材和四道示例题。SQLite 默认写入 `runtime/studio.sqlite3`。可以用 `--db /path/to/workspace.sqlite3` 指定独立题库。停止服务后备份该文件即可保留资料、题目及审校记录。本地模式启动不需要账号、模型服务或联网，PDF 导入需要已安装的 `pypdf`。

右上角「查找功能」支持中文任务词、方向键和回车。用 ⌘K 或 Ctrl+K 打开，Esc 关闭。 [备选答案点选实录](docs/rescore-choice.mp4) · [复验脚本](tools/verify_exam_rescoring.py)

[导航与对象定位](docs/navigation.md) · [首页实拍](docs/navigation-home.png) · [章节页面](docs/navigation-material.png) · [按章出题](docs/navigation-compose.png) · [手机原文展开](docs/navigation-mobile.png)

## 教师操作

1. 在首页的「按自己的教材出题」区域点「选择章节出题」使用已有教材，或从「管理教材」进入书架，点「导入资料」选择可复制文本的 PDF、DOCX、TXT 或 Markdown。单文件不超过 12 MB，PDF 不超过 200 页。图像型扫描 PDF 先提取文字。教材正文和定位信息保存在本地题库。
2. 打开教材，选择章节，展开知识点可以核对原文。点「用本章出题」，通常只需填写题量。需要跨章时展开「调整出题范围」。题型、难度和逐知识点题量在高级设置中，单次最多 50 道。
3. 生成后直接看到本批学生卷，切到教师卷可核对答案、解析和教材出处。点「审校本批题目」进入批次记录。在教材或章节的「最近出题记录」可以再次打开同一批次。查看问题、解答、原句及位置。可编辑题干、选项、答案、解析和引用。检测到相似题时，可以修改后再审校，或确认保留。引用需仍能在原文定位。
4. 送审、确认入库或废弃。编辑已入库题先退回草稿。所有更改都有版本和操作记录。
5. 在「已入库」切换筛选或检索，勾选要导出的题，选择是否包含答案和解析，下载三种格式之一。

内置原创教材包含三个章节、15 个知识点。选择挑战难度时可生成诊断场景及验证步骤。导入的新教材可在本机基于明确的原文句式出题。复杂上下文和开放答案仍由教师判断，可选模型模式也保留引用校验和人工审校。 [挑战题审校界面](docs/challenge.png)

[教材出题的实际卷面](docs/textbook-sheet.png) · [下载四题学生样卷 PDF](docs/textbook-sheet.pdf)

## 教材证据台

1. 导入自己的教材，或使用[数字档案质检实训.md](data/数字档案质检实训.md)。打开「教材证据台」，按章节及证据状态查阅原文。数值、单位、条件、结论和步骤可逐段定位。同一句重复出现时保留每处位置，并按共同依据计数。
2. 点击「用此依据配置 1 道题」可填好题型、难度、章节和知识点，继续调整后生成。常规本地策略优先生成可推导题，其余明确标为原文练习。严格策略精确匹配配额，证据不够时整批停止，不写入题库。
3. 打开生成的题。数值题逐条显示测试读数满足与否，点击来源可返回对应片段。教师改写后，旧选项推导失效，仍可沿新的文字引用回到原文。审校通过后可入库、组卷、冻结与讲评。

出题依据来自所选材料的明确句式。跨段含义、歧义和教学质量由教师复核。 [算法与验证](docs/evidence-upgrade.md)

## 教材换版与题库影响

打开具体教材，在「全书出题与教材维护」下点「教材换版」。导入旧版和新版后，可对旧材料现有题目生成影响报告。左侧选取题目，右侧比较原文与新版候选。颜色高亮数字、否定、单位或范围影响，冻结卷一栏记录生成报告时的原卷及其使用次数。

原位一致和迁移题在唯一原文及适用说明均吻合时，可以显式复制成新版待审草稿。内容修改、候选歧义和原文缺失进入人工复核，可从新版原文重新命题。历史试卷继续使用冻结快照。

「加载档案质检换版演练」会载入两份原创教材、六道演练题和一份已冻结的原版卷。也可自行上传[初版](data/数字档案质检实训.md)和[修订版](data/数字档案质检实训-修订版.md)。 [算法与验收](docs/material-revisions.md)

## 蓝图与组卷

1. 在侧栏打开「试卷与课堂」，点「新建蓝图」，填写名称、教材和限时。为每组设定题型、难度、章节、题数及分值，保存蓝图供之后使用。
2. 点击「核对配额」。系统只用已入库且仍能核验证据的题目。配额条显示各组实配数量和缺口，题源重叠会直接标在题组上。展开题组可查看匹配题目和出处。题库不足时，先审校草稿入库，或调整蓝图后再次预检。
3. 蓝图已保存且配额全部满足时点击「冻结试卷」。冻结前会复查预检是否过期。冻结后的试卷在档案中可选择历史版本。
4. 在卷档中切换考生卷或教师版，下载 Word 或 Markdown。考生文件通过独立模板排除答案、解析与引用。教师版保留题目来源、版本与参考答案。
5. 编辑当前题库后可生成新版本。既有版本仍可查看和下载，其题目内容依据冻结时的记录。

新建组卷蓝图和试卷使用现有 SQLite 文件，通过新建表升级。演示题库默认有一题已入库。多题组卷可先把原创教材的其他样题送审并入库。

### 策略组卷

在蓝图右侧打开「策略组卷」。先按本次用途选择均衡、覆盖、少用旧题或难度目标，必要时指定回避的冻结版本和个别题。点击「比较组卷结果」后可在同一题库查看配额基准与优化方案的覆盖、复用和目标偏差。若有缺口，会指出哪些题组共用的候选数量不够。

展开题组可查看实际选题及其教材位置、历史出现次数和难度估计来源，或直接排除该题并重新计算。冻结时会重新验证预检，选题、策略、证据和种子随卷档保存。已冻结的试卷可在教师版查看逐题入选依据。

参考给分率是选题启发式。低样本回退题库标签，客观题至少 8 份同题同版本提交才使用平滑估计。选题质量仍由教师结合课堂目标复核。 [实现、来源与验证](docs/optimizer-upgrade.md)

### 平行卷实验室

1. 先保存蓝图，从预检区进入「打开平行卷」。A/B 两卷共用每个题组的题数、分值、题型、章节和难度约束。
2. 设共用题上限。默认 0，跨卷隔离规范化题干。也可回避一份指定的旧卷版本，并调整目标给分率和选题偏好。
3. 点击「计算双卷方案」，看单独先做 A 再做 B 的基准，以及共同分配的结果。题组表分别显示两卷填充、参考给分率和候选数。每卷可展开查阅入选题和出处。
4. 两卷达到配额后可一次冻结。如题库或蓝图更改，需重做计算。可在卷对档案下载两份考生 Word，原始教师版及发起练习入口在各自卷档。先修订单卷会得到该卷的新版本，卷对记录固定指向同次冻结的 V1。

卷间给分率用于选题和复核。正式的等值测量需要独立作答样本、统计校准与教师评审。 [模型、局限与复验](docs/parallel-upgrade.md)

## 本地作答与讲评

1. 在冻结卷档点「用这个版本发起练习」，填匿名考生代号并生成本地作答链接。每个代号在同一版本只建立一条作答，其他版本独立。
2. 打开考生界面。在题目导航中切换会先保存当前答案。可用原链接续答，交卷后答案锁定。短答未作答按 0 分，已作答则进入人工批阅。单选、判断和多选采用与冻结参考答案完全一致才得满分的规则。
3. 返回工作台刷新队列，进入待批作答。通过并排对照考生原答、参考答案和教材依据，为简答给分并撰写考生评语。整卷计分完成后发布成绩。若要更正，可记录原因撤回、复评，再发布。考生在原链接中查看自己的分数与评语。
4. 切换到「题目诊断」查看已交卷本版本的逐题样本数、作答数、平均分、满分和客观题选项分布。未批简答不进入平均分分母，页面保留已计分样本数。

作答链接中的令牌在数据库中只保存散列，教师可换发使旧链接失效。教师工作台采用本地单工作区。跨设备分发时可把考生入口独立部署在校园 HTTPS 服务之后，教师工作台保留在本机。 [独立考生入口与部署方式](docs/learner-gateway.md)

## 计时考试场次

1. 在冻结卷档点「安排考试场次」，填写开考时间、关场时间、作答限时和考生代号。设定时间按浏览器显示的时区填写。
2. 创建后分别分享名册里的专属邀请。开考前考生可查看时间安排，开考后主动点击才开始计时并显示题目。个人截止取开始时间加限时与统一关场时间中较早者。
3. 刷新名册查看已开答、主动交卷、到时收卷和缺考。到时收卷保留截止前已保存的答案；有作答的简答继续进入人工批阅。点击「本场批阅与诊断」查看这一场的队列和逐题统计。
4. 关场并结清简答批阅后勾选考生、发布成绩。发布之后，考生可使用原链接查看自己的分数和评语。名册 CSV 便于教务归档，字段包含代号、场次状态、时间和分数。

[计时状态、事务边界与验证](docs/exam-sessions.md)

## 测验质量诊断

1. 从关场名册进入「测验质量诊断」。选定场次，核对提交、缺考、待评和完整评分卷数量。
2. 从题目表现散点或逐题表定位复核对象。图表展示平均得分率、题目与其余题总分的相关系数，并列出选项选择与冻结教材证据。
3. 保存当前诊断快照。补批简答后点击刷新，将当前结果与历史快照对照。汇总 CSV 不包含考生代号、邀请、逐人答案或评语。
4. 至少 10 份交卷时，可下载只含题号、样本量和统计值的 JSON。在 Nexent 中可把它交给测验诊断工具，教师核对诊断建议后决定是否修订题目。

用独立工作库体验合成班级。命令要求新路径，保留已有工作库。

```sh
python tools/demo_exam_quality.py --db runtime/quality-demo.sqlite3
python main.py --db runtime/quality-demo.sqlite3
```

浏览器打开 [测验质量诊断](http://127.0.0.1:8177/#diagnostics)，从「统计记录」切换当前结果与批阅前快照。 [指标定义、复核门槛与验证](docs/exam-quality.md)

## 答案键复核与分差试算

1. 从关场测验的「测验质量诊断」定位客观题，点「试算本题计分修订」，核对冻结题目、原答案键与教材原文。
2. 选计分口径，查看加分、减分、不变及已发布成绩受影响人数。完整评分卷另列原总分与备选总分，简答待批时仍可审阅客观题分差。
3. 填依据保存复核单。填写教师决定，可以采纳或不采纳。采纳生成独立教师校正版本，同题已有校正版本时需确认接替。考生界面继续显示原发布成绩。
4. 导出影响 CSV 或下载匿名智能体摘要，用于讨论复核证据和修订后的题库口径。
5. 在当前有效的已采纳校正版本点「下载逐席核对单」，按考生代号跟进本题分差。导出时会重新核验原分和发布状态；完整评分卷还附原总分与备选总分。

```sh
python tools/demo_exam_rescoring.py --db runtime/rescore-demo.sqlite3
python main.py --db runtime/rescore-demo.sqlite3
```

使用新路径建立演示库，然后打开 [答案键复核](http://127.0.0.1:8177/#rescoring)。样例有 34 份交卷、8 份已发布成绩及一份已采纳的校正 V1。 [计分规则、事务与复现](docs/exam-rescoring.md)

## 可选模型模式

```sh
export QUESTION_MODEL_URL='http://127.0.0.1:11434/v1'
export QUESTION_MODEL_NAME='你的实际模型标识'
# 只有服务要求认证时才配置 QUESTION_MODEL_KEY。
python main.py
```

服务调用兼容 OpenAI 的 `/chat/completions` JSON 结构输出。模型模式会把已选证据和题量计划发送到你配置的模型服务。全批题目需通过配额、题型结构和引用校验再写入。语义正确性和教学质量由教师复核。部署请保持本机监听。公开或多人使用需另外部署身份认证和权限。

Nexent 导入候选、MCP 服务、工具绑定位和知识库详见 [Nexent 集成说明](integrations/nexent/README.md)。比赛提交应使用在目标 Nexent 版本里实际绑定并验证后导出的配置。

## 交付附录

- [设计与提示词](docs/design-and-prompts.md)
- [自测报告](docs/evaluation.md)
- [蓝图组卷调研与技术取舍](docs/assessment-upgrade.md)
- [实施与视觉原则](DESIGN.md)
- [按章出题](docs/navigation-compose.png)、[本次草稿目录](docs/navigation-drafts.png)、[单题审校](docs/navigation-question.png)、[手机章节页](docs/navigation-mobile.png)
- [教材证据台](docs/evidence-desk.png)、[单题复算](docs/evidence-draft.png)、[保留原文阅读](docs/evidence-fallback.png)、[移动端条件高亮](docs/evidence-mobile.png)
- [教材换版对照](docs/revision-desk.png)、[原文迁移与草稿](docs/revision-relocated.png)、[新版题目草稿](docs/revision-draft.png)、[移动端否定变化](docs/revision-mobile.png)
- [蓝图编辑](docs/blueprint.png)、[题组配额核对](docs/coverage.png)、[可视化缺口](docs/shortage.png)、[试卷版本](docs/paper.png)、[移动端卷档](docs/assessment-mobile.png)
- [策略台作业界面](docs/optimizer-desk.png)、[约束缺口诊断](docs/optimizer-shortage.png)、[策略冻结快照](docs/optimizer-frozen.png)、[移动端策略比较](docs/optimizer-mobile.png)
- [平行卷对照](docs/parallel-desk.png)、[双卷缺额](docs/parallel-shortage.png)、[冻结双卷](docs/parallel-frozen.png)、[移动端双卷](docs/parallel-mobile.png)
- [本地作答与讲评实现](docs/practice-upgrade.md)
- [场次设置](docs/exam-desk.png)、[考生等待](docs/exam-waiting.png)、[计时作答](docs/exam-timer.png)、[关场名册](docs/exam-closed.png)、[移动端名册](docs/exam-mobile.png)
- [测验质量概览](docs/quality-desk.png)、[逐题测量与依据](docs/quality-item.png)、[移动端诊断](docs/quality-mobile.png)
- [答案键复核](docs/rescore-desk.png)、[分差试算](docs/rescore-impact.png)、[校正版本与决定](docs/rescore-audit.png)、[移动端复核](docs/rescore-mobile.png)
- [发起本地练习](docs/practice-create.png)、[考生作答](docs/practice-student.png)、[教师批阅](docs/practice-mark.png)、[逐题诊断](docs/practice-metrics.png)、[移动端成绩](docs/practice-mobile.png)
- [讲评移动端](docs/practice-metrics-mobile.png)和[新版配图说明](docs/visual-asset.md)
- [三分钟教材出题演示](docs/demo.mp4)和[字幕导览](docs/demo-transcript.md)

## 自测

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
python tools/verify_classroom_gateway.py
node --check static/studio.js
node --check static/assessment.js
node --check static/optimizer.js
node --check static/parallel.js
node --check static/evidence.js
node --check static/revisions.js
node --check static/practice.js
node --check static/exams.js
node --check static/quality.js
node --check static/rescore.js
node --check static/learner.js
```

`data/` 中的情境、案例和模拟题为教学样例，语文题引用的古诗文注明篇名与作者。代码采用 MIT 许可。

工作库可在应用运行中创建带校验的备份包，再恢复为独立 SQLite 文件。 [备份与恢复演练](docs/workspace-recovery.md)
