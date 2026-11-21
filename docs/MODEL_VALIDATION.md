# 模型验证

Phase 0 无已验证模型。Phase 2 将为每个模型登记代码与数据许可、实现及包装包版本、驱动定义和时滞、坐标和单位、有依据的适用范围，以及固定输入、独立参考输出、来源和容差。模型许可与回归的核查项见 [待核查事项](OPEN_ISSUES.md)。

## NRLMSIS 2.1

pymsis 0.13.0 在 macOS arm64 使用 CPython 3.11 wheel，包含原生 Fortran 后端。Python 包 MIT，NRL MSIS2 源码许可限于学术非商业用途。分别参见 [pymsis](https://github.com/SWxTREC/pymsis) 与 [NRL 源码许可](https://github.com/SWxTREC/pymsis/blob/main/MSIS2_LICENSE)。

固定基准来自 pymsis 发布包随附的 `msis2.1_test_ref_dp.txt`，为独立于 Python Adapter 的 NRL Fortran 双精度参考。测试沿用上游文本输出精度约束，相对容差 0.2%，并核对 CGS 参考密度及 He 数密度换算和局地温度。见 [NRLMSIS 参考回归](../tests/model_regression/test_nrlmsis21.py)。

原生 Automatic 下载和缓存、Database 精确窗口与补齐、真实 2.1 后端批量计算使用离线测试验证。固定参考仅核验 daily-Ap 路径，storm-time 独立数值核验单独记录。
