# 软件工程 · 校园二手交易系统

学号 241220107　姓名 黄毅

本仓库按实验保留校园二手交易系统的需求、设计、实现、测试和交付记录。实验五的 HTTP 服务与容器构建文件见下方运行说明。

## 目录

| 路径 | 内容 |
| --- | --- |
| `requirements.md` | 实验一交付物之一：19 条需求（v1.1，含实验二设计期的回改记录） |
| `chat.txt` | 实验一交付物之一：需求访谈记录 |
| `report.pdf` | 实验一交付物之一：需求分析报告 |
| `实验2_241220107_黄毅/` | 实验二交付物：`实验报告.pdf`、`UML/`（6 张图的 puml 与 png）、`UI界面/`（10 张界面图） |
| `实验3_241220107_黄毅/` | 实验三交付物：`实验报告.pdf`、`UML/`（类图、服务类图、两张时序图、状态图、组件图）、`code/`（22 个源文件 + 73 个测试 + 检查记录） |
| `实验4_241220107_黄毅/` | 软件分析、测试与修复报告，分析记录、测试及修复后的项目 |
| `实验5_241220107_黄毅/` | API 与 Docker 实验报告、离线构建目录 `code/`、自测脚本与结果 `selftest/` |
| `src/report4/`、`src/report5/` | 实验四、五报告源文件与插图 |
| `src/ui/` | 界面原型的 HTML/CSS 与导出脚本，界面图由此生成 |
| `src/report/` | 实验二报告的 LaTeX 源与插图，`实验报告.pdf` 由此编译 |
| `src/report3/` | 实验三报告的 LaTeX 源、listing 生成脚本与插图 |

## 各实验的版本

实验一的原始需求和访谈以 lab1-final 标签为准。根目录 requirements.md 包含实验二的回改，重打实验一提交包时请从标签提取两份文本。根目录 report.pdf 已勘正末页的标签提交号，原标签保持不变。

实验二保留设计阶段的图与界面，实验三目录保留实现阶段的修订图。实验三、四后续修正了同一时间戳下的排序。历史报告和运行日志对应当时的版本；实验四补充复测见实验四目录下的 test/retest.md。

## 代码在哪、怎么跑

### 实验五 · HTTP 服务

在仓库根目录执行以下命令。首次运行请在当前终端设置随机环境变量 `COURSE_BOOTSTRAP_TOKEN`。空库就绪时 `initialized` 为 false，创建管理员后变为 true。

```bash
cd 实验5_241220107_黄毅
python selftest/check_contract.py
docker build --network=none -t campustrade-api:lab5 code
docker run -d -p 127.0.0.1:18080:8080 -v lab5-data:/data -e COURSE_BOOTSTRAP_TOKEN campustrade-api:lab5
curl http://127.0.0.1:18080/v1/ready
```

本地自测使用 Python 3.12 和临时数据库。离线构建前需备好 `python:3.12-slim` 及 Linux 容器环境。课程评测器解压后，执行 `python selftest/run_offline_judge_container.py <含 lab5.py 的目录>`，脚本用独立卷测试并清理本次创建的容器和卷。

在 `code/` 下使用 CLI 时，将 `DATA_DIR` 指向本地服务的数据目录，并把登录返回的令牌设为 `ACCESS_TOKEN`。查询需要登录，新增需要管理员身份。提交 ZIP 仅收录 `实验报告.pdf` 和 `code/`。

### 实验三 · 命令行演示

实验三的实现在 `实验3_241220107_黄毅/code/`，Python 3.10+，只用标准库：

```bash
cd 实验3_241220107_黄毅/code
python run.py --demo      # 端到端演示（内存库，11 节场景）
python run.py --seed      # 铺演示数据后进入命令行界面
python -m compileall -q campustrade run.py tests
python -m pylint campustrade run.py tests   # 10.00/10
python -m pytest -q                         # 73 passed
```

演示账号密码均为 `Campus#2026`：管理员 `900000001`，普通用户 `241220101`（卖家）、
`241220102`、`241220103`（买家）。细节见 `实验3_241220107_黄毅/code/README.md`。

## 重新生成

实验五报告在 `src/report5/` 下连续执行两次 `xelatex main.tex`。编译前应确保 `dockerfile.txt` 与实验五的 `code/Dockerfile` 一致。

界面图（需要本机 Chrome，输出到 `src/ui/png/`）：

```bash
cd src/ui
python build_ui.py     # 生成 12 个界面 HTML（报告取其中 10 个）
python shot.py         # 无头浏览器 2 倍图导出 PNG
```

实验二报告 PDF（需要 TeX Live 与 ctex）：

```bash
cd src/report
xelatex main.tex && xelatex main.tex
```

实验三报告 PDF：先由真实运行输出生成 listing，再编译。

```bash
cd src/report3
python make_listings.py     # 从 code/docs/*.txt 生成 listings/*.tex
xelatex main.tex && xelatex main.tex
```

UML 图由 PlantUML 渲染，源码在各实验目录的 `UML/*.puml`：

```bash
java -jar plantuml.jar -charset UTF-8 -tpng *.puml
```

## 提交约定

提交按“一类产物一次提交”拆分，提交说明标注该次改动属于 **AI 生成** 还是 **人工修改**，
人工修改的部分写明改了什么、为什么改。这样回看历史时可以先看人工修改的 diff（含判断），
AI 生成的部分只看是否被完整改写；需要回退时也只需撤掉某一次。

实验二的提交顺序：

1. `实验二 UML`：六图的 puml 与渲染图（AI 生成初稿 + 人工修订 7 处）
2. `实验二 UI`：10 个界面稿与原型源文件（AI 出版式，人工改布局与控件）
3. `回改实验一`：REQ-017 驳回后状态、REQ-001 幂等键、REQ-009 模块归属
4. `实验二 报告`：报告 LaTeX 源与 PDF

第 3 条是实验二设计期的真实回改：画状态图时发现 REQ-017“审核驳回后商品回到草稿”会让已被预约的
已发布商品退回草稿，与同一条“修改审核期间买家仍可预约”冲突。先改需求、再改图，两次改动分属
两个提交，diff 可以互相对照。详细理由见 `requirements.md` 文末的“实验二设计期的回改记录”。

实验三的提交顺序：

1. `实验三 代码`：五层实现与 73 个测试（AI 生成初稿 + 人工修订，含三处真实缺陷修复）
2. `实验三 代码留档`：pylint 前后对比、测试与演示输出、代码规模、十轮提示词记录
3. `实验三 UML`：按实现修订的类图、新增服务类图与两张时序图
4. `实验三 报告`：报告 LaTeX 源与 PDF

实验三实现期对实验二设计有三处修订（实体方法上移到服务层、`ItemRevision` 增加 `categoryId`、
新增 `ServiceBase`/`Store`/`Table`），理由见实验三报告 2.3 与 7.1 节。
