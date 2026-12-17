# 数据字典与科学约定

本页定义空间环境产品、存储字段和运行文件的科学约定。数据源资料初次核对日期为 2026-11-20。

## 时间坐标与单位

- 内部使用带时区的 UTC 时刻，库字段标明 UTC，输入先按约定归一化。部分科学接口接受约定为 UTC 的 NumPy `datetime64`。禁止把本地时刻直接当 UTC 使用。地方时、太阳时和太阳天顶角等由 Adapter 按模型定义处理，GUI 禁止代传未经验证的近似值。
- 输入经纬度使用地理坐标，具体 Adapter 如使用其他定义须明示并负责转换。应用网格为 WGS84 地理纬经度和几何高度。高度以 km 表示并标明定义。磁场及速度分量须标明 GSM 或 GSE 等坐标系。 [全球网格定义](REQUIREMENTS.md#全球网格)
- 总质量密度统一为 kg/m³，温度为 K，组分数密度为 m⁻³，太阳风速度为 km/s，质子数密度为 cm⁻³，磁场及 Dst、SYM-H、AE 为 nT，F10.7 为 sfu。Adapter 内部负责原生单位转换，必须用单元测试验证。代码禁止无说明地混算单位，绘图使用既定单位。
- 输入字段须有单位、坐标系（适用时）、采样周期与来源。Dst 与 SYM-H 独立记录，日 Ap 与 3 小时 ap 独立记录。太阳风与 IMF 为历史环境观测，只有具体模型确实消费的变量才列在该次驱动中。 [模型实际驱动](MODEL_VALIDATION.md#模型与驱动速查)
- 每次异常值处理须记录规则及影响数量。模型适用范围和越界处理见 [统一模型接口与注册表](ARCHITECTURE.md#统一模型接口与注册表)。

## OMNI 小时备用传输

2026-12-17 核对 [NASA OMNI 小时产品元数据](https://spase-metadata.org/NASA/NumericalData/OMNI/PT1H)、
[OMNI2 选项](https://omniweb.gsfc.nasa.gov/form/dx1.html)和[字段说明](https://omniweb.gsfc.nasa.gov/html/ow_data.html)。
产品 DOI 为 `10.48322/1shr-ht18`。感谢 OMNI 原始观测团队及 NASA GSFC 的 J. H. King、N. E. Papitashvili。
产品与贡献数据沿用[来源及使用条件](RELEASE_RIGHTS.md#权利与分发要求)，未扩大再分发范围。

`OMNI2_H0_MRG1HR` 默认使用 CDAWeb HAPI，官方入口连接失败后可以从 NASA OMNIWeb
`nx1.cgi` 获取同一小时产品（`spacecraft=omni2`、`res=hour`）。Web 按首尾日返回，
`YEAR DOY HR` 表示 UTC 小时起点，与 HAPI 的半小时标签减 30 分钟后对应。
逐条保留实际源标签、响应、URL 和哈希，裁到原请求的左闭右开区间。小时量不由分钟量重采样。
同一任务优先复用可用的官方备用入口，备用连接也失败后允许重试主入口。新任务重新检查主入口。
自定义 HAPI、HTTP 状态码或解析错误均不触发自动切换。

| OMNIWeb 变量号 | 物理量 | 填充值 |
| --- | --- | --- |
| 12–16 | 共用 Bx，GSE By/Bz，GSM By/Bz，单位 nT | 999.9 |
| 22、23、24、28 | 温度 K、质子密度 cm⁻³、速度 km/s、动压 nPa | 9999999、999.9、9999、99.99 |
| 38、40、41 | Kp 十倍编码、Dst nT、AE nT | 99、99999、9999 |
| 49、50 | ap nT、调整到 1 AU 的 F10.7 sfu | 999、999.9 |

Kp 沿用 HAPI 的三分档解码。GSM Bx 标为派生，缺测时保留填充值质量。
没有逐项发布状态时保持 unknown。[小时与分钟对照记录](BUILD_LOG.md#2026-12-17-数据源下载检修)。

## OMNI 高分辨率备用传输

2026-12-11 核查 NASA [高分辨率主页](https://omniweb.gsfc.nasa.gov/ow_min.html)、
[原产品选择表](https://omniweb.gsfc.nasa.gov/form/omni_min.html)及
[HRO字段/填充值说明](https://omniweb.gsfc.nasa.gov/html/HROdocum.html)。
`OMNI_HRO_1MIN` / `OMNI_HRO_5MIN` 默认仍走 CDAWeb HAPI；仅在默认官方接口发生
连接/握手失败时，改用 NASA OMNIWeb `nx1.cgi` 的 `omni_min` / `omni_5min` 列表。
不切到 modified/definitive 产品、不用小时量替代。自定义 HAPI 地址不触发该自动切换。

备用传输校验原产品标识、YYYY/DOY/HR/MN、列序、参数名称、坐标和单位，按原分钟节律解析。
CGI按整小时返回，写库前严格裁回原 `[start,end)`，不把返回的小时边缘计入覆盖。
参数变量号为 BX=14、GSE By/Bz=15/16、GSM By/Bz=17/18、速度/三分量=21–24、
质子密度/温度=25/26、动压=27、AE=37、SYM-H=41；Bx沿用共用X轴派生。
填充值保留原始token并标missing：IMF9999.99、速度99999.9、密度999.99、
温度9999999、动压99.99、AE/SYM-H99999。源未提供逐记录发布级别时仍为unknown。

保留实际请求URL、原响应、哈希、修订和质量；转换说明标出OMNIWeb传输。
OMNIWeb文本的发布精度原样保留，不宣称不同接口的二进制结果逐位相等。
同一TMD驱动准备共享HTTP客户端与Provider，第一次切换后后续缺口/参数复用备用路线，
避免反复尝试已失效的 HAPI 连接。原始填充值保留 `missing`。TMD 对六项 IMF 和太阳风输入的[筛选与补缺](MODEL_VALIDATION.md#tmd-缺测处理)单独记录，SYM-H、AE 和太阳日值仍须完整有效。

TMD 自动补齐可能通过一次响应修订多个同一分钟的观测量。若准备驱动期间有观测入库，
包括线性补缺的端点，程序会在同一数据根的锁内停止下载，按最终覆盖重读全部字段，
重新计算各窗口及来源。首轮计算和库未变化时重跑应使用相同的值、修订 ID 及文件哈希。

## OMNI 官方原档

2026-12-17 核查。默认 NASA 在线入口建连或 TLS 握手失败时，允许从相同产品的原档取数。
HTTP 状态错误、读取超时、响应格式错误和官方填充值均不触发这条备用路径。
离线、停用原档或指定自定义入口时不访问原档。小时产品仍按[小时传输](#omni-小时备用传输)处理。

- [1 分钟 HRO v1](https://spase-metadata.org/NASA/NumericalData/OMNI/HighResolutionObservations/Version1/PT1M)
  与 [5 分钟 HRO v1](https://spase-metadata.org/NASA/NumericalData/OMNI/HighResolutionObservations/Version1/PT5M)
  使用 [HelioCloud 目录](https://api.heliocloud.org/cloudcatalog?id=OMNI_HRO_1MIN)对应的
  `gov-nasa-hdrl-data1.s3.amazonaws.com` 月度 CDF。固定 HTTPS 地址，不跟随重定向。
  按 UTC 月分块，限 `omni_hro_1min` 或 `omni_hro_5min` 的 `v01` 文件。
  核对逻辑来源、版本、整月每个采样起点的 CDF_EPOCH、字段类型、维度、单位和填充值。
  浮点量取原单精度值的可往返十进制表示，沿用[原 HRO 字段与质量规则](#omni-高分辨率备用传输)。
  无对应月份时保留缺口，不切换到 HRO2。本次核查的 v01 文件标注 `Rules_of_use=Public`、
  `Acknowledgement=NSSDC`，引用 [1 分钟 DOI](https://doi.org/10.48322/45bb-8792) 和
  [5 分钟 DOI](https://doi.org/10.48322/gbpg-5r77)。
- [OMNI2 日值](https://omniweb.gsfc.nasa.gov/html/ow_data.html)使用
  [SPDF 原档](https://cdaweb.gsfc.nasa.gov/pub/data/omni/low_res_omni/)中的 `omni_01_av.dat`。
  通过 [SPDF 显式 FTPS](https://spdf.gsfc.nasa.gov/ftps_readme.html) 从
  `spdf.gsfc.nasa.gov:21/pub/data/omni/low_res_omni/` 匿名读取，验证证书，加密控制和数据连接。
  核对传输字节数、327 字符定宽记录、连续 UTC 年和年积日、小时 0 及 55 个字段。
  第 51 项（第 300–304 列，F5.1）对应 OMNIWeb 变量 50 的调整至 1 AU 的 F10.7，单位 sfu。
  `999.9` 仍属缺测。未发布时段不外推。

两类文件均按整档保存 URL、原始字节和 SHA-256，只有请求窗口内的记录进入观测库。
单次产品同步仅复用最近一份已校验的同 URL 文件，跨次重新检查。来源署名与引用按
[发布权利](RELEASE_RIGHTS.md#权利与分发要求)及产品元数据执行，注明原始贡献团队、
NASA GSFC 的 J. H. King 与 N. E. Papitashvili 和实际使用的产品。解析库的许可不涉及数据再分发。

## 覆盖图与有效覆盖

来源概览的 `first_utc` 和 `last_utc` 为最早与最晚已存样本时标。填充下载时间段使用左闭右开区间，右界 `end_utc` 取所有非空产品各自的 `last_utc + cadence_seconds` 的最大值。无样本时右界为空。这个区间可以包含缺口。

数据同步页的按日覆盖图统计每产品已存时间标签，不按各参数有效值计数；
源填充值也保留时间标签，多分辨率产品的记录会合并展示。最深颜色表示存储密度高，
不表示OMNI 1分钟六组驱动在每一分钟都有效。参数级缺测应通过指定产品/参数的覆盖检查
和原始质量标记核对；模型仍按实际所需分辨率、UTC与质量判断输入能否使用。

## TMD当前分钟补缺审计

密度任务的 `request.driver_interpolation` 记录[取样模式](MODEL_VALIDATION.md#tmd-驱动时间取样)。线性取样的各参数在 `method` 中另存 `time_sampling`，包含节点间隔秒数及各唯一请求时刻的 `time_utc`、`left_utc`、`right_utc` 和 `right_weight`。节点为应用各项模型延迟前的模拟时刻，恰逢节点时左右相同，右侧权重为零。浏览器在超过两个时刻时仅显示节点总数和首尾，完整明细保留在运行历史。数据源的插值质量标志保持原值。

驱动 method JSON 的 `current_interpolations`、`history_interpolations`（含窗口序号及起止）和 `interpolation_endpoint_sources` 分别保存
目标/模型UTC、两端UTC/值/线性权重/结果/跨度/质量，以及两端原来源/哈希/修订。
原始缺测仍在excluded明细；派生来源使用`studio/tmd-omni-1min-window-linear`、
`derived,interpolated`与`interpolation_status=filled`，不会写回观测表。
有效计数表示原始有效分钟，补后的当前位仍为0，剔除计数为1；摘要新增
`current_interpolated_count`（按目标分钟去重）、`history_interpolated_count`（补缺窗口数）与
`interpolated_model_times_utc`（各参数实际使用补缺节点的模拟时刻，含位于两个节点之间的请求）。整窗插值时原始有效数仍为零。窗口、上限和端点质量要求见[TMD 缺测处理](MODEL_VALIDATION.md#tmd-缺测处理)。

## 密度标准差

`DensityField.density_std_kg_m3` 为可选字段，与密度同形状、单位 kg/m³，必须有限且非负。
`field_outputs`、NPZ 缓存与 NetCDF 变量名为 `density_std`，CSV/Parquet 和结果下载 NPZ
使用 `density_std_kg_m3`。它不属于中性组分数密度，参与结果数值哈希，旧制品缺字段时
读作 None。TMD 当前采用 MC Dropout 总体标准差（`ddof=0`），定义与使用限制见
[模型验证](MODEL_VALIDATION.md#tmd_resnetmodel)。

## 产品、采样与来源

| 来源 | 产品 ID | 原生记录周期 | 内容与时间标签 |
| --- | --- | --- | --- |
| NASA SPDF CDAWeb | `OMNI2_H0_MRG1HR` | 1 小时 | 近地太阳风、IMF、Dst、AE，以及在小时记录中重复发布的 3 小时 Kp、ap 和日 F10.7。源 UTC 标签为 `HH:30:00`，索引键为小时起点 |
| NASA SPDF CDAWeb | `OMNI_HRO_1MIN`、`OMNI_HRO_5MIN` | 1 分钟、5 分钟 | 弓形激波前沿时间平移后的太阳风、IMF、AE 和 SYM-H，保留产品 UTC 标签 |
| NASA OMNIWeb | `omni2_daily` | 1 日 | NASA 日产品的 1 AU 调整 F10.7，标记为该日 UTC 00:00 |
| GFZ Potsdam | `Kp`、`ap`、`Ap` | Kp、ap 为 3 小时，Ap 为 1 日 | GFZ 区间起点，处理状态 `def` 或 `pre`，保留原始状态 |
| GFZ Potsdam | `Fobs`、`Fadj` | 1 日 | 分别为观测和 1 AU 调整 F10.7。通过产品 ID 区分，缺少上游状态时标为 `unknown` |
| Kyoto WDC | `hour_dst`、`hour_ae` | 1 小时 | Best Available Dst、AE，源字段 `dstValue`、`aeValue`。源 UTC 标签为 `HH:29:30`，索引键为小时起点 |
| Kyoto WDC | `min_ae`、`min_asysym` | 1 分钟 | Best Available 分钟 AE、SYM-H，源字段 `aeValue`、`symHValue`。使用上游 UTC 整分钟标签 |
| Space Environment Technologies | `SOLFSMY.TXT`、`DTCFILE.TXT` | 1 日、1 小时 | 快照接口。前者为八项太阳指数及平均值，源报告时间 12:00 UTC，索引键为该日 00:00 UTC。后者为 24 个 UTC 整点 dTc |

OMNI 高分辨率产品（1 分钟或 5 分钟）用于环境展示与研究，其中 `OMNI_HRO_1MIN` 还直接提供 [TMD 分钟驱动](MODEL_VALIDATION.md#tmd_resnetmodel)。5 分钟或小时产品不能替代它。小时产品用于长区间查询和统计，日产品用于日太阳活动及模型驱动。必须保留产品标识及原始记录周期。GFZ 优先走官方 HTTPS/API，保留 definitive、provisional 或源提供的 nowcast 等状态、URL、下载时间及原始响应。Fobs 和 Fadj 可作太阳通量交叉核验。Kyoto 优先使用 Best Available，须用 HAPI `catalog` 和 `info` 确认产品 ID、参数名、单位和版本列。优先用已接入的 GFZ 提供日 Ap 与 3 小时 Kp/ap，Kyoto 的 `day_ap`、`hour3h_kp` 仅为旧方案候选，使用前须核实。可按研究需要扩充 ASY/SYM 的其他分量。

NASA 小时数据中的 Kp、ap、F10.7 保持源文件的小时记录分辨率。按 3 小时取地磁 ap 用 GFZ `ap` 产品，按日 Ap 用 GFZ `Ap` 产品。NASA 小时及日 F10.7 的调整约定见 OMNI 数据说明。Kyoto 小时 AE 的 HAPI 目录覆盖 1957-07 至 1988-01，其他时期应查询实际可用产品的覆盖。

- NASA HAPI 产品元数据的 `/info` 与数据一同快照保存。OMNIWeb 日表请求变量 50，对应调整至 1 AU 的 F10.7，单位 sfu。2026-12-14 复核的 [NASA 单日清单](https://omniweb.gsfc.nasa.gov/cgi/nx1.cgi?activity=retrieve&res=daily&spacecraft=omni2_daily&start_date=20250101&end_date=20250101&vars=50) 标为 `f10.7_index`。解析只接收一个 `omni2_daily` 日表，唯一选中字段为该名称或兼容名称 `Solar index F10.7`。产品、字段、列序不符或 UTC 日标签重复时拒绝入库。保留原文与转换说明，`999.9` 为填充值。引用及产品说明见 [OMNIWeb / SPDF](https://omniweb.gsfc.nasa.gov/)、[旧规范的 OMNI 数据说明入口](https://omniweb.gsfc.nasa.gov/omniweb/html/ow_data.html)、[OMNI 小时及日数据](https://omniweb.gsfc.nasa.gov/html/ow_data.html)、[OMNI 高分辨率](https://omniweb.gsfc.nasa.gov/ow_min.html)、[CDAWeb HAPI](https://cdaweb.gsfc.nasa.gov/hapi)。
- GFZ API 数据为 CC BY 4.0。引用 GFZ Potsdam、具体产品和下载日期。Kp 系列引用 DOI 10.5880/Kp.0001。[API 说明](https://kp.gfz.de/en/data) · [DOI](https://doi.org/10.5880/Kp.0001)
- Kyoto 的数据许可、引用和时间覆盖随 `/info` 保存。服务发布的版本代码 `Mm` 中，主版本 0 为实时或快速发布，1 为临时，2 为最终，次版本是该级别的转换批次。Dst DOI 10.17593/14515-74000，ASY/SYM DOI 10.14989/267216，AE 的引用按对应产品 `/info`。[Kyoto HAPI](https://wdc.kugi.kyoto-u.ac.jp/hapi/) · [HAPI 目录](https://wdc.kugi.kyoto-u.ac.jp/hapi/catalog) · [数据政策](https://wdc.kugi.kyoto-u.ac.jp/wdc/Sec3.html)
- SET 的 F10.7、S10.7、M10.7、Y10.7 及各自 81 日均值须独立管理，须核对官方文件更新、覆盖和权利。禁止用 F10.7 人工构造 S10.7、M10.7 或 Y10.7。SET 文件的公开 HTTPS 快照已用部分内容验证。太阳文件首部标出发行版与 `Ssrc` 规则，代码分别保留。SET 数据引用及再分发条件仍待确认，快照接口默认不在在线补齐目录。[NASA CCMC JB2008](https://ccmc.gsfc.nasa.gov/models/JB2008~2008/) · [SET 太阳指数](https://sol.spacenvironment.net/JB2008/indices/SOLFSMY.TXT) · [SET dTc](https://sol.spacenvironment.net/JB2008/indices/DTCFILE.TXT)

## 变量、单位与填充值

| 参数 | 统一单位 | 坐标或含义 | 已核对的源填充值 |
| --- | --- | --- | --- |
| `bx_gse`、`by_gse`、`bz_gse` | nT | IMF GSE 直角分量 | OMNI 小时 `999.9`，高分辨率 `9999.99` |
| `bx_gsm`、`by_gsm`、`bz_gsm` | nT | IMF GSM 直角分量。GSE 和 GSM 共用 X 轴，GSM Bx 复用源 Bx 数值并标为 `derived` | 同上 |
| `sw_speed`、`vx_gse`、`vy_gse`、`vz_gse` | km/s | 速度大小和 GSE 速度分量。分量来自高分辨率产品 | 小时速度 `9999.0`，高分辨率 `99999.9` |
| `proton_density`、`proton_temperature` | cm-3、K | 质子数密度和温度 | 密度小时 `999.9`，高分辨率 `999.99`。温度 `9999999.0` |
| `flow_pressure` | nPa | 流动动压 | OMNI `99.99` |
| `Dst`、`AE`、`SYM-H` | nT | 独立地磁指数 | Kyoto `99999`。OMNI 小时 AE `9999`，其余已接入 OMNI 地磁字段 `99999` |
| `Kp` | index | 行星 Kp，0–9。GFZ 保留十进制精度，OMNI 的 x10 编码转换为三分之一阶 | OMNI `99`，GFZ `-1` |
| `ap`、`Ap` | index | 3 小时 ap 与日 Ap。OMNI ap 源标 nT，保留幅值 | OMNI `999`，GFZ `-1` |
| `F10.7`、`S10.7`、`M10.7`、`Y10.7` 及各自 `_81d` | sfu | 太阳指数及 SET 发布的 81 天中心值，1 sfu = 10⁻²² W m⁻² Hz⁻¹ | OMNI F10.7 `999.9`，GFZ `-1`。SET 空值原样保留，数值占位符仍待确认 |
| `dTc` | K | SET 已计算的风暴温度修正量 | SET 数值占位符仍待确认 |

OMNI HAPI 以响应元数据中的数字填充值为准，按数值比较保留文本精度差异，原文如 `999.90` 可追溯。零值有效。空白、空值或 NaN 标记为 `missing`，源填充值为 `fill_value`，非有限或违反已声明物理范围的值为 `suspect`。这三类的标准值为 NULL。基础范围检查包含非负太阳通量/等离子体标量、Kp 0–9、ap/Ap 0–400。SET 日通量中由源标志明确说明为插值或邻值填补的样本标为 `interpolated`，保留其数值和来源。同步有效覆盖接受 `valid`、`derived`，源级别另存为 `definitive`、`provisional`、`quicklook` 或 `unknown`。这两个维度共同承载原规范要求的质量标记。采集层保留原值、原单位及转换规则。若提供缺口插值功能，须由用户明确允许，记录方法、区间和参数，默认禁止跨长缺口，禁止静默用零、前值或插值填补。当前采集层没有项目插值步骤。上游已插补值、射电暴替换值和模型定义的 dTc 连续小时取样有各自的来源和标记，`interpolation_status` 分别为 `filled`、`substituted` 和 `model_linear`。运行报告须说明是否使用了 provisional、quicklook 或插值数据。 [JB2008 时标](MODEL_VALIDATION.md#jb2008-驱动)

## 历史同步与覆盖

历史下载由独立的 [DataSynchronizationService](../src/thermodensity/data/synchronization.py) 编排。`Database` 启用自动补齐时执行以下流程，源特定支持按模型驱动文档核对。Automatic 原生下载不自动入项目历史库。 [模式与解析](ARCHITECTURE.md#驱动模式与解析)

1. Resolver 使用模型声明的必要驱动计算完整 UTC 窗口，包括时滞和平均所需的前后样本。例如，81 日中心平均需要中心日前后各 40 日，模型可能另需前一、前二或前五日的驱动。GUI 从模型取得窗口。
2. 查询本地观测与覆盖，按产品及参数识别缺口和需要刷新的近期 provisional/quicklook 区间。覆盖 Repository 对齐原生采样、按参数记录有效和缺失状态。项目同步合并待取区间并按产品请求上限分块。离线模式只查覆盖。
3. 受控下载并校验 HTTP 状态、大小、格式及时间范围。现有 Provider 在请求窗口可一并获取同产品的其他字段。原始响应以临时文件和原子改名存档，未通过校验的响应可关联任务错误。解析统一 UTC，按源规则将填充值转为 NULL/NaN 并记录质量。
4. 校验后事务入库，关联原始响应、观测修订与任务，更新覆盖和下载日志。完成后重新验证实际驱动覆盖与质量，缺失时报告参数和 UTC 区间并阻止模型计算。

Database 的来源字段 `refresh_status` 区分本次取样的检查状态。关闭同步、没有同步服务或只在本地寻找插值端点时记为 `not_checked`，不触发联网。经覆盖检查且无需刷新或刷新成功的观测记为 `fresh`。刷新后仍过期的观测记为 `stale_after_refresh`，同时保留 `stale` 质量标志。上次成功见到的时间单独记录为 `last_success_at_utc`。

OMNI 已归档的官方填充值计入 `missing`，不会当作有效观测。补全缺失只对尚未入库的时间点、
其他缺口及到期的近期数据发起请求。近期非最终填充值仍按刷新周期复查。首次缺失、质量可疑、
其他来源及手动全量更新的处理保持原样。同一时间其他字段触发下载时，仍会复核该产品全部返回字段。

批量同步按协议、主机和端口统计连续建连失败。达到最大尝试次数且至少连续失败两次时，
暂停本批对该入口的后续请求。HTTP 响应、读取超时和格式错误不累加建连失败。
每个产品仍检查已存覆盖和备用入口。受影响的任务保留失败原因，完全未发出请求时尝试数记为 0。
原始快照和旧修订保留。成功响应没有返回观测时，下载任务仍可追溯，批次单列“未返回观测”。

历史 definitive 数据默认不频繁重取。对近期非最终观测可按配置判断有效期，自动补齐只取缺失或需要刷新的区间。手动更新可请求指定的整段。每次下载保留原文件或可追溯快照。同一产品的相同响应共享归档内容，分别登记下载任务。新修订可以成为当前值，旧值及版本、处理级别、时间和来源继续保存。网络失败时保留已有数据并报告原因，任务可在 GUI 选择重试。若在线刷新后所需样本仍过期，来源对象须携带刷新错误、受影响 UTC 窗口和最近成功时间；默认质量策略拒绝本次模型调用，只有显式 `allow_stale` 才允许继续并保留警告。项目 HTTP 请求受超时、响应体大小、最小请求间隔、最大尝试次数和指数退避限制。 [配置字段](../src/thermodensity/core/config.py) · [操作指南](USER_GUIDE.md#本地数据中心)

## 数据根与归档

路径按配置解析，禁止硬编码本机绝对路径。GUI 与导出接口接受相对启动目录或绝对路径；项目内数据根在偏好和运行记录中保存为相对路径，根外目录保留用户给出的绝对位置。CLI 默认相对启动目录使用 `data/`，两者均支持 `THERMODENSITY_DATA_ROOT`。数据库位于该根的 `db/thermodensity.duckdb`。用 `raw/` 存原始响应和快照、`processed/` 预留规范化或 Parquet 快照、`cache/` 存可复用结果和清单、`orbits/` 存轨道原始文件、`orbit_inputs/` 存[验证输入和标定记录](#轨道验证输入和输出)、`perturbations/` 存扰动记录、`exports/` 放制品、`logs/` 放日志。可按来源、产品和输出格式组织子目录。 [目录与备份](USER_GUIDE.md#启动与数据目录)

## DuckDB 结构

下表列出截至 schema v10 的逻辑记录。字段可经视图、关联表或 JSON 归一化。读写通过 Repository，结构变化沿用前进式迁移并复验已有记录、修订和历史文件引用。 [迁移 SQL](../src/thermodensity/data/database/migrations.py) · [Repository](../src/thermodensity/data/repositories)

| 对象 | 主键与含义 |
| --- | --- |
| `schema_migrations` | 迁移版本、应用 UTC 时间 |
| `observation_revisions` | `revision_id`。观测自然键为 `source, product_id, cadence_seconds, time_utc, parameter`。保留标准值、单位和坐标系，源时间/值/单位/标志、转换规则、质量、处理级别、源版本及入库和再次见到时间 |
| `current_observations` | 自然键下优先选择最高处理级别，再按 Kyoto 可排序版本号和最新入库修订选择。最终数据中的空值仍保留为缺口 |
| `omni_observations` | OMNI 当前宽视图，键为 `time_utc, product_id, cadence_seconds`。字段含 GSM 和 GSE 各三维磁场（`bx_gsm_nt`、`by_gsm_nt`、`bz_gsm_nt`、`bx_gse_nt`、`by_gse_nt`、`bz_gse_nt`）、`sw_speed_kms`、`vx_gse_kms`、`vy_gse_kms`、`vz_gse_kms`、`proton_density_cm3`、`proton_temperature_k`、`flow_pressure_npa` 和可用的 `dst_nt`、`ae_nt`、`sym_h_nt`、`kp`、`ap`、`f107_sfu`，以及 `ingested_at_utc`。逐字段质量和文件 ID 分别在 `quality_by_parameter`、`source_file_by_parameter` |
| `space_weather_indices` | 指数当前长视图，`index_name` 为规范参数名，至少覆盖 F10.7、S10.7、M10.7、Y10.7、Ap、ap、Kp、Dst、SYM-H、AE。保留 `time_utc`、`value`、`unit`、`cadence_seconds`、`source`、`product_id`、`processing_level`、`version_code`、`quality_flag`、`ingested_at_utc` 和快照关联 |
| `raw_files`、`download_job_files` | SHA-256、大小、相对路径、原始 URL、ETag、Last-Modified 和首次记录的下载时间。任务关联数据、HAPI info 及重试中已收到的响应 |
| `download_jobs` | `job_id`。产品、区间、起止、状态、尝试次数、结果行数、错误，文件位置经 `download_job_files` 查询 |
| `coverage_checks`、`dataset_coverage` | 检查 ID、产品和参数、检查时刻和区间。连续区间为 `available`、`missing` 或 `stale`，带有区间内观测最近成功见到时间 |
| `orbit_runs` | schema v6，按运行 UUID 索引名称、状态、创建时间、初始历元、实际终点和清单。完整轨迹见[轨道科学文件](#轨道科学文件) |
| `result_trash` | schema v7；`kind` 为 model/orbit、原始 `run_id`、`deleted_at` UTC，联合主键；只控制列表可见性，恢复移除标记，保留原科学文件及关联 |
| `orbit_run_creations` | schema v9；`run_id` UUID 主键、`created_at` UTC；最小创建台账，按本地日统计默认名序号，改名/恢复不重复计数，彻底删除仍保留 |
| `result_purges` | schema v8；`kind`、`run_id`、`purged_at` UTC，联合主键；彻底删除的最小墓碑，禁止恢复；不用于推断运行的原创建日期 |
| `density_results` | v10 起按运行 ID 保存组 ID、类型、创建时间、模型次序和剖面参数。时序及剖面数值为压缩 NPZ 二进制，网格复用已有缓存。迁移时仅按任务归组有输出路径的成功网格。 |
| `model_runs`、`model_run_inputs` | 模型名称、版本、UTC、高度、网格分辨率、输入哈希、耗时、状态、输出路径、实际驱动及证据，详见 [模型运行追溯](#模型运行追溯) |
| `model_run_artifacts` | 关联运行 ID 和制品路径、格式、SHA-256。比较制品关联两条运行 |
| `app_settings` | 设置逻辑记录应可保存界面、数据更新、默认网格及路径。现有表预留 `key`、JSON `value` 及 `updated_at_utc`，界面实际偏好由用户级 `preferences.json` 管理，运行配置由环境和配置对象管理 |

逻辑键中的时间为 DuckDB `TIMESTAMPTZ`，连接时区固定 UTC，查询窗口使用半开区间 `[start, end)`。快照按数据源、产品和 SHA-256 归档在数据根目录的 `raw/`。同一自然键同一处理级别的连续重复观测只更新最近见到时间。更正、状态晋升或同级修订回退保留历史。版本级别、产品及修订的具体取值可用 `DataService.query_dataframe(..., revisions=True)` 查询。

## Phase 2 模型运行

Schema v2 复用 `model_runs` 和 `model_run_inputs`。一次广播请求的完整 UTC、位置、高度和模式存储在 `request` JSON。兼容列 `time_utc` 和 `altitude_km` 指首样点，`grid_resolution_deg` 在点计算中为空。驱动数组和标签分别记录在 `actual_driver_values`、`driver_time_tags`，观测修订、来源 URLs、哈希和质量在 `source_records`。 [运行追溯](#模型运行追溯)


## 全球计算记录

从 DuckDB schema v3 起，`model_runs` 增加任务 ID、缓存键、原始缓存 run_id 和 NPZ 文件 SHA-256。 `model_run_artifacts` 保存每次运行的制品路径、格式和文件 SHA-256，比较制品关联两条运行。全球规则网格和实际驱动的精简格式见 [模型运行追溯](#模型运行追溯)。

### 时变剖面运行

**长剖面存储**　对于两轴均大于 1、含 4,096 至 200,000 点的二维请求，若 UTC 每行完全相同且坐标和高度各行完全相同，`request.section_broadcast` 记录 `version=1`、原始 `shape=[时间数,位置数]` 和两个驱动名称列表。UTC 存一列，三个空间字段各存一行。`actual_driver_values` 和 `driver_time_tags` 分别列出能按位置精确重复的二维标量值或时标，各存一列。位置有差异的字段、向量和独立标签轴保留全量。直接读取 SQL 时须按清单还原，不能假定磁盘数组已展开。

仓库层读取时先校验版本、维度上限、行列及驱动清单，再逐点还原。完整读取还按原始展开数组重算 `input_hash`。启动预览只取请求和输出，加载驱动时再验输入。旧记录、表结构、哈希算法和新版导出格式均不变。使用整改前的 5.1.2 读取新版剖面时，CSV、NPZ 仍是逐点数据，旧版导出的 JSON 中 `record.request` 和驱动字段沿用磁盘广播形状。需要完整矩阵时使用新版导出。

`SectionTimeSeriesRequest` 的一次运行保存为普通广播请求，不进入全球网格缓存。`model_runs.request` 含完整 `(time, latitude)` 或 `(time, longitude)` 坐标、固定经度或纬度、高度、驱动模式、质量策略和模型选项；`grid_resolution_deg`、`cache_key` 与输出路径为空。`model_run_inputs` 按上述规则保存每个时刻实际使用的驱动值，时标仍为模型声明的原始 UTC 标签。恢复时使用 `result_hash` 校验所有数值输出，驱动曲线来自运行时存储的实际输入。

### 平静参考运行

扰动面板的参考运行是一次独立的 Manual 运行，与当前结果共用完整 UTC 轴、高度和空间坐标，差别只在驱动：请求的 `driver_mode` 为 `manual`、`driver_interpolation` 为 `step`、`synchronize` 为 `false`，`model_options` 中的 `storm_interp` 还原为 `storm`。`model_run_inputs` 为每个实际参数保存常量数组，形状为该参数在模型时标上的广播宽度（向量驱动保留尾轴），标签由模型声明的 `expected_tags` 给出。

常量来源分两类。独立参数由用户填写。模型在 `DriverRequirement.quiet_reference_from` 中声明为派生的参数不单独索取，而是整列取源驱动的同一常数：NRLMSIS 的 `ap_history` 取自 `Ap`，六个分量完全相同，表示该时段稳定的平均活动水平，而不是实际观测到的 3 h 历史；这类分量在面板上只说明推导关系，其来源版本记为 `manual constant from Ap`。派生值仍写入 `model_run_inputs`，可据参考运行的 `run_id` 复查。

来源对象固定为 `data_source=user`、`product_id=quiet-reference`，`source_version` 对独立参数为 `manual constant`、对派生分量为 `manual constant from <源驱动>`，`quality_flags` 为 `synthetic`、`not_predicted`、`not_interpolated`，`interpolation_status=none`、`prediction_status=not_predicted`。这组标记说明该值由用户给定、既非观测也非预报，同时避免被缺测、预测与插值策略拦截；它不表示数据可信度，不得当作观测证据引用。

Δρ = 当前结果 − 参考结果，要求两者形状、UTC 轴、空间坐标与模型一致。TMD 还须满足[随机采样配对条件](MODEL_VALIDATION.md#tmd_resnetmodel)。Δρ 的最小值、最大值、均值、中位数与 RMS 用于面板表格、诊断文案与多模型比较。Δρ 按源运行 ID 保存在数据根的 `perturbations/` 下，可跨会话读取，也可随[面板数据下载包](#面板数据下载包)导出。Δρ 自身不写入 `model_runs` 或网格缓存。参考运行按普通 Manual 运行登记，可凭面板中的 `run_id` 复查常量与来源。面板只使用与当前源运行及坐标指纹匹配的记录。

### 扰动值记录

`perturbations/` 下每条记录由 `<key>.json` 与其 `array` 指向的一个数组组成。新数组名为 `<key>.<32 位十六进制随机标识>.npy`，旧版 `<key>.npy` 仍可读取。将源运行 ID、模型 ID、结果类型依次用 NUL 字节分隔，键取 UTF-8 字节的 SHA-256 十六进制前 32 位。清单字段如下。

| 字段 | 含义 |
| --- | --- |
| `version` | 记录格式版本，当前为 1 |
| `key` | 记录键，须与文件名一致 |
| `model_id` / `model_name` | 计算该 Δρ 的模型 |
| `source_run_id` | 当前结果（被减数）的运行 ID |
| `reference_run_id` | 平静参考运行的运行 ID；缺失时记 `null`，不伪造 |
| `kind` | `series` 或 `section` |
| `shape` | Δρ 数组形状，须与源结果一致 |
| `axis` / `fixed` / `resolution_deg` | 剖面记录的方向、固定坐标与分辨率；时间序列为 `null` |
| `created_at` | 保存时刻（UTC） |
| `fingerprint` | 源结果的模型、结果类型、UTC 轴与全部坐标的 SHA-256 |
| `inputs` | 实际使用的常量驱动（名称、单位、范围、值、`derived_from`） |
| `stats` | 最小值、最大值、均值、中位数与 RMS |
| `array` / `array_sha256` / `array_dtype` | Δρ 数组文件名、SHA-256 与 `float64` |

写入时持有工作区锁。先写入并验证独立的新数组，再原子替换 JSON 清单。清单发布后才清理已核验归属的上一份数组。中断遗留的新数组不作为有效结果。备份创建、核验和恢复均检查清单与数组的关联、哈希、类型、形状及数值有效性。显示时还核对源运行及坐标指纹，失配时保留文件并给出原因。切换数据根后只读取新根下的记录。

## 模型运行追溯

调用成功返回 `DensityField.run_id`。运行期失败的异常带 `run_id`，已识别模型的失败记录与计算完成记录均可用 `service.history.get(run_id)` 查询。输入构造失败及未知模型在调用入口拒绝。

`model_runs` 记录完整广播请求、模型及包版本、源码 checkout 或构建时固化的 Git commit、驱动模式、Provider、质量策略、执行耗时、状态和输入/结果 SHA-256。旧有标量时间/高度列使用第一个样本，完整坐标由请求 JSON 保存。Phase 2 结果为内存对象，结果哈希对广播形状与 SI 数组内容计算。项目从 Git 构建时将提交哈希写入 sdist 与 wheel。脱离 Git 且缺少构建修订文件的副本，提交哈希为空。

`model_run_inputs` 保存每个实际参数的值、单位、标签、计算方法及来源对象。运行行承担 `driver_mode`、`provider_id`、`provenance_status`。输入行的 `actual_driver_values`、`driver_time_tags`、`quality_flag`、`source_records` 保存实际值、时标、质量和来源；Database 来源按实际参数过滤，日 F10.7、81 日均值等各自只携带参与该值的修订 ID。来源证据涵盖 `driver_source`、`source_url`、`source_file`、`source_version`、`file_hash`（文件 SHA-256）、质量标识、`interpolation_status`、`prediction_status`、刷新错误、过期窗口及最近成功时间，具体字段见 [来源对象](../src/thermodensity/core/schemas.py)。DuckDB 模式保留对应的观测修订 ID。数据根据模式独立解析。

Automatic 来源能力不足和手工未提供证据时标记 `partial`。Database 的 `complete` 表示实际输入和本地修订可追溯，仍可能包含上游未发布的质量或版本。失败且尚未解析驱动时标记 `unknown`。时间标签均为 UTC。

复现时应能找回完整 SimulationRequest、模型和第三方包版本、软件 Git commit、实际来源及版本和质量、输入和输出哈希及运行耗时。相同模型版本、时空、网格和驱动应尽可能复现相同结果。平台或编译器引入的数值差异以实证确定并记录容差。 [固定基准](MODEL_VALIDATION.md#固定基准密度误差)

### 控制台溯源摘要

页面上的「查看模型实际驱动、来源与质量」与运行历史详情读的是数据库记录的摘要投影，不是原始记录：标量字段（`run_id`、模型及版本、模式、Provider、质量状态、时间、高度、哈希与输出路径）原样保留；`request` 中的 `time_utc` 只留 `count`/`first`/`last`，`altitude_km`、`latitude_deg`、`longitude_deg` 只留 `count`（元素总数，含空值）、`valid`（有限数值个数）、`min`、`max`、`median`；`inputs` 每个驱动的 `actual_driver_values` 与 `driver_time_tags` 同样摘要，并额外给出嵌套 `shape`（最多 3 维，标量驱动为 `[]`），`source_records` 最多保留 8 条、超出以 `{"omitted": n}` 明示。摘要记录带 `per_point_arrays: "summarized"` 与说明文案。

摘要不等于原始数据：逐点数组仍只存在于 `model_runs.request`、`model_run_inputs` 与导出文件中，需要逐点核对时必须打开运行历史详情或导出结果。摘要的目的是让页面不再因 41 MB 级别的 JSON 与随之而来的文本节点布局阻塞而假死；省略是显式的，不会被当成缺测或插值。

### 全球网格与科学文件

从 schema v3 起，`model_runs.request.grid` 保存纬度与经度两条轴、角分辨率、坐标定义和维序。已归一为 UTC 的单一时刻和几何高度沿两轴广播。 `model_run_inputs` 中每种驱动只保存当次实际使用的一份标量或向量及其时间标签，标签数可以与数值个数不同。每个来源的文件 SHA-256、数据修订和质量仍可查询。旧广播行使用原来的逐点请求结构。

- `task_id` 连接同一次多模型请求，每个模型有自己的 `run_id`。状态包括 `success`、`cache_hit`、`cancelled`、`failed`。命中行的 `cached_from_run_id` 指向计算并保存缓存的运行。
- `input_hash` 覆盖完整请求，包括分块大小。网格缓存键包括模型及版本、软件与计算源码版本、UTC、高度、网格、模型选项、实际驱动、来源、修订和质量。普通网格可跨分块大小复用。构建修订也参与[缓存键计算](../src/thermodensity/services/simulation_service.py)，切换提交后即使科学输入相同也可能需要重新计算。驱动时间插值在 `minute_linear` 和 `linear` 时进入缓存键，`step` 兼容旧键。
- [TMD 随机网格](../src/thermodensity/services/simulation_service.py)的键还纳入 `stochastic_run_id`、`weights_sha256`、`chunk_size` 和缓存策略。相同种子与输入的新任务仍重新计算，原运行的 NPZ 可校验后重开。[随机采样](MODEL_VALIDATION.md#tmd-输出与随机性)中的推理批量上限 `max_batch_rows` 与网格分块大小 `chunk_size` 分别记录。
- `model_runs.request` 的 `driver_interpolation` 记录本次取值，缺省视为 `step`，旧记录不含该字段时按 `step` 读取。NRLMSIS Database 启用 `linear` 时，F10.7、81 日均值、日 Ap 及启用的 3 小时 ap 历史均标记 `interpolation_status=time_linear`，并保留原始 `quality_flags`。两端的日均值分别按完整的 81 日居中窗口计算。阶梯取样保留原始的 `none` 或 `filled` 状态。
- NRLMSIS Automatic 线性取样只对非零权重的后继节点要求有效值。缺少后继节点时拒绝计算，即使上游返回的数值恰好等于前一个样本。使用已发布的中心均值时，来源时间标签仅列出 CSV 中存在的日记录，贡献样本质量仍为部分可追溯。
- `result_hash` 是按变量名称排序，对变量名、形状及小端 float64 数组按 C 顺序计算的 SHA-256。时空和来源通过请求另行核对。 `output_sha256` 是 `output_path` 的 NPZ 缓存文件 SHA-256。 `model_run_artifacts` 各行保存实际 NetCDF、CSV、Parquet、PNG 或 JSON 文件路径和文件 SHA-256。
- 运行元数据包括软件与模型包版本、Git commit、计算源码 SHA-256、关键数值依赖版本、引用和许可状态。网格缓存由内容及其原始成功记录共同确认。损坏文件会重算，旧记录保留当时的校验和。
- NetCDF 至少使用 `(time, altitude, latitude, longitude)`，当前 schema 为 1.0，时间编码为自 UTC 1970-01-01 起的整数微秒。包括 `density`（`kg m-3`）、模型支持的 `temperature`（K）和组分数密度（`m-3`），以及 `model_id`、`model_version`、`grid_resolution`、`input_quality` 和 `source_metadata`。全局元数据须含软件名称及版本、模型代码和包版本、UTC、高度、坐标定义、数据来源、实际驱动及时标、运行耗时、创建时刻、引用和结果 schema 版本。当前实现用文件属性及全局 `run_metadata` JSON 表达，来源与输入另存于 `source_metadata`。 [NetCDF 实现](../src/thermodensity/export/netcdf.py)
- CSV 每个格点一行，至少包含纬度、经度、密度、模型、UTC、高度，当前使用 `latitude`、`longitude`、`density_kg_m3`、`model`、`time_utc`、`altitude_km` 字段，并带运行 ID、软件及驱动摘要。Parquet 含完整运行 schema 元数据。 [表格实现](../src/thermodensity/export/tables.py)
- `summary.json` 记录本次各运行及其他制品 SHA-256，摘要自身的文件 SHA-256 可从 DuckDB 查询。差异制品通过两条制品记录关联 A 与 B，两模型各自保留实际驱动。 [Phase 3 验收](ACCEPTANCE.md#phase-3-全球网格与导出)

### 历史运行

全球重跑沿用原请求的 UTC、几何高度、网格和模型选项。若 TMD 原请求未指定 `batch_rows`，而记录中有实际的 `max_batch_rows`，则[按该值重跑](../src/thermodensity/services/history_service.py)。Database 按当前下载策略解析驱动，Automatic 使用模型自身的来源和缓存。重跑产生独立 `run_id`，请求 JSON 内的 `rerun_of` 指向原运行。`driver_revision_changed` 对照参数值、时标、方法、质量及来源记录。原运行缺少驱动证据或新运行未解析出驱动时，该字段为 null。Manual JSON 保存原文件路径和字节 SHA-256。历史重开使用已保存的驱动元数据、结果缓存和哈希校验。

### Phase 5 迁移与恢复

DuckDB schema v4 扩展项目下载状态。用户取消保存 `cancelled`，进程退出后受控重开时将剩余进行中的任务标为 `interrupted`。迁移保留原下载任务、状态、时间、响应关联、观测的原始标签与修订 ID。schema v5 为历史结果增加输出可用状态和缺失原因；迁移保留旧运行的 owner、路径和 SHA-256。旧字节已经丢失时标为不可恢复，不改写为新制品。

备份清单记录 DuckDB schema、软件版本、归档相对路径、大小、SHA-256、原数据根以及根外文件引用。轨道及扰动文件是否已归档以清单为准，旧备份可能缺少这两类文件。恢复时运行 ID、原始驱动来源和原哈希随数据库保留。历史显示在当前数据根解析后的 NPZ 与导出路径。文件核验针对原始字节。对旧 macOS 卷合并存储但记录为不同大小写的 `Ap` 与 `ap` 路径，清单保存对应关系，必要时在恢复卷补建路径。模型来源仍显示原产品 ID 与时标。

历史重开要求已成功登记的缓存、正确的初始运行关联、网格及哈希。导出摘要的发布在制品事务登记之后完成。已校验的恢复保留原 NPZ，历史读取无需调用上游或复算。根外 Manual JSON 需要单独按原 SHA-256 保存，文件缺失时仍可查历史实际驱动并加载已归档结果。[备份指南](USER_GUIDE.md#备份和恢复)

## 轨道科学文件

轨道 `manifest.json` 的 v1 `sha256` 表须覆盖 `trajectory.nc`、`request.json`、`spacecraft_snapshot.json`、`environment_snapshot.json`、`eop_snapshot.json` 和 `diagnostics.json`。快照声明标定或目录存在标定文件时还须覆盖 `calibration.json`。每项为同目录普通文件的 64 位小写十六进制 SHA-256。发布和科学读取均逐项核验，拒绝缺项、错值、链接或未知版本。无版本旧清单只有具备完整 v1 证据才可读取。校验能发现不一致，不能证明文件来源。

新轨迹的 `drivers_json` 继续保留各参数的 `value`、`unit`、模型 `time_tags`、`source_ref` 与 `quality`。新增 `quality_scope` 指明质量标记适用范围。

- `point` 表示当前 UTC 的参数汇总。可精确追溯的快照附 `source_indices`，指向 `environment_snapshot.json` 中 `environment_snapshot.snapshot` 同名参数的 `sources` 零基下标。向量的 `component_quality` 按 `value` 顺序给出各分量的标记。Manual 输入保留用户声明来源。
- `window` 表示只能确认整窗标记。例如来源只给出整文件质量、缺少时间标签或补缺涉及窗口外邻点。旧轨迹缺少范围字段时按未记录处理，保留原值。详见[驱动冻结与取样](ORBIT_DYNAMICS.md#卫星和环境)。

TMD Database 的 `environment.tmd_driver_interpolation` 记录沿轨取样选择。
两种线性模式均在 `drivers_json._tmd_minute_sampling` 记录相邻整分钟，全部驱动线性插值还在
`_tmd_solar_sampling` 记录相邻 UTC 零时。各自含 `left_utc`、`right_utc` 和右端权重 `right_weight`。恰逢节点时两端相同，右端权重为零。驱动取样的 `time_linear` 标记与
[缺测补齐](#tmd当前分钟补缺审计)的来源、质量标记分别保留。

单轨轨迹响应和导出 CSV 在原始标量外附三列，单位 m。`cumulative_semimajor_drop_m` 和
`cumulative_drag_semimajor_drop_m` 分别为 `total_semimajor_change_m` 和
`drag_semimajor_change_m` 取负。`cumulative_altitude_drop_m` 为运行首样本的 WGS84 椭球高减当前值。
分页或限定时间窗不重置基准。原始 NetCDF 保留原有带符号的变化量。

轨道文件、坐标、单位、缺失值、来源、哈希、状态和恢复规则集中定义在 [轨道动力学](ORBIT_DYNAMICS.md#文件比较与服务)。每个 UUID 运行对应独立目录，展示改名可调整目录名而不改变科学文件；trajectory.nc 按 sample/component 保存完整精度数据及 UTC、连续 TAI 秒。可选物理量与退化角缺失为 NaN，JSON 接口转 null，CSV 留空，禁止替零。DuckDB schema v6 的 orbit_runs 只承担检索，旧观测/模型表保留。轨道不复用全球网格同形校验。

`name` 是可编辑的完整模拟名；`model_name` 是用于存储标签的模型名称，未计算密度
时显式标记。`storage_name` 是模拟名、实际起止 UTC、模型和完成标签的安全文件名。
`display.json` 仅保存当前名称，不在原科学 sha256 清单内；原清单和原输入不随改名
改写。历史 API 另给 next_name，按当前工作区全量运行历史生成下一个 Run 序号。

## 面板数据下载包

`exports/results/<UUID>.zip` 由后台任务创建，经 `/api/results/download?id=<UUID>`
下载；先写 partial，成功后原子更名。每个密度模型有 `result-N.csv`、`.npz`、`.json`：
CSV 按原数组 C 顺序展开，NPZ 保留原维度；UTC 字符串、经纬度、km 高度、kg/m³
密度及可用的 K 温度、m⁻³ 物种数密度均保留，数值缺测仍为 NaN。
JSON 保存形状、单位、原运行记录和计算元数据；非有限 JSON 值为 null。
`derived-and-drivers.json` 保存完整实际驱动时序、已存扰动 Δρ、参考运行和常量，
以及显式 A/B 对齐后的三种比较差值及公式、单位、屏蔽原因。不对齐时保存原因与
两组原数组，不插值生成差值。JSON 数组同样保留原维度。

环境浏览下载包保存 `observations.csv` 的本次查询全量记录、原 UTC、单位、
质量及来源列，不受表格 1000 行或图形采样影响。轨道下载仍沿用
[轨道科学文件契约](ORBIT_DYNAMICS.md#文件比较与服务)。图片 PNG 下载是当前
显示图像的快照，数值分析应使用原始数据包。


## 轨道验证输入和输出

以下 CSV 采用 UTF-8、逗号分隔、严格表头，时间为带时区的 UTC 文本，最多六位小数。行按时间严格递增、等间隔，拒绝缺列、非有限值、重复、内部断档和外推。单次导入原始文件合计上限 128 MiB，CSV 至多 200 万行。参考状态和密度需声明相同的卫星编号，各自记录来源、版本和用途（观测、数值参考、合成）。

| 输入 | 表头或格式 | 解释 |
| --- | --- | --- |
| 位置和速度 | `time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s` | GCRS 或 ITRS，m 与 m/s，间隔 ≤120 s，位置和速度用三次 Hermite 取样 |
| 精密星历 | SP3-c/d V，可 gzip，最多 256 份 | 三字符卫星编号，地固 CTS、ITR、IGS 或 IGb 系列，GPS 或 UTC，原生 P 为 km、V 为 dm/s。按[首行第 47–51 列](RELEASE_RIGHTS.md#轨道验证资料)识别参考系，各文件的参考系、时标和步长须一致。合并后保留原始步长（≤120 s），解压合计上限 128 MiB，至少 8 个节点。禁止缺失 P/V、机动或预测标记。重叠时优先取较靠近弧段中心的记录，同距取先上传者，合并后用七次样条分别取位置和速度 |
| 沿轨密度 | `time_utc,density_kg_m3` | 严格正值，kg/m³。观测反演选择 observation，数值参考 numerical，合成 synthetic。后两类只用于假设验证 |
| 地球定向 | `time_utc,dut1_s,xp_arcsec,yp_arcsec` | UT1−UTC 为秒，极移为角秒，最多 4096 个样本，注明是否含预报值。两端须各多覆盖 0.5 秒 |
| 重力场 | 原始 ICGEM `EGM96.gfc` | 仅接受[指定文件版本](RELEASE_RIGHTS.md#轨道验证资料)，按原字节核验 SHA-256 |

工作区 `orbit_inputs/` 按 SHA-256 保存输入和完整标定记录，`fit-<摘要>.json` 供选择器读取。配置用 `forces.egm96`、`environment.series`、`spacecraft.calibration` 和 `assessment` 按需引用。EOP 样本随配置冻结。沿用标定的运行附 `calibration.json`，含标定条件、参考文件摘要、尺度、灵敏度、取样范围、拟合前后残差、代码及版本。单轨导出不打包第三方输入文件，重跑需要同一工作区中的原始输入或重新导入相同字节，以及对应的标定记录。

验证轨迹另存 `reference_distance_m`、`reference_radial_m`、`reference_along_m`、`reference_normal_m`、`reference_height_difference_m`、`reference_semimajor_difference_m`，单位均为 m。差值取模拟减参考，距离取范数。验证 JSON 保存组编号、参考来源、运行编号、时间与误差摘要。连续检验曲线最多抽取 500 点，每日重置只在汇总中保留每段首尾点，完整序列见各轨迹文件。

## 轨道环境输入 CSV

密度和轨道共用 CSV v1。下载 ZIP 内每份 CSV 配有同名 `.README.txt`，按列给出物理意义、单位、范围、时间窗与合成示例。MSIS 当日 Ap、ap历史数组、JB2008、TMD 分别为 4、10、10、59 列，含 UTC。只上传解压后的 CSV。

UTF-8 可带 BOM，每份上限 16 MiB、300,001 个数据行和 120 万个驱动单元格。首列 `time_utc` 须带时区，转换成 UTC 后严格递增。允许非等间隔节点，空单元格表示本列无节点。拒绝重复、倒序、整行无驱动值、空列、非有限值、缺测码、越界值以及不完整或额外字段。

各物理量和每个数组分量各有独立的有效时间轴。共同覆盖区间为所有列首节点最晚时刻至所有列末节点最早时刻。命中节点取原值，否则在该列相邻有效值之间按 UTC 经过时间比例在原单位下线性插值。不外推、不补零、不沿用末值。

| 用途 | 模板行和使用规则 |
| --- | --- |
| 全球网格 | 预填一行。单节点必须精确命中请求时刻 |
| 定点时序和剖面 | 预填含终点的请求时间轴。按列取样后，剖面同一时刻沿空间轴广播 |
| 轨道模拟 | 预填初始和结束时刻。每列至少两个节点，须覆盖传播全程 |

字段为模型 DriverRequirement 的名称加单位，
例如 F10.7 (sfu)、Ap (index)、dTc (K)；宽度大于 1 时逐列写 ap_history[0] (index)
至 ap_history[5] (index)。必需字段齐全，可选向量须全部提供；daily 模板不含 ap 历史。

序列轴是模型请求 UTC，数值已经应用模型定义的滞后、平均和历史组合规则；这些
规则按[各模型的输入契约](MODEL_VALIDATION.md#模型与驱动速查)准备，导入时不会再次应用。
[TMD 合成示例](examples/tmd_resnet_orbit_synthetic.csv)含 59 列，分别为 UTC、两个太阳标量和八组七分量向量。向量顺序与延迟见 [TMD 驱动](MODEL_VALIDATION.md#tmd_resnetmodel)。
JB2008 的 dTc 节点为整数 K，按[半入规则](MODEL_VALIDATION.md#jb2008-驱动)在插值后舍入。模板中的 REPLACE_WITH_VALUE 占位符必须替换。
预览返回各列有效节点数 `nodes`、共同覆盖 `coverage`、各列插值次数 `linear_counts` 与合计 `interpolated`。轨道预览只统计首尾，输出点的 `drivers_json` 按分量记录实际 `sampling`。
密度新记录的 `manual_source.sampling=linear` 对应来源的 `interpolation_status=time_linear`，与上游填补标记 `filled` 分开。历史密度请求缺少 sampling 时按原精确匹配读回。旧轨道配置按分量保留原 `step` 或 `linear`，包括原先仅分钟驱动线性的组合。
原字节 SHA-256 与来源标签保存在每个分量的 Parameter 中，
完整配置随运行冻结。`environment.manual_csv` 保存格式、文件名、摘要和用途是否主动声明，`scenario`、`source`、`issued_at`、`valid_start`、`valid_end` 保存实际采用的声明。密度四种输出均在请求的 `manual_source` 和各参数来源中保存原件与声明。未声明用途时 `scenario` 为空，按情景处理。预报标记为 predicted，来源质量仍为 unknown。

提交运行时把原件按字节摘要归档至 `raw/manual/<sha256>.csv`。重跑网格时按原模型和选项重新解析并核对摘要，轨道使用冻结序列。临时上传标识不写入记录。


## 轨道逐圈统计

页面下载与 ZIP 中的 `orbit_averages.json` 共用 [时间平均方法](ORBIT_DYNAMICS.md#逐圈时间平均)。
`schema_version=3` 保留顶层逐圈 `rows`，新增 `daily.rows`。两组各自带
`units`、`complete_count` 与 `warnings`，损失分别以 m/orbit 和 m/day 表示。

| 字段 | 含义或单位 |
| --- | --- |
| orbit 或 day、complete | 从 1 开始的圈或 UTC 自然日序号，是否完整。首尾部分区间仍保留 |
| start_s、end_s、elapsed_s、duration_s | 相对历元 SI 秒，elapsed_s 为区间中点 |
| start_utc、end_utc、time_utc | 起止和中点 UTC |
| mean_semimajor_axis_m、mean_altitude_m | 平均密切半长轴、平均 WGS84 椭球高，m |
| mean_drag_semimajor_change_m | 累计阻力半长轴变化的时间平均值，m |
| mean_semimajor_drop_m、mean_altitude_drop_m | 相邻半长轴均值、椭球高均值的损失 |
| mean_drag_semimajor_drop_m、mean_drag_reference_height_drop_m | 相邻累计阻力半长轴变化均值的损失、对应参考高度损失，二者相等 |
| previous_orbit 或 previous_day | 平均椭球高损失使用的上一区间序号，无有效对照为 null |
| mean_longitude_deg、mean_latitude_deg | 平均经度（圆均值）、平均纬度，度 |
| mean_density_kg_m3、mean_density_std_kg_m3 | 密度和成员标准差各自的时间平均，kg/m³ |
| mean_drag_acceleration_m_s2、mean_cumulative_drag_delta_v_m_s、mean_drag_work_j_kg | 阻力加速度、累计 Δv、累计比功的时间平均，m/s²、m/s、J/kg |
| mean_relative_speed_m_s、mean_period_s | 相对大气速度和瞬时周期的时间平均，m/s、s |
| max_sample_gap_s、undersampled | 涉及的最大原始样本间隔和稀疏标识 |
| source_count、source_sha256 | 完整有效样本数、原轨迹文件哈希 |

损失按上一相邻完整区间的均值减当前均值计算，下降为正。每个字段独立判断缺测。
原 v2 的相邻圈高度差定义保留，v1 相对首圈的 `mean_altitude_change_m` 和 `reference_orbit`
不再输出。已有下载仍按当时的版本解释。完整标志和圈界来自原运行 diagnostics，日界按 UTC 零时确定。

派生缓存 `orbit_averages.cache.json` 首次读取时原子写入运行目录，包含 cache_version、
sources（原 manifest 科学文件 SHA-256 集）、result_sha256 和 result（上述 schema v3）。
缓存为可重建数据，不修改原科学文件及其哈希；来源/版本/内容失配时由完整轨迹重建。
缓存随运行改名、回收和恢复，彻底删除时一起移除；ZIP 只导出统计结果，不导出缓存封装。
