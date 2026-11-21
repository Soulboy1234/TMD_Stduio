# DTM 版本评估

查阅日期 2026-11-21。注册表单独标识 DTM2013、DTM2020 operational 和 DTM2020 research。

## DTM2013

- CNES 的 Bruinsma 模型在 NASA CCMC 标示 120–1500 km。模型论文描述拟合所用 F30 和 3 h am，CCMC 运行配置使用缩放到 F10.7 尺度的 F30、日值及 81 日均值和 Kp。SWAMI 文档说明 DTM2020 operational 的接口与 DTM2013 相同，接口兼容不足以证明数据产品及系数相同。 [CCMC 模型说明](https://ccmc.gsfc.nasa.gov/models/DTM~2013/) · [原论文](https://doi.org/10.1051/swsc/2015001)
- 输出物理量包括总及部分质量密度 g/cm³、局地和外逸层温度 K。质量密度转换至 kg/m³ 时乘以 1000，若适配为部分数密度需按各组分分子质量再转换。
- 已查看 CCMC 的可运行模型文档，尚缺可核验的 DTM2013 源码与系数版本、明确的本地运行许可及精确驱动基准。本地未发现可靠、版本可审计的 Python wrapper。状态为 `unavailable`。

## DTM2020

查阅 SWAMI/MCM 提交 `a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0`。候选构建可用 Fortran 编译器和 NumPy f2py，或隔离独立可执行程序。Fortran 通过 `lecdtm` 将专用系数装载至 COMMON 区，包装器应固定每种变体的系数和精度、隔离状态，并验证并发访问。总与部分质量密度以 g/cm³ 返回。两变体均提供局地和外逸层温度，operational 另有 1σ 密度不确定性接口。作者文档将高度下限写作 120 km，注册表采用 120–1500 km 评估区间，待未来按变体实测。1σ 标称数据支持区间为 200–500 km。 [MCM DTM 文档](https://github.com/swami-h2020-eu/mcm/blob/a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0/docs/dtm2020.rst)

| 变体 | Fortran 与系数 | 驱动和候选数据源 | 参考 |
| --- | --- | --- | --- |
| Operational | `dtm2020_F107_Kp-subr.f90`，`dtm3`，`DTM_2020_F107_Kp.dat` | F10.7 日值滞后 24 h、文档约定 81 日均值、3 h 滞后 Kp、过去 24 h 的 Kp 统计量。文档由相邻 3 h ap 插值后转回 Kp，GFZ 可作为实际数据候选 | `Mod_DTM2020F107Kp_Benchmark.f90`，300/800 km，低/高通量 |
| Research | `dtm2020_F30_Hp-subr.f90`，`dtm5`，`DTM_2020_F30_ap60.dat` | Nobeyama/CLS F30 经作者给出的尺度回归。日量滞后 24 h，另需 81 日均值和 Hp60 对应 ap60 的 10 项当前、滞后或平均值。Hp60 由 GFZ 的 Hpo 系列提供 | `Mod_DTM2020F30Hp60_Benchmark.f90`，同样对比 300/800 km |

各变体作者基准程序均含输入及期待输出，尚未运行本地 Fortran wrapper。发布前需用项目 Provider 逐项验证平均定义、原始 ap 算法、插值时标、驱动许可及来源。MCM/DTM 许可仅授权学术非商业使用，且明确约束修改、传播和复制。现阶段未引入原始源码、系数或 wrapper，两条记录均为 `license_pending`。 [MCM 许可](https://github.com/swami-h2020-eu/mcm/blob/a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0/docs/license.rst) · [DTM2020 论文](https://doi.org/10.1051/swsc/2021032) · [GFZ Hpo](https://kp.gfz.de/en/hp30-and-hp60)

正式接入前，取得对应许可、锁定精确源码与数据快照、运行作者基准及至少一组独立值，并通过统一接口复核 SI 单位、地方太阳时和输入驱动。

### Apple Silicon 编译试验

使用隔离的 GNU Fortran 16.2.0 环境和作者系数。Operational 原样编译后，`lecdtm` 在读系数时因读入单元 `iu10` 未设置而失败。Research 原样编译遇到对 `intent(in)` 的 `XLONG` 赋值，且 `ap60(7)` 声明与使用第 8–10 项冲突。两项都保留原始文件，未获得可用于正式接入的运行结果。复查作者支持的发布件及授权范围后再进行本地适配。
