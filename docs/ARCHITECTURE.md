# 架构

应用以 Python 3.11、PySide6 和 DuckDB 为基础。入口通过 `app` 组装依赖，代码采用 `src/thermodensity/` 布局。

| 层 | 包 | 职责 |
| --- | --- | --- |
| 界面 | `gui` | PySide6 窗口及后续页面、控件、对话框，通过服务执行应用任务 |
| 应用与服务 | `app`、`services` | 装配配置、日志和窗口，后续编排数据、计算和运行历史 |
| 领域 | `core` | 配置校验、异常和日志，后续定义 UTC 时间、网格、单位及领域数据对象 |
| 数据源与入库 | `data/providers`、`data/ingestion` | Phase 1 封装外部数据源、解析、质量标记和入库 |
| 持久化 | `data/database`、`data/repositories` | 初始化 DuckDB 空 schema，Phase 1 补充迁移、表定义和受控写入 |
| 模型 | `models` | Phase 2 提供统一 Adapter 和注册表，在适配层核对驱动及输出单位 |
| 计算与输出 | `compute`、`visualization`、`export` | 全球网格、缓存、差值、绘图和科学数据导出 |
| 后台任务 | `workers` | 后续在 GUI 主线程之外执行下载和计算，经 Qt 信号传递进度、结果及异常 |

## 启动与持久化

`thermodensity` 与 `python -m thermodensity` 都调用 `app/main.py`。版本参数在初始化之前处理。GUI 启动时由 `app/bootstrap.py` 验证配置、安装日志处理器、准备运行目录，再构建窗口。数据库脚本复用同一配置和日志初始化，交由数据库层建 schema。GUI 当前只读取已验证的配置，后续通过 Service 使用数据库和模型。

Phase 0 的 DuckDB 初始化连接设置 UTC，使用单条幂等 DDL 创建空命名空间，连接随操作关闭。Phase 1 加入业务表、迁移、Repository 和单写者策略。领域时间采用带时区的 UTC。观测、来源修订和模型实际驱动分别保留，具体科学字段按选定的上游产品核验。

日志使用 UTC、级别、模块名、任务 ID 和消息，错误可附带堆栈。下载和模型日志按模块命名空间路由。调用方应只记录诊断所需的信息。
