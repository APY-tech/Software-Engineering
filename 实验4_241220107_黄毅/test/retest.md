# 实验四补充复测

Windows，Python 3.12.14，pytest 9.2.0，Hypothesis 6.170.33，coverage.py 7.18.0。
本次在本地运行。原始 CI、分析输出及修复前后的记录保留在相应子目录。

| 工作目录 | 命令 | 结果 |
| --- | --- | --- |
| project | python -m pylint campustrade run.py | 10.00/10 |
| project | python -m pytest -q | 73 通过 |
| 实验四根目录 | python -m pytest -q test | 36 通过，其中单元 22、集成 7、模糊及回归 7 |
| 实验四根目录 | python -m coverage run -m pytest -q test/unit | 22 通过 |
| 实验四根目录 | python -m coverage json | 三个查询函数共 26/26 条可执行语句 |

统计取自 coverage JSON 的 functions 字段，不含函数定义行。仅运行查询测试时，item.py 全文件覆盖 140/241 行。

- 同一时间戳下，原日志查询首条为 LOGIN，商品顺序为 1、2、3、6。增加编号倒序后，首条为 RESERVE，商品顺序为 6、3、2、1。
- 随机查询在有草稿、已下架及已发布商品的货架上比对实际列表与预期集合。价格下限高于上限应抛出 ValidationError。
- 模拟快照中前表为空、后表结构损坏，校验加载失败后内存中的用户表不变。范围限于表清单、行结构、计数器、主键及反序列化，不涵盖所有业务字段约束。
