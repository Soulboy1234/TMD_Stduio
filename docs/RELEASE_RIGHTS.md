# 发布权利核查

2026-11-22 复核仓库、锁定软件分发件和权利人公开条款。v1.1.0 本地开发基线沿用此次权利核查结论。NRLMSIS 2.1 与 JB2008 均登记为 experimental。

## 权利与分发要求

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

备份和结果可包含原始驱动、实际输入、模型输出和图表。对外共享前，项目所有者应按涉及的模型、数据和拟发布形式核对各自条款并取得所需授权。正式发布还要求两种模型可正式比较及目标平台实际验证。[正式发布门槛](ACCEPTANCE.md#正式发布门槛)

模型接入前须核对并记录底层代码、包装包及驱动数据的适用许可。许可未确认时可进行接口设计和 mock 测试。按已核实条款允许的模型仅限相应场景的本地测试，未经确认不得宣称获准业务部署。OMNI、GFZ、Kyoto 等数据按发布方要求署名，注明实际产品、数据版本和 DOI 或产品引用。

## DTM 版本评估

2026-11-21 权利核查针对 DTM2013 的具体源版本及 DTM2020 operational、research 两种变体。DTM2013 尚缺可核验源代码与系数版本，以及明确的本地运行许可。SWAMI/MCM 的 DTM2020 许可限定学术、非商业用途，并约束修改、传播和复制。业务、气象业务或其他非学术用途须先取得对应授权。项目尚未引入 DTM2020 原始源码、系数或 wrapper，两条目录记录保持 `license_pending`。 [MCM 许可](https://github.com/swami-h2020-eu/mcm/blob/a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0/docs/license.rst) · [各变体驱动、基准和编译试验](MODEL_VALIDATION.md#dtm-验证)
