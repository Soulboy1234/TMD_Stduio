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
