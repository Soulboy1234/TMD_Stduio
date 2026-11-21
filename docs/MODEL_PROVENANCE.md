# 模型运行追溯

调用成功返回 `DensityField.run_id`。运行期失败的异常带 `run_id`，已识别模型的失败记录与计算完成记录均可用 `service.history.get(run_id)` 查询。输入构造失败及未知模型在调用入口拒绝。

`model_runs` 记录完整广播请求、模型及包版本、源码 checkout 或构建时固化的 Git commit、驱动模式、Provider、质量策略、执行耗时、状态和输入/结果 SHA-256。旧有标量时间/高度列使用第一个样本，完整坐标由请求 JSON 保存。Phase 2 结果为内存对象，结果哈希对广播形状与 SI 数组内容计算。项目从 Git 构建时将提交哈希写入 sdist 与 wheel。脱离 Git 且缺少构建修订文件的副本，提交哈希为空。

`model_run_inputs` 保存每个实际参数的值、单位、标签、计算方法及来源对象。来源字段包括 URL、文件、SHA-256、版本、质量、插值和预测状态。DuckDB 模式保留对应的观测修订 ID。数据根据模式独立解析。

Automatic 来源能力不足和手工未提供证据时标记 `partial`。Database 的 `complete` 表示实际输入和本地修订可追溯，仍可能包含上游未发布的质量或版本。失败且尚未解析驱动时标记 `unknown`。时间标签均为 UTC。
