# Phase 2.0 验收报告

验收日期 2026-11-21。开发包为 `0.1.0.dev2`。基于 Phase 1 提交 `8059c7e`，分支为 `feature/phase2-model-engine`。两种模型可用同一 Python API 进行本地研究计算，正式发布仍受许可证与后续阶段验收约束。

## 规范与工程

AGENTS.md 已独立修订为 v1.1，保留 Phase 1 数据中心、科学验收、GUI、Git 和后续阶段要求。ModelService 查询 ModelRegistry，DriverResolver 选择对应模式、验证驱动并记录来源，适配器计算 SI 的 DensityField。请求支持标量、多个时刻、多个位置与高度，以及 NumPy 广播和分块。DuckDB v2 复用模型运行及输入表，兼容已有行和观测。 [架构](ARCHITECTURE.md) · [模式决策](DECISIONS.md) · [运行追溯](MODEL_PROVENANCE.md)

| 项目 | 已实现与通过的软件测试 | 科学验证及限制 |
| --- | --- | --- |
| NRLMSIS 2.1 | pymsis 0.13.0 显式选择 2.1。Automatic 用原生下载与缓存，Database 用 GFZ，Manual 可选择日 Ap 或风暴 Ap。支持 SI 密度、局地温度和 9 项数密度 | 3 组 NRL 原版日 Ap 参考、1 组独立编译的真实 GFZ 风暴输入。Automatic 与 Database 的合成驱动测试同样对照独立 Fortran。真实 GFZ 2025 示例、CelesTrak 1995 本地快照通过。CelesTrak 全量冷下载在当前网络截断，指定 2025 示例的原生联网首跑尚待实测 |
| JB2008 | pyatmos 1.2.7、pyerfa 2.0.1.5。Automatic 用 SET HTTPS/缓存，Database 要求显式保存 SET 产品，Manual 校验 9 个实际驱动。输出 SI 密度、局地温度、外逸层温度 | 3 组 Orekit 精确驱动点回归和 3 组 SET 网格点的驱动打印精度敏感性对照。SET 2025 真实下载与缓存运行通过 |
| DTM2013 | 独立注册条目，调用时返回 unavailable | 待核实精确源码和许可、实际数据映射、独立基准 |
| DTM2020 | operational 与 research 分开注册，调用时返回 license_pending | 已查阅作者源码、系数、输入和期望值。原版 operational 系数读取失败，research 存在 intent 和数组界限问题 |
| 追溯 | 每次接受的运行生成 run_id，以同一事务记录状态、原始来源或用户输入、实际值、UTC 标签、质量及哈希。模式或数据不满足条件时明确失败 | 上游质量或版本缺失保留 unknown 或 partial。仅在数据库中查询一次运行即可查看实际输入 |
| Phase 1 兼容性 | 原有 42 项测试全部保留并通过。验证真实旧模型行迁移与原始数据保留 | 下载产品、观测口径、覆盖查询与默认 Phase 1 目录仍沿用已有设计 |

驱动参数、来源和窗口详见 [模型输入](MODEL_INPUTS.md)。固定点输入、实测与参考误差见 [模型验证](MODEL_VALIDATION.md)。NRL 日 Ap 密度最大相对误差 0.03546%，风暴示例为 0.000363%，JB2008 精确驱动点最大相对误差 0.0000693%。现场性能测试包括驱动和 DuckDB 记录，2048 点暖运行中位数分别为 0.141 s 和 0.155 s。示例 2025-01-01 12:00 UTC 的密度相对差（NRLMSIS − JB2008，分母 JB2008）为 −17.8514%。

第三方版本在 `uv.lock` 锁定。Apple Silicon 验收环境使用 Python 3.11.18、NumPy 2.4.6、DuckDB 1.5.6、Numba 0.68.1、llvmlite 0.50.0、Astropy 8.0.3 和 setuptools 80.10.2。pyatmos 引入一条上游 pkg_resources 弃用警告。mypy 严格检查 ThermoDensity 源码，对缺少类型标记的 pymsis、pyatmos 和 ERFA 使用模块级边界。两模型登记为 experimental，以反映本地许可范围及上游运营验证状态。

## 自动化与构建

| 命令 | 结果 |
| --- | --- |
| `uv run --locked pytest -q` | 78 通过、0 失败、0 跳过 |
| `uv run --locked pytest --cov=thermodensity --cov-report=term-missing` | 78 通过，语句覆盖率 94% |
| `uv lock --check` | 锁一致 |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 通过 |
| `uv run --locked mypy src/thermodensity scripts` | 65 个源文件通过 |
| `uv run --locked pre-commit run --all-files` | 3 个钩子通过 |
| `python -m build` | 生成 sdist 与 wheel，并用隔离环境安装、运行模型与验证包内 Git 修订 |

## Git 与后续

1. `fdf6f90` AGENTS.md v1.1 和架构决策。
2. `756a216` 模型契约、注册表、模式验证和运行仓库。
3. `a3e90a0` NRLMSIS 与三种驱动模式。
4. `bb4f25c` JB2008、SET 驱动与回归。
5. `ae90b52` DTM 技术评估与注册。
6. `240f376` 同点和广播比较。
7. 当前分支末尾含最终核验、独立 NRL 风暴回归、打包追溯及文档。

保留 Windows/Linux 验证、冷下载运行环境和模型许可等待核查项。Phase 3 先用固定 2° 的全球 `(91, 180)` 网格贯通计算、分块和 NetCDF，随后验证缓存失效、取消和多模型差值。 [待核查事项](OPEN_ISSUES.md) · [DTM 评估](DTM_EVALUATION.md)
