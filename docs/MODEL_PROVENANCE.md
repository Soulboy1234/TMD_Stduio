# 模型运行追溯

调用成功返回 `DensityField.run_id`。运行期失败的异常带 `run_id`，已识别模型的失败记录与计算完成记录均可用 `service.history.get(run_id)` 查询。输入构造失败及未知模型在调用入口拒绝。

`model_runs` 记录完整广播请求、模型及包版本、源码 checkout 或构建时固化的 Git commit、驱动模式、Provider、质量策略、执行耗时、状态和输入/结果 SHA-256。旧有标量时间/高度列使用第一个样本，完整坐标由请求 JSON 保存。Phase 2 结果为内存对象，结果哈希对广播形状与 SI 数组内容计算。项目从 Git 构建时将提交哈希写入 sdist 与 wheel。脱离 Git 且缺少构建修订文件的副本，提交哈希为空。

`model_run_inputs` 保存每个实际参数的值、单位、标签、计算方法及来源对象。来源字段包括 URL、文件、SHA-256、版本、质量、插值和预测状态。DuckDB 模式保留对应的观测修订 ID。数据根据模式独立解析。

Automatic 来源能力不足和手工未提供证据时标记 `partial`。Database 的 `complete` 表示实际输入和本地修订可追溯，仍可能包含上游未发布的质量或版本。失败且尚未解析驱动时标记 `unknown`。时间标签均为 UTC。


## 全球网格与科学文件

DuckDB v3 的 `model_runs.request.grid` 保存纬度与经度两条轴、角分辨率、坐标定义和维序。已归一为 UTC 的单一时刻和几何高度沿两轴广播。 `model_run_inputs` 中每种驱动只保存当次实际使用的一份标量或向量及其时间标签，标签数可以与数值个数不同。每个来源的文件 SHA-256、数据修订和质量仍可查询。旧广播行使用原来的逐点请求结构。

- `task_id` 连接同一次多模型请求，每个模型有自己的 `run_id`。状态包括 `success`、`cache_hit`、`cancelled`、`failed`。命中行的 `cached_from_run_id` 指向计算并保存缓存的运行。
- `input_hash` 覆盖完整请求，包括分块大小。缓存键包括实际驱动与来源、修订、质量、时空/网格和模型选项等计算输入。分块大小只影响执行划分，可跨分块大小命中同一缓存。
- `result_hash` 是按变量名称排序，对变量名、形状及小端 float64 数组按 C 顺序计算的 SHA-256。时空和来源通过请求另行核对。 `output_sha256` 是 `output_path` 的 NPZ 缓存文件 SHA-256。 `model_run_artifacts` 各行保存实际 NetCDF、CSV、Parquet、PNG 或 JSON 文件路径和文件 SHA-256。
- 运行元数据包括软件与模型包版本、Git commit、计算源码 SHA-256、关键数值依赖版本、引用和许可状态。网格缓存由内容及其原始成功记录共同确认。损坏文件会重算，旧记录保留当时的校验和。
- NetCDF schema 1.0 使用 `(time, altitude, latitude, longitude)`。时间编码为自 UTC 1970-01-01 起的整数微秒。密度 `kg m-3`，温度 `K`，组分数密度 `m-3`。实际来源与输入标签以 JSON 写入 `source_metadata` 和 `run_metadata`。Parquet 含完整运行 schema 元数据，CSV 含运行 ID、软件及驱动源摘要。
- `summary.json` 记录本次各运行及其他制品 SHA-256，摘要自身的文件 SHA-256 可从 DuckDB 查询。差异制品通过两条制品记录关联 A 与 B，两模型各自保留实际驱动。 [Phase 3 验收](PHASE3_ACCEPTANCE.md)

## 桌面历史

全球重跑沿用原请求的 UTC、几何高度、网格和模型选项，并受当前桌面历史下载开关约束。重跑产生独立 `run_id`，请求 JSON 内的 `rerun_of` 指向原运行。`driver_revision_changed` 对照参数值、时标、方法、质量及来源记录。原运行缺少驱动证据或新运行未解析出驱动时，该字段为 null。Manual JSON 保存原文件路径和字节 SHA-256。历史重开使用已保存的驱动元数据、结果缓存和哈希校验。

## Phase 5 迁移与恢复

DuckDB schema v4 扩展项目下载状态。用户取消保存 `cancelled`，进程退出后受控重开时将剩余进行中的任务标为 `interrupted`。迁移保留原下载任务、状态、时间、响应关联、观测的原始标签与修订 ID。

备份清单记录 DuckDB schema、软件版本、归档相对路径、大小、SHA-256、原数据根以及根外文件引用。恢复时运行 ID、原始驱动来源和原哈希随数据库保留。历史显示在当前数据根解析后的 NPZ 与导出路径。文件核验针对原始字节。对旧 macOS 卷合并存储但记录为不同大小写的 `Ap` 与 `ap` 路径，清单保存对应关系，必要时在恢复卷补建路径。模型来源仍显示原产品 ID 与时标。

历史重开要求已成功登记的缓存、正确的初始运行关联、网格及哈希。导出摘要的发布在制品事务登记之后完成。已校验的恢复保留原 NPZ，历史读取无需调用上游或复算。根外 Manual JSON 需要单独按原 SHA-256 保存，文件缺失时仍可查历史实际驱动并加载已归档结果。[备份指南](USER_GUIDE.md#备份和恢复)
