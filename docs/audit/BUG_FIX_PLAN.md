# 缺陷修复计划

基线 `e3cd45e`。本计划供后续独立修复任务使用。按编号在[审计报告](BUG_AUDIT_REPORT.md)查找根因、行号和实测结果。每个任务应先用最小合成输入在现状上得到失败的目标断言；审计探针断言的是旧行为，不能用“探针仍全绿”验收修复。

## 依赖、批次和优先级

| 批次 | 工作项 | 可以并行 | 必须排序的部分 |
|---|---|---|---|
| A　测试边界 | P1 BUG-009，P2 BUG-010 | 子进程 fixture 与浮点容差在不同文件，可同时准备 | 先确定能安全执行的测试集合，再让后续任务或 CI 使用；放开真实核测试需具体实现的权利依据 |
| B　输入与缓存正确性 | P1 BUG-001、002、003、004 | Manual 分支、数据刷新分支、缓存归档分支可独立；001 与 002 由同一任务顺序处理 | 先确定驱动值维度，再冻结快照并求缓存键；先确定旧记录读取与迁移策略，再改 NPZ 发布及备份 |
| C　参数级科学证据 | P2 BUG-005、006、007、014 | UTC 解析与 JB 手工校验可分别开发；质量策略可先做纯函数回归 | 005 与 003 共用数据库来源，先合入时效证据再拆分来源；006 接收新的质量证据并统一警告与拒绝；014 接续 002 的多分量规则 |
| D　显示、入口与诊断 | P2 BUG-008、011、013，P3 BUG-012 | 地图、日志、CLI、历史选择互不依赖，可并行 | GUI 综合回归和两工作区日志验证放在各自修改之后 |
| E　集成复验 | 下表所有任务 | 独立临时根可并行；对同一恢复副本的操作按顺序执行 | 最后从不同工作区打开历史并回读完整导出，核对差异方向及来源。准确登记哪些证据来自 mock 或历史参考 |

## 每个任务的修复目标与验收

下列实现路径相对于 `src/thermodensity/`；测试路径相对于仓库根。复杂度为相对改动范围。

