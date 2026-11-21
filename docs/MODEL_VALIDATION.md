# 模型验证

Phase 0 无已验证模型。Phase 2 将为每个模型登记代码与数据许可、实现及包装包版本、驱动定义和时滞、坐标和单位、有依据的适用范围，以及固定输入、独立参考输出、来源和容差。模型许可与回归的核查项见 [待核查事项](OPEN_ISSUES.md)。

## NRLMSIS 2.1

pymsis 0.13.0 在 macOS arm64 使用 CPython 3.11 wheel，包含原生 Fortran 后端。Python 包 MIT，NRL MSIS2 源码许可限于学术非商业用途。分别参见 [pymsis](https://github.com/SWxTREC/pymsis) 与 [NRL 源码许可](https://github.com/SWxTREC/pymsis/blob/main/MSIS2_LICENSE)。

固定基准来自 pymsis 发布包随附的 `msis2.1_test_ref_dp.txt`，为独立于 Python Adapter 的 NRL Fortran 双精度参考。测试沿用上游文本输出精度约束，相对容差 0.2%，并核对 CGS 参考密度及 He 数密度换算和局地温度。见 [NRLMSIS 参考回归](../tests/model_regression/test_nrlmsis21.py)。

原生 Automatic 下载和缓存、Database 精确窗口与补齐、真实 2.1 后端批量计算使用离线测试验证。固定参考仅核验 daily-Ap 路径，storm-time 独立数值核验单独记录。

## JB2008

pyatmos 1.2.7 为 Python 3.11 可用的 MIT 分发包，核心使用 Numba/llvmlite JIT，无独立 Fortran 编译要求。在 macOS arm64 实测，使用 pyerfa 进行离线 GMST82 换算。上游 `jb2008(t, location, swdata)` 返回 `ATMOS.rho`（kg/m³）和 `ATMOS.T`（K），内部查表缺少日期缺口校验，且有与 SET 年积日约定不同的零基偏移。本实现直接调用固定版本的数值核，显式提供 1 基年积日及同一参考系的太阳和站点角度，并以 UTC 近似 UT1。pyatmos 导入还依赖从 setuptools 81 移除的 `pkg_resources`，运行环境约束为 setuptools 80.x。

独立的 Orekit JB2008Test 的 `LegacyInputParams` 提供未取整的固定输入。回归使用该用例相对容差 2×10⁻⁵，覆盖低、中、高 dTc（3、118、327 K）及南北半球。SET 2023-091 验证文件的 `F8.0` 头字段会将真实太阳驱动舍入至整 sfu。另对 250/550 km 网格点计算打印精度 ±0.5 sfu 的角点敏感性范围，核对 SET 报告密度和局地温度。该对比与精确点回归分别记录。 [Orekit 源](https://github.com/CS-SI/Orekit/blob/bdf730121dae7f63db84bcbe6d9bf342d18d7a20/src/test/java/org/orekit/models/earth/atmosphere/JB2008Test.java) · [SET 验证文件](https://sol.spacenvironment.net/JB2008/downloadables/jb2008validate.zip)

SpaceWx/SET 单独限制官方软件、更新的太阳及地磁数据和商业再分发。项目许可范围以 Python 包及对应的 SpaceWx 许可各自为准。工作区不附带 SET 软件或数据文件，模型保持 experimental。 [SpaceWx 许可](https://spacewx.com/wp-content/uploads/2026/10/JB2008_License_Agreement.pdf)

## 同点模型比较与性能

采样条件为 2025-01-01 12:00:00 UTC、53.5°N、122.3°E、400 km。两模型分开解析真实驱动。NRLMSIS 使用 GFZ HTTPS 同步后的 DuckDB，JB2008 使用 SET HTTPS 快照。比较反映模型与驱动的共同差异。

| 模型与模式 | 总质量密度 kg/m³ | 局地温度 K | 单点端到端 s | 2048 点暖运行中位数 s |
| --- | ---: | ---: | ---: | ---: |
| NRLMSIS 2.1 / Database | 6.333113721×10⁻¹² | 1120.115 | 0.072 | 0.141 |
| JB2008 / Automatic | 7.709339530×10⁻¹² | 1301.605 | 2.174 | 0.155 |

绝对差定义为 NRLMSIS − JB2008，为 −1.376225810×10⁻¹² kg/m³。以 JB2008 为分母的相对差为 −17.8514%，温差为 −181.491 K。Apple Silicon、Python 3.11.18，实测使用本地缓存，单点 JB2008 包含首次 Numba 编译，批量取三次端到端时间中位数。计时包括驱动处理与运行持久化。

- NRLMSIS 使用 Fobs 217.6 sfu、计算得到的 81 日中心均值 194.8975309 sfu、日 Ap 81，以及六项实际历史输入 111、80、48、56、15.875、5.875。GFZ Ap/ap 是 definitive，Fobs 无逐样本发布级别。
- JB2008 使用来自各指数时滞日的独立 SET F/S/M/Y 日值与中心均值，以及 DTCFILE 的 dTc 189 K。样本源归档 SHA-256 分别以 `17890ee054a6` 和 `e5c00d21ea5b` 开头。太阳版本是 8_1_0，源文件保留 Ssrc，dTc 和平均项的逐样本版本质量有限。

复现入口为 `scripts/smoke_test_models.py`。对已同步环境可运行 `uv run --locked python scripts/smoke_test_models.py --nrlmsis-mode database --local-only --batch 2048`。实际参数和来源经脚本输出的 run_id 查询。单位与输入标签见 [模型驱动](MODEL_INPUTS.md)。
