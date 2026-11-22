# 发布权利核查

2026-11-22 复核仓库、锁定软件分发件和权利人公开条款。当前交付为 v1.0.0 本地开发基线。NRLMSIS 2.1 与 JB2008 均登记为 experimental。

| 对象 | 已核对条款与需确认事项 |
| --- | --- |
| ThermoDensity Studio | 当前仓库没有独立的项目 LICENSE，包元数据也没有正式许可声明。项目所有者需确认项目许可、权利归属和拟发布介质。 |
| pymsis 0.13.0 与 NRLMSIS 2.1 | 包的 Python 部分使用 MIT，底层 MSIS2 使用 NRL 学术非商业许可。需保留规定的声明及原条款。业务、商业使用与对应的复制和传播条件需向 NRL 确认。 [Python MIT](https://raw.githubusercontent.com/SWxTREC/pymsis/main/LICENSE) · [MSIS2 许可](https://raw.githubusercontent.com/SWxTREC/pymsis/main/MSIS2_LICENSE) |
| pyatmos 1.2.7 与 SET JB2008 | 锁定 wheel 的元数据及 LICENSE.txt 标记 MIT。SpaceWx 的协议第 3–6 条另管理其模型、官方驱动和文档。官方驱动包括 SOLFSMY.TXT 和 DTCFILE.TXT。独立数据产品、商业产品或服务的驱动再分发需 SpaceWx 书面许可。需确认具体拟交付的实现、衍生代码和发行形态适用条款。 [pyatmos](https://pypi.org/project/pyatmos/1.2.7/) · [SpaceWx 协议](https://spacewx.com/wp-content/uploads/2026/10/JB2008_License_Agreement.pdf) |
| JB2008 输出 | SpaceWx 公开协议第 7 条允许在科研、工程出版物、报告和演示中使用并分享输出，须采用随软件提供的 Publication Acknowledgement 及引用。商业数据产品、服务或用输出系统性替代软件需要单独许可。包括密度、温度、图表和衍生分析。 [SpaceWx 协议](https://spacewx.com/wp-content/uploads/2026/10/JB2008_License_Agreement.pdf) |
| NASA OMNI、GFZ 与 Kyoto WDC | 按实际产品注明来源、版本及引用。GFZ Kp/ap/Ap 产品已有 CC BY 4.0 和 DOI 记录。Kyoto 允许科学使用，通常需在发布 quicklook 前联系 WDC，已发布的实时 AE 数字值及 provisional 适用其公开例外。出版和演示须注明数据供应方、Kyoto WDC 及相应 DOI。Kyoto 声明地磁指数禁止商业应用。OMNI 的汇编产品及贡献数据按相应产品元数据核对发行条件。 [数据字典](DATA_DICTIONARY.md) · [OMNI](https://omniweb.gsfc.nasa.gov/html/ow_data.html) · [GFZ](https://kp.gfz.de/en/data) · [Kyoto](https://wdc.kugi.kyoto-u.ac.jp/wdc/Sec3.html) |
| CelesTrak SW-All.csv | 已核对来源、格式说明入口和引用。主动发布整份上游 CSV 或含该文件的备份前，需确认 CelesTrak 与数据贡献方的再分发条件。 [Space Data](https://celestrak.org/SpaceData/) |
| Natural Earth 1:110m 海岸线 | 权利人将站上发布的栅格及矢量地图数据标明为公有领域。本轮底图从工作站本地加载，构建白名单只包括项目源码和发行所需文件。 [Natural Earth 使用条款](https://www.naturalearthdata.com/about/terms-of-use/) |
| Qt 与原生依赖 | 本轮通过 Python 包依赖安装 PySide6 和科学库。若另行制作包含 Qt 的独立桌面安装包，须按拟分发组合复核 LGPL/GPL 或商业条款与第三方声明。现有 `.app` 属于本机启动器。 [Qt for Python 许可清单](https://doc.qt.io/qtforpython-6/licenses.html) |
| DTM2013、DTM2020 | DTM 模型和驱动的具体许可、独立验证和 Fortran 构建状态继续由独立条目跟踪。 [DTM 评估](#dtm-版本评估) |

备份和结果可包含原始驱动、实际输入、模型输出和图表。对外共享前，项目所有者应按涉及的模型、数据和拟发布形式核对各自条款并取得所需授权。正式发布还要求两种模型可正式比较及目标平台实际验证。[Phase 5 验收](ACCEPTANCE.md)

## DTM 版本评估

查阅日期 2026-11-21。注册表单独标识 DTM2013、DTM2020 operational 和 DTM2020 research。

### DTM2013

- CNES 的 Bruinsma 模型在 NASA CCMC 标示 120–1500 km。模型论文描述拟合所用 F30 和 3 h am，CCMC 运行配置使用缩放到 F10.7 尺度的 F30、日值及 81 日均值和 Kp。SWAMI 文档说明 DTM2020 operational 的接口与 DTM2013 相同，接口兼容不足以证明数据产品及系数相同。 [CCMC 模型说明](https://ccmc.gsfc.nasa.gov/models/DTM~2013/) · [原论文](https://doi.org/10.1051/swsc/2015001)
- 输出物理量包括总及部分质量密度 g/cm³、局地和外逸层温度 K。质量密度转换至 kg/m³ 时乘以 1000，若适配为部分数密度需按各组分分子质量再转换。
- 已查看 CCMC 的可运行模型文档，尚缺可核验的 DTM2013 源码与系数版本、明确的本地运行许可及精确驱动基准。本地未发现可靠、版本可审计的 Python wrapper。状态为 `unavailable`。

### DTM2020

查阅 SWAMI/MCM 提交 `a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0`。候选构建可用 Fortran 编译器和 NumPy f2py，或隔离独立可执行程序。Fortran 通过 `lecdtm` 将专用系数装载至 COMMON 区，包装器应固定每种变体的系数和精度、隔离状态，并验证并发访问。总与部分质量密度以 g/cm³ 返回。两变体均提供局地和外逸层温度，operational 另有 1σ 密度不确定性接口。作者文档将高度下限写作 120 km，注册表采用 120–1500 km 评估区间，待未来按变体实测。1σ 标称数据支持区间为 200–500 km。 [MCM DTM 文档](https://github.com/swami-h2020-eu/mcm/blob/a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0/docs/dtm2020.rst)

| 变体 | Fortran 与系数 | 驱动和候选数据源 | 参考 |
| --- | --- | --- | --- |
| Operational | `dtm2020_F107_Kp-subr.f90`，`dtm3`，`DTM_2020_F107_Kp.dat` | F10.7 日值滞后 24 h、文档约定 81 日均值、3 h 滞后 Kp、过去 24 h 的 Kp 统计量。文档由相邻 3 h ap 插值后转回 Kp，GFZ 可作为实际数据候选 | `Mod_DTM2020F107Kp_Benchmark.f90`，300/800 km，低/高通量 |
| Research | `dtm2020_F30_Hp-subr.f90`，`dtm5`，`DTM_2020_F30_ap60.dat` | Nobeyama/CLS F30 经作者给出的尺度回归。日量滞后 24 h，另需 81 日均值和 Hp60 对应 ap60 的 10 项当前、滞后或平均值。Hp60 由 GFZ 的 Hpo 系列提供 | `Mod_DTM2020F30Hp60_Benchmark.f90`，同样对比 300/800 km |

各变体作者基准程序均含输入及期待输出，尚未运行本地 Fortran wrapper。发布前需用项目 Provider 逐项验证平均定义、原始 ap 算法、插值时标、驱动许可及来源。MCM/DTM 许可仅授权学术非商业使用，且明确约束修改、传播和复制。现阶段未引入原始源码、系数或 wrapper，两条记录均为 `license_pending`。 [MCM 许可](https://github.com/swami-h2020-eu/mcm/blob/a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0/docs/license.rst) · [DTM2020 论文](https://doi.org/10.1051/swsc/2021032) · [GFZ Hpo](https://kp.gfz.de/en/hp30-and-hp60)

正式接入前，取得对应许可、锁定精确源码与数据快照、运行作者基准及至少一组独立值，并通过统一接口复核 SI 单位、地方太阳时和输入驱动。

#### Apple Silicon 编译试验

使用隔离的 GNU Fortran 16.2.0 环境和作者系数。Operational 原样编译后，`lecdtm` 在读系数时因读入单元 `iu10` 未设置而失败。Research 原样编译遇到对 `intent(in)` 的 `XLONG` 赋值，且 `ap60(7)` 声明与使用第 8–10 项冲突。两项都保留原始文件，未获得可用于正式接入的运行结果。复查作者支持的发布件及授权范围后再进行本地适配。
