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

实验二保留设计阶段的图与界面，实验三目录保留实现阶段的修订图。实验三、四后续修正了同一时间戳下的排序。原始运行日志对应当时的版本；实验四补充复测见实验四目录下的 test/retest.md。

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

## 版本记录

实验二调整了三个需求。修改审核被驳回时保留已发布内容，预约请求增加幂等键，分类管理归入商品模块。修改依据见 requirements.md 末尾。设计图、界面原型和辅助工具使用记录保留在实验二目录和报告中。

实验三将跨实体操作移至服务层，增加待审分类字段，并用 Store 和 Table 统一管理数据。代码生成记录见实验三 code/docs/prompts.md。实验三报告保留原版本，后续代码规模与复测结果分别见 loc_stats.txt 和 pytest_retest.txt。
