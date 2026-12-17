# ThermoDensity Studio 代理指引

ThermoDensity Studio 是本地优先的热层中性大气质量密度模拟与可视化桌面软件。
优先级依次为科学计算正确性、数据可追溯性、稳定性、可维护性、界面美观。
本文件的全局规则适用于所有任务。技术工作按下表查阅相关条款。

## 全局红线

- 真实观测、数值参考和合成 fixture 必须标明来源与用途，禁止用模拟数据冒充观测。
- 禁止将未经验证的模型或占位适配器标记为正式可用。接入前核查模型代码、
  驱动、输出、独立基准与许可。许可和使用场景不明确时，仅限接口设计和 mock，
  本地测试须符合已核实条款。禁止未经核验即采纳模型源码或宣称可业务部署。
- 禁止把模型驱动写死在业务代码中。验证单位、UTC、坐标、适用高度、驱动模式
  及质量。禁止静默外推、静默混用模式，禁止静默以零、前值或插值填补缺测。
- Dst 与 SYM-H、日 Ap 与 3 小时 ap 分别处理。历史太阳风和 IMF 观测只有在
  模型确实使用时才能列为直接驱动。记录实际值、时标、来源、版本和质量。
- 保持数据库、下载、模型计算、绘图和界面层分层。控制台的 HTTP 接口只经 Service
  操作，禁止直接读表、直接调用模型内核，禁止在请求线程或页面里执行长时间网络及
  全球网格计算；耗时操作放进 `Job` 线程并保留取消令牌。
- 自动化测试只使用离线 fixture 或 mock。实时数据源只用于手动 smoke test。
  禁止为获得通过而移除、跳过失败测试或降低验收标准。
- 保全用户已有修改、配置、原始数据、数据库、历史缓存、导出及归档。
  使用隔离数据根进行试验。未经明确授权，禁止覆盖用户数据、批量下载历史数据、
  清理用户文件、执行 `git reset --hard` 或强制推送。
