# 模型验证

## 模型与驱动速查

下表按[注册表](../src/thermodensity/models/registry.py)和各适配器的元数据列出密度计算入口。高度为 WGS84 几何高度，轨道传播还须满足[积分与停止条件](ORBIT_DYNAMICS.md#力与积分)。

| 模型 | 高度（km） | 默认模式 | 其他模式 | Database 输入 |
| --- | --- | --- | --- | --- |
| [NRLMSIS 2.1](#nrlmsis-21-驱动) | 0–1000 | Automatic | Database、Manual | GFZ 日 Fobs、日 Ap，暴时另需 3 小时 ap |
| [JB2008](#jb2008-驱动) | 90–2500 | Automatic | Database、Manual | 显式入库的 SET 太阳指数与 dTc |
| [TMD_ResNetModel](#tmd_resnetmodel) | 300–460 | Database | Manual | OMNI 分钟 SYM-H、AE、IMF、太阳风和日 F10.7 |

三者均处于实验阶段。TMD 缺权重或后端时显示 `unavailable`，不支持 Automatic。[DTM 各变体](#dtm-验证)尚未开放计算。沿轨输入与普通密度任务的联网及冻结方式见[沿轨模型能力](#沿轨模型能力)。

固定输入与独立参考用于核对接口、单位和数值。NRLMSIS 2.1 与 JB2008 在 v1.0.0 的固定基准回归及后续[原版内核对照](ACCEPTANCE.md#400-官方内核对照复核)各有适用范围。[D.7](ACCEPTANCE.md#d-全球网格和地图)仍需核实具体后端的使用依据、独立基准和同网格实测，见[待核查事项](OPEN_ISSUES.md)。

## TMD_ResNetModel

2026-12-11 接入 `tmd_resnet`，版本 `SYMH_AE_IMF_noDaily / lr3 / 2023-08-29-19-50`，
开放 Database（默认）与 Manual 的 `experimental` 本地研究入口，保守限制几何高度 300–460 km。
这是按论文训练覆盖限制的首轮入口，不能据此声称已验证全部空间/驱动分布。
Database 的离线构建和真实权重对照已通过。沿轨已支持冻结驱动与成员掩码，[传播实测](ACCEPTANCE.md#resnet-沿轨传播)限于已核验情景，独立观测精度和多种子收敛仍待验证。

**地理极点。** 网络将经度和纬度分开编码。纬度恰为 ±90° 时以经度 0° 构造网络输入，
保留原网格和请求经度。一个请求中同一 UTC、同一极点且网络输入相同的重复位置，
共用首组 Dropout 样本的均值与总体标准差。全球网格跨块也遵循此约定。
历史元数据以 `pole_policy=exact_pole_lon_0_first_sample_v1` 标记。轨道仍按固定掩码求值。
这一约定只消除极点经度标签造成的伪差，近极区响应与原网络相同，连续性及物理精度待验证。

**手工缺测码。** Manual 逐项检查 F10.7 与均值的 999.9、太阳风数密度的 999.99、
温度的 9999999，以及 OMNI 其余太阳风与 IMF 缺测码，包括精确的 float32 表示。
轨道 CSV 在插值前拒绝，人工历史序列检查全部原始分量。JSON 对单个参数设置
`"hypothetical": true` 或手工轨道明确选择假设情景时，允许范围内的同码假设值，
保留声明、来源和告警。相邻真实极值不按近似相等剔除。上游原始数据的质量筛选规则不变。

**资产与运行时。** [本地模型目录](../src/thermodensity/models/tmd_resnet/README.md)保存代码参考副本。运行时从该目录的 `weights/` 加载完整 HDF5，无需外部研究目录。权重须另行提供，不随 Git 仓库或安装包分发。权重 SHA-256 为
`885147b2da373805327dab9787dd9a702173357d302268d2e1f1e0c2eb43dc5d`。
Python 3.11，macOS arm64 使用 TensorFlow 2.18.1、tf-keras 2.18.0 和
tensorflow-metal 1.2.0，其它平台沿用 TensorFlow 2.20.0、tf-keras 2.20.1。直接
`tf_keras.models.load_model(..., compile=False)` 保留原始计算图。检查 67 输入、单输出、
8,982,369 参数、7 个 `rate=0.6, training=True, noise_shape=None` 的 Dropout。
依赖通过 `tmd-resnet` extra 锁定；缺依赖或权重时其它模型仍能启动。

加载时用首个 Dense 核执行矩阵乘法，记录探测到的设备。TensorFlow 自动分配算子，
CPU 探测结果会触发日志警告。Metal 图模式下曾观察到连续 `predict` 重用同批随机结果，
因此 macOS GPU 上仅对这个模型启用 `run_eagerly`，冻结掩码的无随机图保持不变。
验收对 pilot 和 holdout 各检查 64 批原生输出互异。实际模拟使用
`network(..., training=True)` 执行原生 Dropout，不经过 `predict`。

**批量采样。** `native_dropout_point_batches_v2` 将每个点的 67 列特征连续复制 K 行。
七个 Dropout 层都要求 `noise_shape=None`，各行分别抽样。每批点数为 `floor(max_batch_rows / K)`，
同一点的成员均在一次前向内完成。单个最宽 float32 激活张量每行占 8 KiB，
32,768 行时为 256 MiB，61,440 行时为 480 MiB。峰值还包括中间结果、掩码与后端内存。

**批量选择。** Apple Silicon 默认在任务开始时读取 `vm_stat` 的空闲页和非活跃页，
乘以实际页大小估算可回收空间。预留 2 GiB 后取剩余量的四分之一，每行按 96 KiB 估算，
在 4,096、8,192、16,384、32,768、61,440、122,880 中取预算允许的最大档，最低 4,096。
系统内存压力警告时上限 8,192，危急时 4,096。超过 32,768 的档位只有在能减少
前向次数时才采用。工作量不超过 4,096 行时无需探测，保留默认上限。
非 Apple Silicon 或探测失败时沿用 32,768。以上为经验预算，无法确保进程不会耗尽内存。
界面使用自动策略。历史重跑或低层调用可以通过 `batch_rows` 指定固定档位。容量不足时报错，避免运行中静默改变随机序列。
全球网格和剖面都在一次模拟内固定上限，记录在 `calculation_metadata.max_batch_rows`。新记录的 `actual_batch_rows` 为实际使用的最大行数，与每点实验数 `mc_samples` 分开保存。
自动模式下不同运行可能选中不同档位，精确重放须指定历史上限。

**扰动配对。** 时序和剖面的平静参考继承源运行实际采用的批量上限、外层块长、成员数和种子。
计算前核对模型版本、权重、特征算法、极区规则、采样策略、标准差口径、播种规则与后端设备，
计算后再核验实际执行记录。输入相同的配对试验须逐点零差。缺失必要证据或条件不一致时停止计算。
重开已存扰动时对照参考运行元数据。无法核实的原件保留，提示复核，不用于比较。
详见[扰动值记录](DATA_DICTIONARY.md#扰动值记录)。

v4.0.0 起，外层计算块以 `mc_seed + start` 播种一次。start 是按行展平后该块首点在整个请求中的索引。
`seed_schedule=mc_seed_plus_global_block_start_v1` 标识此规则。旧版全球网格每块都从基础种子开始，
因此旧记录重算时从第二块起结果可能改变。历史重跑沿用已保存的批量上限。
每个外层块持锁完成所有子批，合并后一次传回 NumPy。
先还原为点×成员，再转为成员×点，逐点计算均值与总体标准差。
与 v1 逐次调用相比，随机数分配顺序改变，同一数字种子不会重现旧版逐成员结果。
复现时还须固定算法、设备、依赖、输入顺序、块长、成员数和 `max_batch_rows`。
原逐次路径仅作验收对照。

**输入规范。** 手工驱动接收 `f107`、`f107a` 两个正标量与
`symh, ae, bx, by, bz, sw_n, sw_v, sw_t` 八组末轴宽度为 7 的数组。
单位分别是 sfu、nT、cm⁻³、km/s、K；Bx/By/Bz 为 GSM 分量。
每组顺序为当前、此前 0–3、3–6、6–9、9–12、12–33、33–57 h。
地磁以 t 为端点，IMF/太阳风以 t−8 min 为端点；`time_tags` 长度为 13：
当前端点，随后六组 `[start, stop)` 的起止 UTC。太阳标量以当日 UTC 00:00 标记，
F10.7a 表示手工提供的居中 81 日值。Manual 的手工情景不标为观测。
行星际参数、8 分钟延迟与六个历史窗口依据 [Li 等（2024）第 2 节](https://doi.org/10.1029/2024SW003952)。
[前期模型（2023）表 1](https://doi.org/10.1029/2022SW003376)的 27 列输入及图 3 测试结果仅适用于该版模型。
[CHAMP 同点复核](ACCEPTANCE.md#champ-同点密度复核)在两段匹配的 44,379 行中，按建模时标重建的前 11 列
与存档输入转为 float32 后逐项一致。2003 年磁暴段的原分钟档与回算所用 OMNI 的 IMF 和太阳风数值、缺测区间有差异，
不据此推定全任务期太阳产品或分钟数据修订相同。

特征编码复用作者 `prediction_SYMH_AE_IMF_TMDModel` 公式：
UT/24、DOY/365.25、经度/360、纬度/360 依次取 sin/cos；高度 `(km−250)/300`；
太阳量 `log10/3`；随后八组依次为 `SYM-H/500`、`log10(AE)/5`、
三组 IMF `/60`、`log10(N)/2`、`(V−200)/900`、`(log10(T)−3)/4`。
模型最终接收 float32；独立于后端的编码与作者原函数逐列精确相等。
Manual 明确拒绝宽度、单位、标签错误、非有限值、非正对数输入和非正太阳风速度，不补缺测。

**Database（默认）。** 通过 Studio DataService 和 DatabaseDriverReader 查询当前数据根，
Provider 为 `duckdb-omni-tmd-resnet`。实际参数对应如下，禁止替换为其它来源或较粗分辨率：

| 模型驱动 | Studio 产品 / 字段 | 构建规则 |
| --- | --- | --- |
| f107 | `omni/omni2_daily` / `F10.7` | 目标 UTC 日的 1 AU 调整 F10.7 |
| f107a | 同上 | 目标日前后各40天，共81个完整有效日值的算术均值 |
| symh、ae | `omni/OMNI_HRO_1MIN` / `SYM-H`、`AE` | t 为端点，当前及六段历史均值 |
| bx、by、bz | 同上 / `bx_gsm`、`by_gsm`、`bz_gsm` | t−8分钟为端点，GSM 分量；Bx 沿用已登记的 GSE/GSM 共用 X 轴转换 |
| sw_n、sw_v、sw_t | 同上 / `proton_density`、`sw_speed`、`proton_temperature` | t−8分钟为端点，单位分别 cm⁻³、km/s、K |

当前分钟选 `(end−1min,end]`；历史用 UTC `[start,stop)`，预期分钟数依次
1、180、180、180、180、1260、1440。整数 UTC 避免浮点 DOY 误差，不再使用原延迟函数的
额外0.1分钟容差，该容差会在边界前数秒多取一个未来分钟；该差异显式记录在方法与决策中。
不同位置共享同一 UTC 时只构建一次窗口，重叠历史先合并再批读，并在物理量上求均值后编码。
原样保留产品、源哈希、修订、质量、窗口端点及样本数。

**IMF/太阳风逐分钟筛选（2026-12-11）。** `bx/by/bz/sw_n/sw_v/sw_t`
必须使用 `OMNI_HRO_1MIN` 原生60秒样本；在物理量上逐参数筛选后，对有效分钟求算术均值，
最后才做log/线性归一化。六组分别筛选，不因某个量异常而丢掉其它量的有效分钟。
规则复用作者dataIO中把填充值设NaN、再以nanmean求窗口均值的行为，不用3σ等统计裁剪去除真实磁暴峰值。

剔除原质量标记missing/fill_value/suspect、NaN/Inf、官方填充值（含其float32表示）、
非正的N/V/T，以及超过适配器已有宽范围防错界限的样本：IMF分量±1000 nT，
N为[1e−10,1000] cm⁻³，V为(0,3000] km/s，T为[1e−10,1e8] K。
这些是防错范围，不是训练覆盖或按样本分布拟合的异常阈值。
填充值为IMF9999.99、N999.99、V99999.9、T9999999，原始记录和源文件不改写。

### TMD 驱动时间取样

[密度模拟](USER_GUIDE.md#tmd_resnetmodel-数据库计算)和[轨道模拟](ORBIT_DYNAMICS.md#卫星和环境)共用以下取样定义。新建 Database 任务默认 `linear`，另可选 `step` 或 `minute_linear`。手工密度输入已在目标时标上，直接使用提交值。

- `step` 延续原有窗口规则。当前值取所在分钟，历史均值按原始半开窗口选取标签，太阳量取当日值。
- `minute_linear` 在相邻整分钟独立构建全部八组窗口，按模型规定应用延迟与下面的缺测策略。再对每组当前值和六个历史均值分别做线性插值，太阳量取当日值。
- `linear` 在分钟线性的基础上，对 F10.7 和居中 81 日均值各自按相邻 UTC 零时做线性插值。右端日须独立满足完整居中窗口要求。

线性插值在物理量上进行，编码、推理和输出均使用目标时刻。恰好落在整分钟或零时时，该组只读取当前节点。各站点和网格共享相同的 UTC 节点。必要节点缺测按下方规则处理，不外推，原始来源的质量限制仍生效。

### TMD 缺测处理

自 2026-12-13 起，Database 默认使用 `current_gap=linear`。
沿用 API v3 的 dataIO.py 有效分钟均值和 useOB global repeatedly Notebook 逐量线性补缺思路。
历史窗口只要有有效观测就取原始有效分钟算术平均，缺标签与填充值均计入剔除。
当前分钟无效或整窗无有效值时，在同参数、同产品的双侧有效观测之间做物理量线性插值。
整窗取首末分钟标签的中点，等价于逐分钟线性插值后再平均，适用于单点和批量。
区别于研究 Notebook 对输出列做插值并允许外推，这里直接使用原生分钟端点，
不依赖本次模拟输出步长，不外推，不递归使用派生值，不回写观测。
该方法可能使用目标之后的观测，适用于回顾模拟。长缺口会平滑磁暴变化，误差不包含在 MC Dropout 标准差中。

原始请求仍按全局同步开关补齐。额外端点优先查本地库，不限时间跨度。
若本地缺某侧且允许同步，仅在缺少的一侧分段补查至请求边界外 7 天，限制网络开销。
仍无双侧有效观测则报错。`current_gap=error` 保留严格模式，当前无效、缺标签或历史空窗即停止。
仅授权 TMD 六量的 Studio 补缺来源，原始端点的 stale、预测、插值等质量策略继续生效。
SYM-H、AE 和太阳日值仍要求完整有效。算法 `omni_1min_valid_mean_linear_v3` 兼容读取 v1/v2 摘要。
[补缺审计](DATA_DICTIONARY.md#tmd当前分钟补缺审计)记录部分覆盖和插值时刻。

不替换小时或5分钟数据，不改成尾随太阳均值。
自动补齐遵循 Studio 的全局开关和质量策略，`synchronize=False` / CLI `--local-only`
严格不发网络请求。近期日期可能缺未来40天的太阳观测，这时明确报缺，不能虚构未来均值。

### TMD 太阳产品与模式选择

太阳准备 Notebook 已复制到模型本地参考目录；其中原文件 `Solar_Index_1999_2025.txt`
仅列 Year/DOY/UT/F107/LymanA，未记载来源。Database 明确采用 Studio 已登记的 OMNI
1 AU 调整日产品，并在界面及每次运行警告中说明训练文本来源仍待独立核验。
此为可追溯的实验选择，不能宣称已确认与原训练太阳口径完全相同。

控制台新选择、HTTP 省略模式、CLI `--model tmd_resnet` 和 `ModelService.calculate`
省略模式均使用 Database；显式 Manual 仍保留，其它模型继续原默认 Automatic。
低层请求对象已承载明确模式，直接构造时传 `driver_mode="database"`。

### TMD 输出与随机性

原生输出除以 10¹² 得到 kg/m³。每个时空点的独立 Dropout 实验数 K 即 `mc_samples`，支持 1–100 的整数，预设 10、30（默认）、60。种子 `mc_seed` 可选 0（默认）、1、42、2026。K=1 仅执行一次随机前向，标准差为 0，提示「单次随机采样，无法评估随机离散程度」。输出为均值和总体标准差 `ddof=0`，
后者仅表示随机前向离散度，不表示观测误差或置信区间。
单样本允许为零，均值必须为正。元数据冻结权重、后端、算法、次数、种子与块长。
本机固定块形状与种子可精确重放；随机网格[按运行生成独立缓存键](DATA_DICTIONARY.md#全球网格与科学文件)，
仍保存不可变制品供历史回读。跨设备和网格分块的完整重放签名尚未验收。

**变更后复验。** 修改模型、推理方式、批处理或运行后端后，须重跑[掩码单元测试](../tests/unit/test_tmd_resnet.py)与获授权的[真实权重验收](../scripts/acceptance/benchmark_tmd_resnet.py)。对 K=1、10、30、37、60、100 逐层检查全部七个 Dropout 层。用全一张量直接观察原生层的掩码，逐成员检查冻结掩码，核实同条件重放、跨内存批次无重复、成员均值、总体标准差及预测分布。拒绝 0、101 和非整数。沿轨须另验同任务成员掩码固定、重复求值和冻结轨迹重放。不得以调整内存批量改变 K。

**轨道单点内核。** 准备好模型后，对一行特征复制 K 行，一次前向得到 K 个成员。
按 `SeedSequence.spawn` 为每层、每成员派生独立 PCG64 流；保留率 0.4、缩放 2.5，
掩码在任务内只读。共享原 Dense/激活/Add 权重，仅替换原 Dropout 节点，避免重复采样。
相同掩码下逐成员串行、整批、7+7+7+7+2 分块，以及两个空间点分别核对。
原生随机与冻结掩码的统计对照先以 64 组×30 的 pilot 确定均值/标准差差异的
六倍标准误容差，再用另一批 64 组×30 验证。该检查只核对推理语义，不能替代独立科学基准。
本地权重与后端齐备时开放实验性[轨道传播](ORBIT_DYNAMICS.md#卫星和环境)。
本机整圈重放及短弧同掩码对照见[验收记录](ACCEPTANCE.md#resnet-沿轨传播)。多种子收敛与独立精度待核。

**复现。** 在 `app/` 执行：

```bash
uv sync --locked --extra tmd-resnet
uv run --locked --extra tmd-resnet python scripts/acceptance/benchmark_tmd_resnet.py
```

脚本只用项目内真实权重和[手工 JSON](examples/tmd_resnet_manual.json)，经 ModelService
在临时数据根验证单点、追溯及同种子结果，分别以逐次、重复行输入对照作者原函数。
另检查不同种子、跨子批重复输入、批量与冻结掩码统计分布。
JSON 的常量来自作者手工 Notebook；UTC 2008-08-08 12:00Z、赤道 0°E、400 km 是测试选择，
均为手工合成情景，不是真实观测样本。输出到 `data/tmd-resnet-benchmark.json`，
包含逐列特征、成员密度、误差、设备、冷启动、进程峰值 RSS、交替计时的中位/P95。
峰值 RSS 为整次进程高水位，未分别测量各路径增量。计时在 `.numpy()` 后结束，
冻结掩码的预生成与模型加载不计入暖采样，原生批量计时包含输入复制与随机采样。
[2026-12-11 CPU 验收](ACCEPTANCE.md#tmd-resnet-手工单点与批量采样)和 [2026-12-15 GPU 复核](BUILD_LOG.md#2026-12-15-基于-501-的覆盖率补强)使用不同的后端环境与采样实现。比较历史数值时请同时核对这些条件。

## NRLMSIS 2.1

pymsis 0.13.0 在 macOS arm64 使用 CPython 3.11 wheel，包含原生 Fortran 后端。Adapter 须显式指定 `version="2.1"`，对 UTC 日期和时刻、经度、纬度及高度进行数组化计算，并按上游变量枚举和请求维序装配总质量密度、温度及可用中性组分。当前有效高度为 0–1000 km。登记模型和包版本、模型代码及许可，输出必须通过有限性、正值与数量级检查。 [pymsis 源码](https://github.com/SWxTREC/pymsis) · [pymsis 文档](https://swxtrec.github.io/pymsis/) · [CCMC](https://ccmc.gsfc.nasa.gov/models/NRLMSIS~2.1/) · [权利核查](RELEASE_RIGHTS.md)

固定基准来自 pymsis 发布包随附的 `msis2.1_test_ref_dp.txt`，为独立于 Python Adapter 的 NRL Fortran 双精度参考。测试沿用上游文本输出精度约束，相对容差 0.2%，并核对 CGS 参考密度及 He 数密度换算和局地温度。见 [NRLMSIS 参考回归](../tests/model_regression/test_nrlmsis21.py)。

原生 Automatic 下载和缓存、Database 精确窗口与补齐、真实 2.1 后端批量计算使用离线测试验证。独立数值基准覆盖 daily-Ap 与 storm-time。Automatic 和 Database 的离线风暴路径亦对照同一独立 Fortran 输出，离线驱动 fixture 为合成值。

2026-11-24 在隔离目录用 GNU Fortran 16.2.0（conda-forge 16.2.0-7）以 `-O3 -cpp -DDBLE` 编译 NRL 2022 原版。官方日 Ap 验证程序的 200 行结果与随附参考逐字节一致，SHA-256 为 `59210a442f175b6b3f9e15034856989eea46d54ddb4fe3057a289a77512b7ce3`。既有独立风暴测试程序复现历史参考密度 `6.3331367061749892E-12 kg/m³`、温度 `1.1201148632452912E+03 K`、He 数密度 `5.7512686676921602E+12 m⁻³`。对原版 Fortran 和参数文件进行编译前后 SHA-256 对照，均一致。pymsis 修改版的 Adapter 回归继续引用 v1.0.0/v1.1.0 历史证据。 [现有后端的条款](RELEASE_RIGHTS.md#nrlmsis-21-本机研究核查) · [风暴测试程序](../tests/model_regression/nrlmsis_storm_reference.f90)

## JB2008

入口始终是 WGS84 大地纬度、经度和椭球高。`latitude_convention=geodetic` 沿用既有
基准，纬度直接转弧度。`geocentric` 仅用于敏感性分析，经 ERFA 的 WGS84 转换得到
同一点的地固坐标，取 `atan2(z, hypot(x, y))`，两种传参均保留原高度 km。
点和网格记录 `kernel_latitude`、`kernel_altitude`，沿轨保存实际选项并告警。
现有 [官方内核对照](ACCEPTANCE.md#400-官方内核对照复核) 中固定入核角度与地理输入
是不同基准。标定口径待核实，保留原始数值门槛。

JB2008 接入须用固定 UTC、经纬度、高度及驱动，对照独立参考验证数值核。pyatmos 1.2.7 为 Python 3.11 可用的 MIT 分发包，核心使用 Numba/llvmlite JIT，无独立 Fortran 编译要求。在 macOS arm64 实测，使用 pyerfa 进行离线 GMST82 换算。上游 `jb2008(t, location, swdata)` 返回 `ATMOS.rho`（kg/m³）和 `ATMOS.T`（K），内部查表缺少日期缺口校验，且有与 SET 年积日约定不同的零基偏移。本实现直接调用固定版本的数值核，显式提供 1 基年积日及同一参考系的太阳和站点角度，并以 UTC 近似 UT1。pyatmos 导入还依赖从 setuptools 81 移除的 `pkg_resources`，运行环境约束为 setuptools 80.x。

独立的 Orekit JB2008Test 的 `LegacyInputParams` 提供未取整的固定输入。回归使用该用例相对容差 2×10⁻⁵，覆盖低、中、高 dTc（3、118、327 K）及南北半球。SET 2023-091 验证文件的 `F8.0` 头字段会将真实太阳驱动舍入至整 sfu。另对 250/550 km 网格点计算打印精度 ±0.5 sfu 的角点敏感性范围，核对 SET 报告密度和局地温度。该对比与精确点回归分别记录。 [Orekit 源](https://github.com/CS-SI/Orekit/blob/bdf730121dae7f63db84bcbe6d9bf342d18d7a20/src/test/java/org/orekit/models/earth/atmosphere/JB2008Test.java) · [SET 验证文件](https://sol.spacenvironment.net/JB2008/downloadables/jb2008validate.zip)

模型源码和实现说明见 [pyatmos 仓库](https://github.com/lcx366/ATMOS) 和 [CCMC JB2008](https://ccmc.gsfc.nasa.gov/models/JB2008~2008/)。包、官方模型、驱动和输出权利各自核查。 [发布权利](RELEASE_RIGHTS.md)

## 同点模型比较与性能

采样条件为 2025-01-01 12:00:00 UTC、53.5°N、122.3°E、400 km。两模型分开解析真实驱动。NRLMSIS 使用 GFZ HTTPS 同步后的 DuckDB，JB2008 使用 SET HTTPS 快照。比较反映模型与驱动的共同差异。

| 模型与模式 | 总质量密度 kg/m³ | 局地温度 K | 单点端到端 s | 2048 点暖运行中位数 s |
| --- | ---: | ---: | ---: | ---: |
| NRLMSIS 2.1 / Database | 6.333113721×10⁻¹² | 1120.115 | 0.072 | 0.141 |
| JB2008 / Automatic | 7.709339530×10⁻¹² | 1301.605 | 2.174 | 0.155 |

绝对差定义为 NRLMSIS − JB2008，为 −1.376225810×10⁻¹² kg/m³。以 JB2008 为分母的相对差为 −17.8514%，温差为 −181.491 K。Apple Silicon、Python 3.11.18，实测使用本地缓存，单点 JB2008 包含首次 Numba 编译，批量取三次端到端时间中位数。计时包括驱动处理与运行持久化。

- NRLMSIS 使用 Fobs 217.6 sfu、计算得到的 81 日中心均值 194.8975309 sfu、日 Ap 81，以及六项实际历史输入 111、80、48、56、15.875、5.875。GFZ Ap/ap 是 definitive，Fobs 无逐样本发布级别。
- JB2008 使用来自各指数时滞日的独立 SET F/S/M/Y 日值与中心均值，以及 DTCFILE 的 dTc 189 K。样本源归档 SHA-256 分别以 `17890ee054a6` 和 `e5c00d21ea5b` 开头。太阳版本是 8_1_0，源文件保留 Ssrc，dTc 和平均项的逐样本版本质量有限。

复核前先确认[后端使用条件](RELEASE_RIGHTS.md)并准备独立数据副本。历史命令 `uv run --locked python scripts/smoke_test_models.py --nrlmsis-mode database --local-only --batch 2048` 使用默认的 JB2008 Automatic。`--local-only` 只限制 Database 同步，Automatic 在缓存缺失或过期时可能联网。若要在本地库核查两个模型，先[准备 SET](#将-set-数据显式写入-database)和 GFZ，再增加 `--jb2008-mode database`。该组合与表中的驱动模式不同。按脚本输出的 `run_id` 查询实际参数和来源。单位与输入标签见 [模型驱动](#模型驱动单位与时间)。

## 固定基准密度误差

密度及绝对误差单位均为 kg/m³。相对误差以独立参考为分母。NRL 日 Ap 的容差为 0.2%，依据原 Fortran 文本输出有效位。风暴回归采用 0.001%，依据双精度参考与 pymsis 接口/输出的浮点精度差。JB2008 采用 Orekit legacy 输入的 0.002% 容差。

| 参考案例 UTC | 参考密度 | 实测密度 | 实测 − 参考 | 相对误差 |
| --- | ---: | ---: | ---: | ---: |
| NRL 日 Ap · 1975-04-22 06:44:30 | 1.1310e-10 | 1.130598948e-10 | −4.01052e-14 | −0.035460% |
| NRL 日 Ap · 1986-05-10 06:07:24 | 1.3300e-10 | 1.330379418e-10 | +3.79418e-14 | +0.028528% |
| NRL 日 Ap · 1974-02-26 11:45:45 | 1.3000e-10 | 1.300405200e-10 | +4.05200e-14 | +0.031169% |
| NRL 风暴 · 2025-01-01 12:00:00 | 6.333136706e-12 | 6.333113721e-12 | −2.29852e-17 | −0.000363% |
| JB2008 · 2004-11-07 00:06:33 | 1.873005600e-12 | 1.873004302e-12 | −1.29810e-18 | −0.0000693% |
| JB2008 · 2004-11-11 00:07:49.152 | 3.182107500e-12 | 3.182107911e-12 | +4.11373e-19 | +0.0000129% |
| JB2008 · 2004-11-10 00:01:16.032 | 6.721091400e-12 | 6.721092349e-12 | +9.48737e-19 | +0.0000141% |

风暴参考使用 NRL 2022 年 4 月完整原版 Fortran 与 `msis21.parm`，隔离环境 GNU Fortran 16.2.0 以 `-O3 -cpp -DDBLE` 构建。参考入口读入日序、UT 秒、时空参数及七列 Ap，并设置 `switch_legacy(9)=-1`。实测未改变 NRL 源文件。官方日 Ap 参考和 pymsis 附带参考文本 SHA-256 完全一致，均以 `59210a442f17` 开头。 [NRL 原始发布件](https://map.nrl.navy.mil/map/pub/nrl/NRLMSIS/NRLMSIS2.1/) · [独立风暴驱动程序](../tests/model_regression/nrlmsis_storm_reference.f90)

完整坐标、驱动、参考密度、温度及必要单位换算在 [NRLMSIS 回归用例](../tests/model_regression/test_nrlmsis21.py) 和 [JB2008 回归用例](../tests/model_regression/test_jb2008.py) 中。NRL 研究软件许可及完整上游声明见 [NRL 原始发布件](https://map.nrl.navy.mil/map/pub/nrl/NRLMSIS/NRLMSIS2.1/)。

1995-06-15 12:00 UTC 的真实 CelesTrak CSV 子集经 pymsis Automatic 本地文件路径读取，53.5°N、122.3°E、400 km 输出 8.574947935×10⁻¹³ kg/m³ 和 837.174 K。365 日子集的 SHA-256 以 `4338d300c78e` 开头。该阶段的全量响应曾截断，2025 示例的 CelesTrak 冷缓存首跑证据见后续 [Phase 5 复验](#phase-5-复验)。


## 2° 全球网格

Phase 3 用 2025-01-01 12:00 UTC、400 km 的已归档 GFZ 与 SET 历史驱动验证全球流程。密度在每块须有限、严格为正并通过原 Adapter 的数量级守卫。NRLMSIS 为 10⁻²⁵–10 kg/m³，JB2008 为 10⁻²⁵–10⁻³ kg/m³。上下界是覆盖各自适用高度的工程单位和异常值守卫。越界使该模型运行失败，保留异常和历史，停止发布结果。温度须有限且为正，NRLMSIS 缺测组分保留 NaN。

独立基准包含 250–550 km 热层密度，以及 400 km 的两模型 GFZ/SET 同点验证。验收仅在指定 400 km 场景检查较宽的 10⁻¹⁴–10⁻¹⁰ kg/m³ 范围，用于识别数量级或单位错误。它不参与其他高度的引擎判定。点与分块输出的相对核验容差为 10⁻⁶，保留各独立参考基准原有容差。 [Phase 3 验收](ACCEPTANCE.md#phase-3-全球网格与导出)

## Phase 5 复验

2026-11-22，Apple M5 Max、macOS 27 arm64、Python 3.11.18。独立模型回归使用原 NRL Fortran 和 Orekit 参考及既有容差。真实全球场使用独立数据根、空结果缓存和已归档 GFZ/SET 驱动。2025-01-01 12:00 UTC、400 km、2° 的两个 91×180 场均与 Phase 3、Phase 4 数值 SHA-256 完全一致。另从 Phase 5 恢复的数据根断网核验 Phase 4 原运行及 NetCDF、CSV、Parquet、PNG。

NRLMSIS Automatic 分开进行了两次上游路径验证。既有 CelesTrak CSV（SHA-256 前缀 `6f97041fb12e`）在网络被禁用的进程中加载，2026-10-10 12:00 UTC、400 km、2° 得到 91×180 场。另在无 CSV 的独立 pymsis 包目录联网首跑 2025-01-01 12:00 UTC、53.5°N、122.3°E、400 km，原生 CelesTrak 下载生成 2,895,003 字节文件，SHA-256 前缀 `28759f0972ca`，密度 6.333205227609939×10⁻¹² kg/m³。联网首跑运行 ID 为 `a8933041-080b-4a2d-8698-e30db79edc09`。此点使用 CelesTrak 实际驱动，与 GFZ Database 基准各自追溯。上游发布状态及细节仍按 Provider 质量证据记录。[Phase 5 验收](ACCEPTANCE.md#phase-5-稳定性和原-mvp-审计)

## 模型驱动、单位与时间

共同的 UTC、坐标和单位见 [数据字典](DATA_DICTIONARY.md#时间坐标与单位)。点请求支持经度 −180° 至 +180°、纬度 −90° 至 +90°，采样顺序及各维含义由调用方按 NumPy 广播决定。全球经度轴遵循 [网格约定](REQUIREMENTS.md#全球网格)。三种模式各自记录驱动实际值、单位、时标、来源、版本及质量。 [驱动模式与解析](ARCHITECTURE.md#驱动模式与解析)

TMD 的分钟窗口、太阳日值和 Manual 向量见 [TMD_ResNetModel](#tmd_resnetmodel)。下文分别说明 NRLMSIS 与 JB2008 的时标。

### NRLMSIS 2.1 驱动

| 驱动 | 单位 | 时间标签 |
| --- | --- | --- |
| `F10.7` | sfu | 请求 UTC 日的前一日，标签为该日 00 UTC |
| `F10.7_81d` | sfu | 请求 UTC 日为中心的 81 日平均，标签为中心日 00 UTC |
| `Ap` | index | 请求日，标签为 00 UTC |
| `ap_history` | index | 20 个连续 3 h 源采样标签，最新优先。6 个实际值，依次为当前、3/6/9 h 前、12–33 h 平均和 36–57 h 平均 |

Automatic 调用 pymsis 0.13.0 的 `utils.get_f107_ap(dates, interpolate=False)`。库从 CelesTrak 下载 SW-All.csv 至包目录，历史请求使用文件及进程内缓存，超出缓存结尾时尝试刷新。pymsis 的公开 `use_space_weather_file()` 可切换本地 CSV。使用本项目时，在启动 Python 前设置 `PYMSIS_SPACE_WEATHER_FILE`，以便 Provider 核对同一文件。应用按公开格式交叉核对精确 UTC 记录，识别缺失、异常通量替换和已标明的预测。对大于 400 sfu 的射电暴观测，pymsis 以该日已发布的 `F10.7_OBS_CENTER81` 替换并在内存标记 `INT`；应用只接受与该已发布替换值一致的结果，把 `F10.7` 来源记为 `interpolation_status=substituted` 并给出 `射电暴替换` 告警，不要求允许插值。来源 CSV 自身标为 `INT` 或 `PRD` 的样本仍分别按 `allow_interpolated`、`allow_predicted` 判定；非正、非有限或缺失的观测不因允许插值而放行。发布方的中心平均成分质量、历史 Kp 或 Ap 处理级别存在未知。自订文件来源标记为用户 CSV。

Database 读取以请求 UTC 日为中心、前后各 40 日共 81 个连续 GFZ Fobs 日样本，从同一窗口取前一日 F10.7。日 F10.7 的来源只记录该日样本，81 日均值记录全部 81 个实际样本及各自修订。另独立读取 GFZ 日 Ap，风暴模式同时要求连续 20 个 3 h ap 源样本。中心平均由原始 81 样本算术平均得到，数值可能与 CelesTrak 的已发布中心平均有差异。离线模式缺样本立即报错；在线模式补齐和刷新后仍缺失或过期时，默认停止计算并报告错误及 UTC 窗口。

Automatic 与 Database 默认使用 storm-time。可通过 `model_options={"geomagnetic_activity": "daily"}` 选择日 Ap。Manual 加入 `ap_history` 时使用 storm-time 开关 −1，必须显式提供六个历史分量；六个相同值合法，单值或单元素数组不能广播成六项。只提供前三项时运行官方 daily-Ap 开关 +1。控制台的平静参考是 Manual 的一类特殊用法：它按 `DriverRequirement.quiet_reference_from="Ap"` 把日 Ap 常数复制到全部六列，不再单独索取 3 h 历史输入。这是合成参考对「该时段活动水平稳定」的建模假设，不是对观测历史的简化，Automatic 与 Database 的暴时历史仍按 20 个 bin 逐项解析与核对。pymsis 的 7 列输入在 +1 模式中的后 6 列按其上游 Fortran 用例使用日 Ap 作为有限序列化占位，模型只使用第 1 列，不对外声明使用了历史值。

#### NRLMSIS 模型时间

[适配器](../src/thermodensity/models/nrlmsis21.py)对内核时间使用两种 `time_sampling` 策略。

- `strict` 是普通点和网格请求的默认值。非零微秒会被拒绝，额外的零精度位可归一化为整秒。
- `previous_second` 是沿轨默认值，由 `orbit_model_options` 声明。只把传给 pymsis 的 UTC 向下取整到当前秒，偏移在 [0, 1) s 内。位置、高度、驱动值、驱动标签和输出 UTC 保留实际阶段值。同一秒的不同位置分别求值。

预检和运行清单提示该近似。环境快照保存有效选项，`calculation_metadata.model_time` 记录策略、实际整秒 UTC（按 C 顺序展开）和偏移上界，轨迹的 `drivers_json._model_evaluation` 记录实际模型时刻。此选项不填补缺测，也不插值密度。见[选择依据](DECISIONS.md#2026-12-08--msis-沿轨使用当前整秒模型时间)及[沿轨验证范围](ORBIT_VALIDATION.md#msis-沿轨时间验证)。

#### 驱动时间插值

四个驱动的原生分辨率分别为日（`F10.7`、`F10.7_81d`、`Ap`）与 3 h（`ap_history`）。请求时刻通常不落在这些边界上，`driver_interpolation` 决定如何映射。控制台把它并入地磁活动选项：`storm_interp` 等于 `storm` 加线性映射，`daily`、`storm` 保持阶梯；命令行用 `--driver-interpolation`，缺省时同样按该选项推导。

| 取值 | 语义 | 记录 |
| --- | --- | --- |
| `step`（默认） | 每个已发布样本保持到下一个边界。日值在 00 UTC 跳变，3 h ap 在档边界跳变 | Database 保留来源的 `none` 或 `filled`，Automatic 保存原始质量或替换状态，方法标记阶梯取样 |
| `linear` | 在相邻两个已发布样本之间按请求时刻的进度求值 | `interpolation_status` 为 `time_linear`，`method` 以 `linear time interpolation between the two bracketing samples;` 开头 |

Automatic 在右端权重大于零时必须有下一日或下一档样本，文件末端不得用最后一个值代替右端。
Database 线性结果在历史和导出标记 `time_linear`，保留端点、修订和来源质量标志。
Automatic 如遇上游插值或射电暴替换，保留其专用标志。未做刷新检查时记录 `not_checked`。

线性的定义对每个驱动统一：设 `f` 为请求时刻在所属日或 3 h 档内的进度，`v(t) = v_lower + f · (v_upper − v_lower)`。`ap_history` 的六个分量按同一规则各自在「当前档」与「下一档」之间求值，因此第 2–4 列（3/6/9 h 前）等于把 `v(t − 3h)`、`v(t − 6h)`、`v(t − 9h)` 代入同一连续函数，第 5–6 列（12–33 h、36–57 h 平均）因均值是线性运算而等价于先混合再平均。Automatic 由 pymsis 0.13.0 的 `utils.get_f107_ap(dates, interpolate=True)` 给出，应用再用本地 CSV 行独立复算三个日值与六个历史列，逐项核对。

pymsis 用「自文件起点累计小时数」取模计算插值比例，该小时数已达 6×10⁵ 量级，float64 分辨率使其与精确 UTC 算术相差至多约 2×10⁻⁹（400 sfu / 400 ap 量级，实测 2024-12 与 2026-12 两段各 961 个时刻的最大偏差为 2.1×10⁻¹⁰ 与 1.8×10⁻⁹）。核对因此使用 `BLEND_TOLERANCE = 1e-6`：比算术噪声高三个数量级，比任何取错样本、错列或错模式造成的 O(1) 以上偏差低六个数量级。

线性是建模选择，不是观测。它不改变缺测、预测与质量策略的判定：CSV 标为 `INT` 或 `PRD` 的样本仍分别要求 `allow_interpolated`、`allow_predicted`；`step` 与 `linear` 都不填补缺失行。Manual 的 CSV 在进入模型前按各列有效 UTC 节点独立线性插值，Provider 使用 `step` 接收已准备的模型值，禁止再请求原生驱动插值；JB2008 的驱动窗口由 SET 时滞决定，未声明该能力，两者都会明确报错。`storm_interp` 与 `step` 同时出现视为矛盾，`validate_inputs` 直接拒绝，不做静默改写。

实测影响（400 km、120°E、2024-12-30 12:00 UTC 起 6 min 步长 × 91 个纬度，961×91，CelesTrak 真实缓存）：`step` 在 3 h 档边界的相邻样本 log₁₀ 变化中位 0.0084 dex、p95 0.0493、最大 0.0739，档内中位 0.0019，边界/档内比值 4.36；`linear` 把边界变化降到中位 0.0018、p95 0.0051、最大 0.0070，与档内 0.0019 一致，比值 0.93，竖直台阶消失。两种模式的密度差异中位 0.0062 dex、最大 0.0728 dex，均来自边界附近的过渡区间。

输出总密度 kg/m³、温度 K，以及 N₂、O₂、O、He、H、Ar、N、异常 O、NO 的数密度 m⁻³。

### JB2008 驱动

| 驱动 | 单位 | 时间标签 |
| --- | --- | --- |
| `F10.7`、`F10.7_81d`、`S10.7`、`S10.7_81d` | sfu | 请求 UTC 日前 1 日 |
| `M10.7`、`M10.7_81d` | sfu | 请求 UTC 日前 2 日 |
| `Y10.7`、`Y10.7_81d` | sfu | 请求 UTC 日前 5 日 |
| `dTc` | K | 请求时刻。整点使用该小时，其他时刻使用两个相邻整点线性求值并舍入至整数 K |

太阳指数标签为各时滞对应的样本日 00 UTC，81 日中心均值使用 SET 已发布的对应时滞日数值。OMNI 无法提供完整的 F/S/M/Y 组合，也禁止用 F10.7 人工构造缺失的 S/M/Y 指数。SET 的 DTCFILE 是官方风暴修正产品，上游使用 Dst 和 3 小时 ap。若需从头计算修正量，必须使用经验证的官方算法或可信实现，禁止以 SYM-H 替代 Dst。运行记录保存实际使用的 dTc 和 SET 文件证据及可核实的质量，上游 Dst 和 ap 作为历史观测或上游依赖记录。

非整点 dTc 按模型定义使用前后真实相邻 UTC 整点（可跨日），核验双方覆盖及有效范围 0–2000 K，将整点整数值按 UTC 微秒数精确加权，再就近舍入到整数 K（恰好半整数时向上）。设间隔为 D 微秒，距左端 t 微秒，取 `(L × (D − t) + R × t + D // 2) // D`。例如 0 K 到 45 K 的第 42 分钟为 31.5 K，应取 32 K。密度与轨道使用同一算法，记录 `model_linear` 和源小时标签。缺少任一所需小时则报错。此取样不填补历史数据缺口。Manual dTc 的节点也必须是 0–2000 K 范围内的整数 K，浮点表示的整数可接受。CSV 节点允许非整点，按相邻有效节点的实际时间差使用同一精确舍入公式。

Automatic 复用 Phase 1 SET 解析、HTTP 和内容寻址归档。两份文件校验与所需覆盖均通过才替换缓存清单。近期超期和本地覆盖缺失会触发更新，旧的原始快照保留。Database 只读取显式归档的 SET SOLFSMY.TXT / DTCFILE.TXT。缺少 SET 数据时报告产品及 UTC 时间，需先在「数据源管理」准备对应窗口。 [入库方法](#将-set-数据显式写入-database) Manual 接受已经应用对应时滞和小时取样规则的 9 个值，dTc 标签为请求时刻。

适用高度 90–2500 km，太阳坐标支持 1950–2050。输出为 kg/m³、局地温度 K 和 pyatmos 核心实际返回的温度参数 `TEMP[0]`（exospheric temperature，包含 dTc，先于局地修正）。 [SET 模型与文件格式](https://spacewx.com/jb2008/) · [离线模式验证](../tests/integration/test_jb2008_modes.py) · [JB2008 回归](../tests/model_regression/test_jb2008.py)

#### 将 SET 数据显式写入 Database

已有项目 Python 环境可通过 Phase 1 的 SET Provider 和同步服务归档一个窄窗口。示例覆盖 2025-01-01 12:00 UTC 的所有模型时滞和小时风暴驱动。每次明确更新会取得整个源响应，入库量由窗口控制。

```python
import httpx

from thermodensity.core.config import load_settings
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService
from thermodensity.data.types import TimeWindow, parse_utc

settings = load_settings()
repository = ObservationRepository(settings.database_path)
provider = JB2008DriverProvider()
window = TimeWindow(parse_utc("2024-12-27T00:00:00Z"), parse_utc("2025-01-02T00:00:00Z"))

with httpx.Client(timeout=settings.sync_timeout_seconds, follow_redirects=True) as client:
    sync = DataSynchronizationService(repository, settings.data_root, client, (provider,))
    for product in provider.products:
        report = sync.manual_update(product.source, product.product_id, window)
        print(product.product_id, report.after.complete, report.jobs)
```

## DTM 验证

查阅日期 2026-11-21。DTM2013、DTM2020 operational 和 DTM2020 research 必须各自维护独立 Adapter 与驱动契约。优先使用作者或机构的 Fortran 源码及官方驱动说明，必要时用 NumPy f2py 或其他稳定的 Fortran 接口封装，GUI 始终通过统一 Python 接口使用。

接入须验证源码与系数、输入驱动、输出和单位、作者基准及至少一组独立结果，并确认许可。验证完成前须保留实验或不可用状态，包括待许可的不可运行条目，禁止参加正式模型比较。当前 DTM2013 为 `unavailable`，DTM2020 两套目录项为 `license_pending`，均不能计算。 [DTM2013 目录记录](../src/thermodensity/models/dtm2013.py) · [DTM2020 目录记录](../src/thermodensity/models/dtm2020.py) · [DTM 权利](RELEASE_RIGHTS.md#dtm-版本评估)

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

各变体的作者基准程序均含输入及期待输出，尚未运行本地 Fortran wrapper。发布前以各自 Provider 验证平均定义、原始 ap 算法、插值时标、驱动来源和许可。Research 必须用对应的 Hp60/ap60，禁止以 Kp 简单替代。 [SWAMI/MCM 源码](https://github.com/swami-h2020-eu/mcm) · [DTM2020 论文](https://doi.org/10.1051/swsc/2021032) · [GFZ Hpo](https://kp.gfz.de/en/hp30-and-hp60)

正式接入前，取得对应许可、锁定精确源码与数据快照、运行作者基准及至少一组独立值，并通过统一接口复核 SI 单位、地方太阳时和输入驱动。

#### Apple Silicon 编译试验

使用隔离的 GNU Fortran 16.2.0 环境和作者系数。Operational 原样编译后，`lecdtm` 在读系数时因读入单元 `iu10` 未设置而失败。Research 原样编译遇到对 `intent(in)` 的 `XLONG` 赋值，且 `ap60(7)` 声明与使用第 8–10 项冲突。两项都保留原始文件，未获得可用于正式接入的运行结果。复查作者支持的发布件及授权范围后再进行本地适配。

## 沿轨模型能力

沿轨能力由 `ModelMetadata.orbit_supported` 和 `orbit_disabled_reason` 声明，独立于模型验证和许可状态。冻结节点、时标及来源重建见[轨道动力学](ORBIT_DYNAMICS.md#卫星和环境)。

- JB2008 与 NRLMSIS 支持 Manual 序列及对应时段 Automatic/Database 驱动冻结。NRLMSIS 默认使用[整秒模型时间](#nrlmsis-模型时间)。合成源、合成内核和通用接口测试不替代原生双模型 V06。高频调用、整秒近似的原生耦合对照、驱动滞后及舍入证据仍待补齐，见[轨道验证](ORBIT_VALIDATION.md)。
- TMD_ResNetModel 支持 Database 和 Manual，使用沿轨冻结的 Dropout 掩码。已有[本地传播与性能证据](ACCEPTANCE.md#resnet-沿轨传播)，独立科学验证仍未完成。
- 以上三种模型保留实验状态。DTM 占位适配器禁用。