| ID / 复杂度 | 涉及文件、实施要点 | 验收标准与回归落点 |
|---|---|---|
| 009 / Medium | `tests/integration/test_workspace_processes.py` 的子进程自行注入确定性适配器；统一真实核用例的识别方式。在 `docs/BUILD_LOG.md` 补记原筛选范围，在 `docs/USER_GUIDE.md` 对齐当前研究使用状态 | 五个并发/恢复实例仍核对争用、退出码、提交边界和校验。为父子进程放置禁止原生调用的哨兵，普通测试作业调用数为 0；收集清单须能说明每个真实后端用例的归属 |
| 010 / Low | `tests/integration/test_global_grid.py` 明确写出绝对和相对容差，核查其他密度断言使用的具体断言库 | `1.5e-12` 对 `2e-12 kg/m³` 必须失败，参考值乘 `1+5e-7` 应通过。真实后端数值核验在允许的环境运行，维持现有相对容差 |
| 001 / Medium | `models/drivers/manual.py`、`services/simulation_service.py`、`compute/cache.py`。在规定的请求快照边界复制调用者持有的 NumPy 数据，锁定校验、键、内核及记录使用的实际数组 | 扩展 `tests/integration/test_grid_tasks.py`，在 checking_cache 及块间改动原数组。每次命中结果须等于同输入独立冷算；检查 DuckDB 实际值、数值哈希和导出。旧键可能已有错误关联，须验证新计算不会错误复用旧键 |
| 002 / Low | `models/drivers/manual.py`、`models/nrlmsis21.py`。对声明 width>1 的要求区分采样轴和物理分量轴 | 在 `tests/unit/test_model_contract.py` 中拒绝标量、长度 1 和错误尾轴；六个相同值、六个不同值及二维批量可用。spy 核对 7 列次序和 storm 开关；已有 daily 模式回归通过 |
| 003 / Medium | `models/drivers/database.py`、`data/synchronization.py`、驱动来源/运行记录及 GUI 告警。区分网络作业状态与所需样本最终覆盖状态 | 扩展 `tests/integration/test_nrlmsis_drivers.py` 的纯驱动路径。已有近期旧值时注入 503 和空 200 默认阻止或按明确策略有提示地继续；允许使用旧值时历史和导出须含区间、刷新错误或未刷新原因、最后成功时刻。覆盖成功刷新、部分刷新及离线读取 |
| 004 / High | `compute/cache.py`、`services/{simulation_service,history_service,backup_service}.py`、`data/repositories/model_runs.py`、`data/database/backup.py`。为计算查找键、文件字节和运行所有者设计独立身份；若需 schema 变更则使用前进迁移 | 扩展 `tests/integration/{test_grid_tasks,test_backup,test_workspace_processes}.py`。健康旧版根可原样打开；新文件不覆盖旧记录的制品；重算后新运行可备份并在异路径恢复。若历史原件已丢失，必须明确记录缺失、允许新成果有可用的恢复路径，不得将新文件冒充旧字节。覆盖进程在发布和登记之间退出 |
| 005 / Medium | `models/drivers/{database,nrlmsis_database}.py`。为组内 UTC 与 revision_id 建立成对筛选，日通量使用上一日集合，中心均值使用完整窗口 | `tests/integration/test_nrlmsis_drivers.py` 中请求前日 definitive、另一日 provisional，前日参数不带临时告警，均值保留。检查单时次 1/81、重叠批量、文件哈希及导出中的来源时间和修订数量 |
| 006 / Low | `models/drivers/resolver.py`、`models/base.py`、`core/schemas.py`。为 predicted/unknown/filled 等语义建立校验和显示共用的解释，定义冲突输入的拒绝方式 | `tests/unit/test_model_contract.py` 覆盖仅 flag、仅专用状态、两者一致、两者冲突。禁止预报时不能一边放行、一边显示“预报”；允许时须保留原证据和告警 |
| 007 / Low | `data/types.py`、`core/schemas.py`、`models/nrlmsis21.py`。在交给 datetime 前检查精度，并保留已有偏移转换 | `tests/unit/{test_data_quality,test_model_contract}.py` 验证 100 ns 和 1 µs；字符串和等价 NumPy 输入行为一致。可精确表达的额外零位通过；NRL 整秒约束在进内核前生效 |
| 014 / Low | `models/jb2008.py`、`models/drivers/jb2008.py`。对手工最终 dTc 施加既定整数 K 契约，错误信息提示输入者检查源小时 | `tests/unit/test_jb2008_drivers.py` 加上 Manual 入口。10、10.0 可用，10.5 不可用；非整点两源小时 10 和 15 K 得到 13 K；跨年、缺小时和原始标签均需核验 |
| 008 / Low | `visualization/density_map.py`、`gui/widgets/maps.py`、`services/export_service.py`。将损坏底图的恢复限定在地图资源读取步骤，保留文件/reader 诊断 | `tests/gui/test_grid_workflow.py` 和合成导出检查覆盖无文件、损坏及可读后备底图。所有底图损坏时仍可取点、展示经纬网并导出 PNG/NetCDF；摘要可辨别底图降级 |
| 011 / Medium | `core/logging.py`、`services/{model_service,simulation_service,desktop_workspace}.py`。按工作区操作选择 handlers，关闭根时释放资源 | `tests/unit/test_logging.py` 和双服务集成。A/B 交错及并发时，各根只出现自身运行 ID；B 初始化失败后 A 仍可记录；重复打开、关闭不泄漏文件句柄 |
| 013 / Low | `app/data_cli.py`、`services/desktop_data.py`。共享产品注册，明确 SET 两类产品的整快照与写库窗口 | `tests/integration/test_data_service.py`：两类 SET 失败任务可经 CLI 重试，mock 收到正确目标且只入库请求段，保留先前失败记录；offline 零网络，显式重试以外不触发下载 |
| 012 / Low | `gui/pages/history.py`、`gui/main_window.py`。先校验任务身份和记录数量，再确定双模型排序 | `tests/gui/test_grid_workflow.py` 覆盖 None/None、None/有效时标、单旧行、同任务两条新行；无未捕获异常，正常比较方向保持原任务顺序 |

## 高风险修改与完成条件

1. **已生成的结果。** BUG-001 的旧 NPZ 可能有匹配的字节哈希却对应错误输入。文件哈希只证明内容一致。疑似受影响的 API 使用场景应在新根按记录输入冷算比对，保留原始运行、驱动、NPZ 和结论来源。现有证据不能识别所有旧运行是否受影响。
2. **恢复与迁移。** BUG-004 先在含多代成功行、缓存命中行及缺失文件的合成数据库演练；不修改用户原库、重写原 SHA 或降低备份完整性要求。分别验证可完整还原的制品与确已不可恢复的历史。输出备份的可恢复范围必须明确。
3. **验收门槛。** 科学驱动修复须有解析器断言和模型接口 spy，CLI/GUI 修复须经日常入口，并回读实际文件。保留独立 Fortran、Orekit 参考来源和容差。D.7 仍需要具体后端的使用依据、独立回归和实际同网格验收。
4. **交付。** 每批以[覆盖清单](AUDIT_COVERAGE.md)中的可执行集合为基线，加本批回归、Ruff、mypy、构建和 diff 校验，记录通过、失败和未执行的数量。审计探针作为旧版本的复现资料保留，修复后采用预期新行为的回归断言。