- 禁止提交密钥、个人路径、`.env`、数据库、缓存、原始数据和大体积模拟结果。
  未获用户明确授权，禁止 `git push` 或发布。正式标签须满足
  [正式发布门槛](docs/ACCEPTANCE.md#正式发布门槛)。

## 开始任务

1. 确认当前目录、操作系统、Python、Git、可用磁盘及现有代码。已有仓库先用
   `git status`、`git branch --show-current`、`git log -5 --oneline` 检查。
   新项目目录若还未初始化 Git，则先初始化。
2. 识别已有修改的归属并保护其内容。工作区干净且无指定分支时，为独立任务创建
   功能或修复分支，保持主分支可运行。分支主题应能辨识数据、模型、界面或缺陷修复等任务。
3. 读取与任务有关的文档小节，列出文件计划、验收条件及最小可验证增量。
   遇到阻塞任务的关键歧义时询问。可按规范默认值推进，记录有关假设。
4. 未核实的许可、数据接口和模型输入列入 [未决问题](docs/OPEN_ISSUES.md)。
   默认沿用既定方案，确有技术障碍且须替换时，在 [决策](docs/DECISIONS.md)
   记录原因、影响及迁移成本。

## 实施与验证

1. 按需求、计划、实现、测试、审查、提交和验收的 Harness 流程完成每个任务。
   先确定接口与测试，再实现最小功能，每次增量均须能运行和验证。
2. 运行相关单元、集成和质量检查。人工核对科学逻辑、单位、UTC、坐标与来源。
   测试分层和验收依据见 [测试策略](docs/ACCEPTANCE.md#测试策略)，
   命令从 [README](README.md#测试与构建) 进入。
3. 检查异常处理、日志、文档与 Git diff，形成一笔范围明确的 Conventional Commit。
   所有这些条件及测试通过须同时满足，才能交付对应需求。

## TMD 随机采样回归

- 随机采样次数 K 始终表示每个时空点的独立 Dropout 实验数。内存批量单独管理和记录，分批不得减少实验或重复播种。
- 七个 Dropout 层均须验证成员掩码独立性。沿轨每名成员在同一任务内固定掩码，使用成员均值计算阻力，保存总体标准差。
- 修改模型、推理方式、批处理逻辑或运行后端后，按[随机性验证](docs/MODEL_VALIDATION.md#tmd-输出与随机性)重验随机性、统计量与固定种子同条件重放。离线单元测试和获授权的真实权重验收分别记录。

## 按任务查阅

| 任务 | 先读文档及小节 | 验证入口 |
| --- | --- | --- |
| 模型与驱动 | [统一模型接口](docs/ARCHITECTURE.md#统一模型接口与注册表)、[模式与解析](docs/ARCHITECTURE.md#驱动模式与解析)、[JB2008 时标与 dTc](docs/MODEL_VALIDATION.md#jb2008-驱动)、[NRLMSIS 驱动](docs/MODEL_VALIDATION.md#nrlmsis-21-驱动) 或 [DTM 验证](docs/MODEL_VALIDATION.md#dtm-验证) | [驱动模式测试](docs/ACCEPTANCE.md#驱动模式测试)、[模型回归](docs/ACCEPTANCE.md#模型回归测试) |
| 数据同步与数据库 | [产品与字段](docs/DATA_DICTIONARY.md#产品采样与来源)、[历史同步](docs/DATA_DICTIONARY.md#历史同步与覆盖)、[DuckDB 结构](docs/DATA_DICTIONARY.md#duckdb-结构) | [单元及集成测试](docs/ACCEPTANCE.md#单元测试)、[数据库迁移测试](tests/integration/test_database.py) |
| 界面、网格、比较与导出 | 按需读[全球网格](docs/REQUIREMENTS.md#全球网格)、[浏览器页面](docs/REQUIREMENTS.md#浏览器页面)、[多模型比较公式](docs/REQUIREMENTS.md#多模型比较)、[地图](docs/REQUIREMENTS.md#地图)或[科学文件](docs/DATA_DICTIONARY.md#全球网格与科学文件) | [界面测试](docs/ACCEPTANCE.md#界面测试)、[网格与导出证据](docs/ACCEPTANCE.md#phase-3-全球网格与导出) |
| 测试与发布 | [测试策略](docs/ACCEPTANCE.md#测试策略)、[MVP 清单](docs/ACCEPTANCE.md#mvp-验收清单)、[正式标签条件](docs/ACCEPTANCE.md#正式发布门槛)、[发布权利](docs/RELEASE_RIGHTS.md#权利与分发要求) | [检查命令](README.md#测试与构建)、[实测证据](docs/ACCEPTANCE.md#实测证据) |
| 纯文档 | 下方维护约定、[README 文档入口](README.md#文档)及受影响主题 | 检查相对链接、标题锚点、文字引用、`git diff --check`，记录适用的离线质量检查 |

## 完成与汇报

- 更新 [构建日志](docs/BUILD_LOG.md)，复核 [未决问题](docs/OPEN_ISSUES.md) 并更新有变化的事项，
  必要时更新 [CHANGELOG](CHANGELOG.md)。
- 每个独立任务和阶段结束时报告完成的功能、主要文件、测试命令及通过/失败数、
  未决问题和风险、Git 分支和提交哈希，以及下一阶段建议。
- 状态必须有证据。引用既有验收时注明历史来源，将本次实测记录在当期日志。

## 文档维护

一个主题由一处定义规范。产品范围归 [需求](docs/REQUIREMENTS.md)，模块契约归
[架构](docs/ARCHITECTURE.md)，数据和文件字段归 [数据字典](docs/DATA_DICTIONARY.md)，
实际模型驱动与容差归 [模型验证](docs/MODEL_VALIDATION.md)，许可归
[发布权利](docs/RELEASE_RIGHTS.md)，测试、验收和证据归 [验收](docs/ACCEPTANCE.md)。
其他文档通过链接引用。修改规范时核对代码、测试及相关引用，记录变更依据。
实际使用官方资料时记录访问日期、版本和许可。

若需求、实现或证据出现冲突，保留原需求与现状，标记差异并按需登记未决问题。
已完成的阶段和旧章节号仅作历史查阅，入口见 [历史证据](docs/ACCEPTANCE.md#历史证据)。
