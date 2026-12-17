# 5.1.2 整改最终验收与合并评估

2026-12-17 · 主分支 `04e91c4`，上次产品候选 `f3f3c15`，复核记录 `edcb626`，补修分支 `fix/grid-and-settings-integrity`。依据[首轮登记及关闭条件](AUDIT_5_1_2.md#问题与关闭条件)、分阶段计划 A 至 E 和[合并检查](ACCEPTANCE.md#离线提交与合并检查)复验。

**两个合并阻断项均已关闭。** 首轮 27 项中 26 项通过，CO-05 在约定的本地官方原版范围内限定通过。以完整检查通过的干净提交和未变化的主分支为准，建议快进合并。正式发布仍须另验。

| 优先级 | 原登记 | 通过 | 限定通过 | 仍需整改 |
| --- | ---: | ---: | ---: | ---: |
| P0 | 5 | 5 | 0 | 0 |
| P1 | 11 | 11 | 0 | 0 |
| P2 | 9 | 8 | 1 | 0 |
| P3 | 2 | 2 | 0 | 0 |
| 合计 | 27 | 26 | 1 | 0 |

ST-06 与 UI-01 同源。ST-04 随 P1 首次实施，仍按原登记 P2 计数。上次复核发现的两个扩展场景均在 `04e91c4` 与 `f3f3c15` 复现，沿用原编号。原报告与失败证据保留在 `audit/final-5.1.2-20261217/`，本次完整结果、截图、脚本与提交号见本机 `audit/retest-5.1.2-20261217/`。

## 合并阻断项复验

### UI-03　全球网格跨页串组

**P1，已关闭。** B 页先生成 2025-01-01 03 时 UTC 的 5° 网格。A 页生成 2 日 09 时的网格。延迟向 A 交付真实完成回执，在此期间让 B 切回 1 日结果。修复前 A 的输入仍为 2 日，图面和 ZIP 却显示 1 日的结果。新增浏览器回归在旧实现上首先因地图组号不符而失败。

- [完成回调](../src/thermodensity/web/static/app.js)按任务回执和结果库逐项核对工作区、组、类型及运行顺序。[选组服务](../src/thermodensity/web/state.py)与[完整下载](../src/thermodensity/web/static/result-controls.js)校验显式来源。保留只传组号的旧选组请求。
- [双页回归](../tests/js/helpers/grid-integrity.cjs)实测新建、历史打开、互换角色后的重跑。另一页先选组，完成回调不覆盖其选择。两页的结果组、图面、点查询与 ZIP 均对应各自源运行。独立复现中，交错与正常两包各 2,664 个格点的坐标、UTC 和合成密度均通过核对。
- [页面负例](../tests/js/density-results.cjs)和[服务负例](../tests/web/test_library.py)覆盖回执缺号、工作区变化、运行缺项或乱序、结果淘汰与删除。失效时明确拒绝，不自动切到邻组。

### ST-04　异常设置改变偏好

**P2，已关闭。** 在临时工作区停用 GFZ 和按需同步后，旧实现把 `{"source":"gfz","enabeld":false}` 当作开启。空值或对象标识会被转成字符串，混合提交还会部分生效。新增 19 组非法请求在旧实现上均未通过拒绝断言。

- [设置入口](../src/thermodensity/web/state.py)按[工作区契约](ARCHITECTURE.md#控制台任务与工作区)校验字段、组合、标识和类型。仓库内现有开关调用均提供布尔值。外部脚本若曾省略 `enabled`，须改为显式提交。单独提交 `auto_sync` 或 `parameter_order` 仍有效。
- [回归测试](../tests/web/test_workspace_transition.py)中 23 组非法请求全部返回 400，内存、文件字节及重新加载的偏好均不变。合法批量开关双向保存，保留旧模型条目。磁盘写满仍回滚。[停用来源](../tests/web/test_source_policy.py)覆盖缺测、重跑和切换工作区，未访问真实数据源。

## 逐项核对

下表列出修复位置对应的测试入口和判定要点。历史独立数值、旧实机及长跑对照均按原记录限定适用范围。最新完整离线结果与扩展负例分开记录。

### A　结果与数值保全

实施提交 `759da66`，见[五项 P0](BUILD_LOG.md#2026-12-17-五项-p0-整改)。

| 编号 | 结论 | 复核要点 |
| --- | --- | --- |
| SCI-03 | 通过 | [TMD 配对](../tests/integration/test_tmd_perturbation.py)核对实际批量、随机条件、版本及拒绝条件。沿用 P0 真实权重三档压力与跨进程 24 对各 360 点的零差证据，本轮只测替身 |
| SCI-01 | 通过 | [密度与轨道](../tests/orbit/test_environment_drivers.py)共享整数微秒舍入。独立十进制计算 824,362 组，旧式偏差 224 组，现式为零 |
| UI-01 | 通过 | [双页扰动](../tests/web/test_perturbation_selection.py)绑定组和源运行，3 点与 5 点重开一致，另一组数组不变 |
| ST-07 | 通过 | [写入及崩溃恢复](../tests/integration/test_perturbation_integrity.py)核对不可变数组、原子清单、新旧版本和备份副本 |
| CO-03 | 通过 | [同秒和并发导出](../tests/web/test_browse_publication.py)核对独立 CSV、拒绝重名和已存内容 |

### B　读取与工作区

实施提交 `54caaf4`，测试补充 `8de7c22`，见[十一项 P1](BUILD_LOG.md#2026-12-17-十一项-p1-整改)。

| 编号 | 结论 | 复核要点 |
| --- | --- | --- |
| UI-02 | 通过 | [环境查询](../tests/web/test_download_identity.py)跨参数、时窗、查询过期和切根。实测表格、CSV 与 ZIP 均为同组 8 条 Kp |
| UI-03 | 通过 | [网格双页交错](../tests/js/helpers/grid-integrity.cjs)、[时序与剖面](../tests/js/studio-interface.cjs)、[过期选择](../tests/web/test_library.py)核对工作区、组、源运行、地图、取样及实际下载 |
| ST-01 | 通过 | [切换回滚](../tests/web/test_workspace_transition.py)检查只读、写满、打开和恢复失败后的服务、页面、偏好与重读 |
| ST-05 | 通过 | [切换与迟到响应](../tests/js/helpers/workspace-integrity.cjs)核对切根后的历史和重试，过期请求被拒绝 |
| ST-08 | 通过 | [中断](../tests/integration/test_workspace_processes.py)及[恢复](../tests/integration/test_export_recovery.py)覆盖单双层和迁移路径，核对实读和再次备份 |
| SCI-05 | 通过 | [轨道清单](../tests/orbit/test_manifest_integrity.py)拒绝缺项、空表、错摘要和未知版本，完整旧档仍可回读 |

### C　输入与导出

与 B 同批实施，包含 ST-04 的原始反例。

| 编号 | 结论 | 复核要点 |
| --- | --- | --- |
| SCI-02 | 通过 | [四类输出及预览](../tests/web/test_simulation_inputs.py)在建任务前拒绝非零亚微秒，保留合法时差和零尾数 |
| SCI-04 | 通过 | [两向手工剖面](../tests/web/test_simulation_inputs.py)保留逐位置值、向量和历史，检查中位数和范围 |
| CO-01 | 通过 | [模拟请求](../tests/web/test_simulation_inputs.py)拒绝未知输出、浮点分辨率和错误开关，无计算或手工文件写入 |
| CO-02 | 通过 | [来源策略](../tests/web/test_source_policy.py)覆盖 Database 新建、重跑、切根和缺测。停用来源不触发在线调用，异常设置由 ST-04 拦截 |
| WEB-01 | 通过 | [地图导出](../tests/js/helpers/workspace-integrity.cjs)核对未应用、应用失败、乱序时的可见帧与导出，另核对 P1 的像素与摘要 |
| ST-04 | 通过 | [设置及回滚](../tests/web/test_workspace_transition.py)核对 23 组非法请求、合法批量更新、偏好重读和磁盘故障 |

### D　任务、显示与资源

实施提交 `8b09615`，见[八项 P2](BUILD_LOG.md#2026-12-17-八项-p2-整改)。

| 编号 | 结论 | 复核要点 |
| --- | --- | --- |
| ST-02 | 通过 | [取消与发布](../tests/web/test_history_cancel.py)覆盖单条和整组、读取前后与提交边界，另在历史副本中重验 |
| ST-03 | 通过 | [退出反馈](../tests/js/helpers/shutdown-feedback.cjs)区分已确认、仍在线和状态未知。P2 另有真实本地实例记录 |
| CO-04 | 通过 | [子进程退出及慢启动](../tests/web/test_runtime_failures.py)保留原等待能力，P2 指定端口占用实测约 1.05 秒返回 |
| UI-04 | 通过 | [覆盖边界](../tests/web/test_source_coverage_window.py)按各产品周期计算。合成 Kp/ap 的查询实际提交至次日零时 |
| UI-05 | 通过 | [窄窗 UTC](../tests/js/helpers/coverage-and-views.cjs)核对两种主题，另测 11 个宽度，秒和 Z 可见 |
| UI-06 | 通过 | [锁与图例](../tests/js/helpers/coverage-and-views.cjs)覆盖长名称、缩放和多模型，P2 最小净距 6 px |
| CO-06 | 通过 | [剖面存储](../tests/unit/test_section_storage.py)保留向量、差异列和负零。复核固定与变化负载的缓存、历史与备份，按轮对照 P2 的密度数组哈希 |

### E　依赖、文案与历史

实施提交 `8b09615`、`cb0405b`、`f3f3c15`。见[两项 P3](BUILD_LOG.md#2026-12-17-两项-p3-整改)和[依赖与原版](BUILD_LOG.md#2026-12-17-co-05-依赖与原版复验)。

| 编号 | 结论 | 复核要点 |
| --- | --- | --- |
| CO-05 | 限定通过 | [私有导入](../tests/integration/test_jb2008_import.py)、[离线三维](../tests/js/helpers/three-runtime.cjs)与[原版对照](ACCEPTANCE.md#co-05-依赖与原版对照)。锁未改。新版 setuptools 只在隔离包试验。默认第三方数值实现仍待核 |
| UI-07 | 通过 | [模型状态](../tests/js/helpers/status-and-time.cjs)与[时间提示](../tests/web/test_time_feedback.py)保留底层诊断、不同区间语义和用户草稿 |
| CO-07 | 通过 | [历史资料测试](../tests/unit/test_document_links.py)检查两个原件、链接、编号与指纹，[保留原路径](promo/README.md)，未实际归档 |

## 证据与未决事项

- **历史对照**　首轮、五批整改和上次复核共七批 2,706 条 SHA-256 校验一致。上次完整检查的 1,278 项非原生测试未覆盖这两个反例。本轮将新增用例纳入统一入口，精确提交、覆盖率和逐步退出码见本机 `gate/full.json`。官方原版、安装包和长跑另行记录。
- **旧数据**　`aa6b35e` 与 `04e91c4` 的源码相同，P0 实施提交是 `759da66`。两者连同 `8de7c22`、`8b09615`、`cb0405b`、`f3f3c15` 共六套合成工作区，各核对 29 份科学文件。直读、备份恢复与取消验证后，原件及原备份均未改变。未访问用户业务库。旧版清理工具和直接解析压缩 JSON 的外部程序仍需单独验证。
- **界面与负载**　macOS arm64、Chrome 159、Python 3.11，使用合成输入，按设备限载串行运行。八页矩阵共 48 个基础场景，另有 136 个断点、12 个辅助显示状态和 92 个交互状态。288 次检查无横向溢出、导航失败或未捕获脚本错误。136 张截图中，基础场景 42 张与上次逐像素相同，另有 4 张设置路径和 2 张轨道页局部像素变化。196 个基础、断点及辅助显示场景的布局指标均与上次相同。24 轮固定和 60 轮变化负载详见本机 `recheck/`。窄窗提示浮层和路径省略继续观察。长跑结果仅适用于本次负载。
- **发布另验**　沿用[未决事项](OPEN_ISSUES.md)中的 D.7、S6.1、V06、SRC-01、JB2008 纬度口径、独立实星留出段、真实源修订与超时、第三方使用和再分发条件。本轮未运行未经核实的第三方数值实现或真实 TMD。Safari、Windows、Linux 未补真机验证。模型等级不变。
- **合并条件**　核对本机 `gate/merge.json` 的主分支、修复提交与预演结果树，以及 `gate/full.json` 的干净状态。若任一提交变化或检查失败，须重新评估。本次没有合并、推送、打标签或发布。
