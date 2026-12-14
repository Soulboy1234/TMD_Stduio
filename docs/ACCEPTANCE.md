# 验收标准与实测证据

## 5.0.0 本地开发基线

2026-12-14，按[设计调研与实施方案](DEVELOPMENT_PLAN/V5.md)更新静态控制台。升级前完整恢复点为 `b3e2cb3`。本次覆盖导航、控件、空状态、图面与动效的本地验证，见[构建日志](BUILD_LOG.md#2026-12-14-500-控制台)。Windows、Linux、真机触控与原生模型验收未补齐。[正式发布门槛](#正式发布门槛)不变。

## 4.2.0 本地开发基线

本地快照 `4.2` 记录清理前的控制台、驱动、轨道与导出修复。前期证据见
[审查后修复验证](#410-审查后修复验证)和[长时段轨道结果展示](BUILD_LOG.md#2026-12-14-resnet-长时段轨道结果展示)。
三个模型维持 experimental。原生内核、独立基准、其他平台与[发布权利](RELEASE_RIGHTS.md)仍有未验收项。

## 4.1.0 审查后修复验证

2026-12-14，基于 `7eeb557` 的本地修改。复核使用隔离目录、合成驱动和原审查反例。
轨道姿态使用随包 IERS C04，TMD 专项使用获准的本地权重。下表对应当日独立审查的问题编号。
数值均为指定样例的结果，不能推断真实卫星的定位或密度误差。

| 问题 | 修复后核对 | 可重复的离线回归 |
| --- | --- | --- |
| D1、D2 | OMNI 日表拒绝错产品、错列和重复日期。分字段补齐改变同分钟的先前值时，首轮与重读的修订、哈希和取值一致。撤回的值不能继续使用 | [日表](../tests/unit/test_omni_provider.py) · [补齐与冻结](../tests/integration/test_tmd_resnet_database_service.py) |
| D4–D6 | 文件尾线性核对缺少非零权重右端时拒绝。离线未检查记录为 `not_checked`，线性取样与原始质量分别保留，覆盖运行历史和 NetCDF | [线性](../tests/unit/test_driver_interpolation.py) · [来源](../tests/integration/test_nrlmsis_drivers.py) |
| M2、M3 | 60 个固定成员下，同一极点更换经度的结果一致。三次真实权重网格的南北极行极差均为 0。四组未声明假设的同码值均拒绝，普通样例通过 | [特征和分块](../tests/unit/test_tmd_resnet.py) · [手工输入](../tests/integration/test_tmd_resnet_manual.py) |
| M4，部分验证 | 旧口径保留。用替身截获同一物理点的两条传参路径，45°N、300 km 和 35°S、550 km 分别转为 44.816234746° 和 −34.833741261°。另核对赤道、两极和 2500 km。尚无据此更改默认标定的依据 | [WGS84 独立公式](../tests/unit/test_jb2008_drivers.py) |
| O1–O3 | 2016 闰秒附近 5 个时刻与 Astropy 8.0.3 地固位置最大差 4.82×10⁻⁸ m。4 次高度穿越与独立根相比，最后安全点提前 0.333–0.551 ms。4 次未穿越样例正常结束。60、120 s 的输入边界与右值均正确，28 组初始状态往返通过 | [轨道边界](../tests/orbit/test_audit_regressions.py) |
| O4 | 双无阻力、单边阻力、零气动响应及仅来源变化均不报告密度单独归因 | [比较](../tests/js/orbit-comparison.cjs) |
| U1、U2、U8 | 交换 A/B 后图件与显式请求一致。按图中运行 ID 交错取样保持结果身份。三档分辨率共 36 个格心全部命中。另覆盖快速交换后立即应用和过期 ID 拒绝 | [结果库](../tests/web/test_library.py) · [事件回放](../tests/js/density-results.cjs) |
| U3 | 生成期间取消后无目录和制品登记。提交阶段拒绝取消并发布一次。模拟延迟响应不会覆盖新任务 | [HTTP 取消边界](../tests/web/test_export_cancel.py) |
| U4、U5、U9 | 原包重启重放末点差 0 m，保持修订名并将阻力增大 10% 的副本被拒绝。121 行轨迹 CSV 逐值回读，时间属性与新 NetCDF 一致，按列登记单位。拒绝 0.9 µs 等超精度标签 | [轨道服务](../tests/orbit/test_services.py) |
| U6、U7 | V3 计划移动后修复 29 处失效路径及两个标题锚点。海岸线测试在临时目录生成明确标记的合成折线，另验证本地无底图的警告与纹理 | [文档](../tests/unit/test_document_links.py) · [球面纹理](../tests/unit/test_globe_texture.py) |

**保留项与适用范围。** 按历史模拟用途保留 M1（D3 是同一项）的居中 81 天平均。
原审查脚本 `drivers_check.py` 通过 19/20，`models_tmd.py` 通过 23/24。
未通过的 `N-forecast` 和 `forecast_invariant` 都涉及签发后数据变化，未放宽其断言。
结果适用于资料齐全的历史回算。新界面按运行 ID 取样，旧调用省略 ID 时仍只知道同类页面最近的画面。

**历史结果。** 不自动覆盖旧数据或迁移旧数值。使用旧图件前先核对运行 ID、A/B 顺序、位置和时间。
如原场一致，仅需重新取样或出图。涉及修订、缺测码、极点、闰秒或过早终止的结果需核对原始证据，
按需另建情景重新计算并保留原记录。旧版冻结条件不兼容时仍可打开历史。
验证命令与环境见[构建日志](BUILD_LOG.md#2026-12-14-审查后修复)。

## 4.1.0 本地开发基线

2026-12-14，macOS arm64、Python 3.11.18。相对本地快照 `4.0`，新增
[ResNet 沿轨传播](#resnet-沿轨传播)与[推理优化](#resnet-沿轨推理性能)。
两节的真实权重和性能数据来自合并前的专项验证。

本次合并验证见[构建日志](BUILD_LOG.md#410-本地合并)。未运行原生模型测试。
[官方内核复核](#400-官方内核对照复核)中的纬度口径、D.7、平台及发布权利问题仍未解决。

## 4.0.0 官方内核对照复核

2026-12-14，基于 `e11aa88`，macOS arm64、Python 3.11.18。按[许可复核](RELEASE_RIGHTS.md#2026-12-14-官方内核复核)在临时目录独立编译两个官方内核，未更换应用默认依赖或修改测试。与下方历史记录中的默认安装环境分开计数。

| 检查 | 结果 |
| --- | --- |
| NRL 原版 | GNU Fortran 16.2、NumPy F2PY、pymsis 0.13.0 原接口，未应用启动路径和质量密度补丁。16 项仅依赖 NRL 的测试通过 |
| 双官方内核 | 另将隔离副本中 JB2008 调用接至未改动的 SpaceWx Fortran，记录真实内核标识。全部 27 项原生测试首轮 23 通过、4 失败。临时包漏带构建修订信息导致 NetCDF 断言失败，补记基线提交及临时适配器、两内核 SHA-256 后复测 |
| 最终 `pytest -q -m native_model` | 24 通过、3 失败。上述 16 项已包含在内。3 个 Orekit 固定点均通过密度容差及温度检查，随后在 `tests/model_regression/test_jb2008.py:70` 检查 pyatmos 1.2.7 版本时失败。实际为 `SpaceWx-b18c1607239d`，未放宽断言 |
| 纬度口径 | 当前适配器直接使用 WGS84 大地纬度，官方 Fortran SAT(2) 与移植源码 SAT[1] 注释要求地心纬度。把原基准数值直接送核，三点最大相对误差约 6.87×10⁻⁷。若视作大地纬度按 WGS84 与高度先转换，最大约 8.77×10⁻⁴，超过 2×10⁻⁵。参考点是直接入核的角度；两种坐标路径见下文，未改动基准或生产路径 |
| 观测对照 | 使用 ESA Swarm-C 加速度计反演产品与同期驱动，按 UTC 逐点配对。TMD 核对作者特征、多个随机种子和去除补窗时刻的敏感性。原始数据和统计仅作内部研究，未据此确认科学精度 |

2026-12-14 复核 Orekit 固定提交（Apache-2.0）。[原始用例](https://github.com/CS-SI/Orekit/blob/bdf730121dae7f63db84bcbe6d9bf342d18d7a20/src/test/java/org/orekit/models/earth/atmosphere/JB2008Test.java)对 SATLAT 只做角度转弧度，[底层参数](https://github.com/CS-SI/Orekit/blob/bdf730121dae7f63db84bcbe6d9bf342d18d7a20/src/main/java/org/orekit/models/earth/atmosphere/JB2008.java)注明地心纬度，而[位置向量入口](https://github.com/CS-SI/Orekit/blob/bdf730121dae7f63db84bcbe6d9bf342d18d7a20/src/main/java/org/orekit/models/earth/atmosphere/AbstractJacchiaBowmanModel.java)使用地球形状转换得到的大地纬度。原始点不能同时证明 WGS84 入口转换正确。后续需用独立的地固位置向量及对应密度验证两层契约。

本次没有在默认的 pymsis 修改版二进制及 pyatmos 翻译版上通过全部 27 项。D.7、平台和发布权利门槛仍未满足，不创建正式标签。

## 4.0.0 本地开发基线

2026-12-13，macOS arm64，Python 3.11.18，隔离数据根。下表区分工程一致性、合成场景和科学精度。

| 检查 | 本次证据 |
| --- | --- |
| 安装与质量 | 空环境 `uv sync --locked --offline`，锁文件、Ruff、mypy、pre-commit、sdist 和 wheel 检查通过 |
| 应用工作流 | `verify_web_console.py --clean` 12 项通过，含合成双模型全球场、时序、剖面、扰动、导出、历史与重启。7 个 Node 测试脚本通过 |
| 轨道 | `verify_orbit.py --days 1` 合成恒密度 24 h 完成，1,441 个样本，23,104 次模型调用。另有离线 Orekit 数值参考，范围见[轨道验证](ORBIT_VALIDATION.md#离线参考的来源) |
| TMD 实权重 | `benchmark_tmd_resnet.py --repeats 3` 通过作者编码、受控掩码、随机分布与重放检查。合成 Manual 常量，400 km、0°/0°、K=30、seed=0，得到均值 2.3309234301249185e−12、总体标准差 1.1050944727947709e−13 kg/m³ |
| TMD 全球场 | 同一[手工情景](examples/tmd_resnet_manual.json)，2008-08-08 12:00 UTC、400 km、5° 全球 37×72、K=30、seed=42、块长 1,000、批量上限 32,768。分块与同顺序整阵列的均值和标准差最大绝对差均为 0。TensorFlow 2.18.1、tf-keras 2.18.0，首层探测 GPU:0 |
| 持久性 | 在临时数据库关闭并重开 Service，原网格、历史回读、自动档位重跑的结果哈希均为 `c71d33f1d8a86493d2a6d2ab72440e8e35c305f2d3f640e4a1cd5f7d80ebf2b2`。NetCDF 回读核对两变量、单位、UTC、维序和种子策略 |

以上对照使用合成驱动，不能推断真实观测精度。旧网格的随机序列差异见[模型验证](MODEL_VALIDATION.md#tmd_resnetmodel)。
[发布权利](RELEASE_RIGHTS.md)仍有待核查项，未执行 27 项 NRLMSIS/JB2008 原生测试，双模型 D.7、TMD 独立基准及其他目标平台仍未验收。保留实验状态，不打正式标签。
离线套件结果见[构建日志](BUILD_LOG.md)。


## TMD当前分钟线性补缺

2026-12-11，所有者明确授权当前缺测用双侧有效1分钟OMNI线性补缺，替代上一阶段的当前缺测即停止。
历史仍只平均原始有效分钟。算法/每侧180分钟上限/质量授权的规范见
[模型验证](MODEL_VALIDATION.md#tmd_resnetmodel)。

离线覆盖六量物理单位线性权重、连续当前缺测不递归用补值作端点、后续历史不混入补值、
缺当前标签/历史空窗/无双侧/越上限、真实隔离DuckDB保存端点与原修订/派生质量，
以及本地与在线开关、上游标记interpolated仍按策略拒绝、error选项恢复严格路径。
局部缺当前标签的同步失败仍可使用已存双侧原始端点；其它历史缺标签继续报错。

手动实测使用用户已有OMNI归档的只读连接，Service及真实模型权重运行在临时隔离数据根，
未写回用户观测、历史或结果，也未读根研究目录。模型UTC2024-05-09 12:12，
当前OMNI分钟12:04的六量均缺测：Bx由12:02/12:05补为−3.1966666667 nT，
N由12:02/12:07补为3.336 cm⁻³；密度均值8.2491576513e−12、标准差1.1444706227e−13 kg/m³，
与同输入Manual逐位一致。随后12:10–12:15共6个连续输出点均有限，
每个IMF分量补3个当前分钟、SW N/V/T各补4个，历史有效均值独立保留。
这验证补缺计算/记录和真实权重链路，不宣称填补值为观测或新增科学精度验收。
[实测证据](evidence/tmd_current_linear_2026-12-11.json)。

最终全量pytest594通过、0失败（140.25 s），仅既有pyatmos警告；
Ruff、mypy153源文件、pre-commit、锁文件校验及sdist/wheel构建通过。


## TMD当前分钟缺测诊断

2026-12-11只读核对用户报告的2024-05-09 12:04 UTC：本地HAPI原始CSV与实时官方OMNIWeb
1min均为IMF/太阳风源填充值，计算拒绝该当前值正确。覆盖图统计含填充值的时间标签，
已将图例/摘要/提示明确为存储密度；错误显示剔除原因、模型UTC及8分钟延迟。
[证据](evidence/tmd_current_fill_2026-12-11.json)。未改补缺或质量规则、未写入用户数据。
本次针对性离线测试60通过、0失败（21.63 s）；JS语法与pre-commit全部通过。

## TMD 1分钟历史样本筛选

2026-12-11，按模型所有者新要求修订首轮“任意非法分钟即终止”：IMF Bx/By/Bz、
SW N/V/T 全部使用 `OMNI_HRO_1MIN` 原生分钟样本，先独立筛异常，再求各小时窗口的有效样本均值。
当前、0–3、3–6、6–9、9–12、12–33、33–57小时顺序及8分钟延迟不变。
这是作者nanmean口径的有记录筛选，不是插值或改用小时产品。规则见
[模型验证](MODEL_VALIDATION.md#tmd_resnetmodel)。

离线测试覆盖六量官方填充值（含float32表示）、NaN、非正物理值、suspect质量，独立UTC
窗口逐项均值与有效分母，真实量级磁暴峰值保留、全坏窗口/坏当前值失败，缺标签/非分钟标签失败；
实际隔离DuckDB中验证筛选明细与原修订保留、已有异常点不再触发下载、其它模型默认仍严格，
以及跳过网络窗口后有效但stale的数据不会绕过质量检查。

真实权重在隔离合成分钟数据库中额外验证：N的0–3小时窗口包含1个已存档fill_value，
有效数量179/180，其它历史窗口完整；均值仍为7.24 cm⁻³（双精度累计舍入量级约1e−12）。
同输入转Manual后密度均值/标准差逐位相等，为1.6466484824816386e−12 /
8.615624349213708e−14 kg/m³。来源标partial、算法/剔除量/有效比例及原坏样本修订随结果保存。
该案例为合成驱动+真实模型权重，不是真实观测精度验证。
[实测记录](evidence/tmd_minute_screening_2026-12-11.json)。

最终全量 `.venv/bin/pytest -q`：578通过、0失败（133.14 s），仅既有pyatmos弃用警告。
Ruff、mypy152源文件、pre-commit、105包锁校验及sdist/wheel构建通过。


## OMNI 驱动下载故障修复

2026-12-11，本机默认CDAWeb HAPI持续TLS握手超时，OMNIWeb可连通。
新增同HRO产品备用传输，主连接失败时记录切换并复用会话，连接重试耗尽后停止本轮其余缺口。
不改代理/DNS、不关闭TLS验证、不用小时数据/其它指数替代，不放宽缺测质量策略。

离线新增15项测试覆盖：主连接失败自动备用、同会话不重复连接失败入口、1/5分钟原节律、
原产品标识、参数/坐标/单位、小时返回裁剪、填充值、异常HTML/列数/重复/非节律UTC、
自定义地址不自动切换、两种合成格式数值等价、实际URL与归档/修订回读、失败停止后续缺口、
下一次运行恢复，以及未访问stale窗口不绕过质量检查。

单独用真实官方数据在隔离临时数据库手动 smoke：请求
`2024-05-09 04:27–04:28 UTC` 的 `OMNI_HRO_1MIN`，CDAWeb连接超时后，
OMNIWeb返回并入库15个字段记录，SYM-H=3 nT，该参数覆盖完整；总耗时7.47 s，
本次手工探针将连接超时设为5 s，正式配置仍保留原25 s。其中13个字段为官方填充值、
另2个为有效值，填充值保持missing，不把下载恢复当作整个模型窗口可运行。
未向用户真实数据库写入这次测试数据。[实测记录](evidence/omni_fallback_2026-12-11.json)。
最终全量pytest561通过、0失败（126.60 s），Ruff、mypy、锁文件、pre-commit和构建通过。


## TMD ResNet 数据库默认驱动

2026-12-11，在 `675d399` 后接入默认 Database Provider。离线单元使用合成分钟/日值，
集成通过真实隔离 DuckDB 存取，源与用途明确标为 synthetic，未访问用户真实数据或网络。

| 检查 | 本次证据 |
| --- | --- |
| 窗口/特征 | 全部8组历史按独立UTC条件逐列核对；同输入 Database 与 Manual 的67列float32精确相等 |
| UTC边界 | 闰日、跨年、整分钟、半分钟、分钟末尾小数秒；延迟当前值不多取未来一分钟 |
| 完整性/质量 | 任意缺分钟、缺居中81日端点或非法原值报错；质量标记保留并服从策略，取消后不查库 |
| 默认入口 | 点算 Service、HTTP省略模式、bootstrap、CLI省略模式采用Database，无需手工文件；其它模型默认Automatic |
| 复用 | 同时刻2×3空间广播仅9次产品/参数批读，57小时历史不按位置重复构建 |
| 真实权重 | 2025-01-01 00:00Z、0°/0°、400 km，隔离数据库中的合成常量驱动，K=30、seed=0；Database与Manual密度及标准差逐位相等 |

真实权重结果为均值 `1.6466484824816386e−12 kg/m³`、标准差
`8.615624349213708e−14 kg/m³`，并确认 `ModelService.calculate` 省略模式仍走
`duckdb-omni-tmd-resnet`。[机器可读记录](evidence/tmd_resnet_database_2026-12-11.json)。
这验证数据库驱动链路与手工输入一致，不是历史观测科学基准。
太阳训练文本来源尚待核验，Database明确采用Studio已登记的OMNI 1 AU调整日值，
状态维持experimental；详细数据与缺测规范见[模型验证](MODEL_VALIDATION.md#tmd_resnetmodel)。

本次 `.venv/bin/pytest -q` 为546通过、0失败（121.62 s），仅1个既有pyatmos弃用警告。
Ruff、mypy（150源文件）、JS语法、锁文件与构建检查见[构建日志](BUILD_LOG.md)。


## TMD ResNet 手工单点与批量采样

2026-12-11，在 macOS 27.2.1 arm64、Python 3.11.18、NumPy 2.4.6、
TensorFlow 2.20.0 / tf-keras 2.20.1、CPU 上实测。只用项目内完整真实权重；
手工输入来自作者 Notebook 的常量情景，非真实观测。UTC 2008-08-08 12:00Z、
纬度/经度 0°、高度 400 km，30 次采样、种子 0。

### 单点均值与标准差核对

| 路径 | 密度均值 kg/m³ | 总体标准差 kg/m³ |
| --- | ---: | ---: |
| ModelService → 新适配器 | 2.3013148864110313e−12 | 1.231030683457419e−13 |
| 原作者预测函数，复用同后端随机序列 | 2.3013148895204004e−12 | 1.2310307362870606e−13 |

微小差异来自原函数 float32 单位换算和新运行时先提升 float64 再除以 10¹²，
按预设 rtol=1e−6、atol=1e−19 通过。67 列最终 float32 特征与原函数精确相等；
另冻结两点、各历史列不同、跨闰日/跨年的作者特征 fixture，防止常量掩盖列顺序错误。
同种子、同形状的原生输出及冻结掩码重复调用均逐位相等。

冻结掩码的串行和批量 30 成员最大差为 1.6689300535e−18 kg/m³，
预设逐成员 rtol=2e−5、atol=2e−18；两个不同位置及分块尾批对照通过。
64 组×30 的 pilot 给出均值/标准差对照六倍标准误容差分别为
1.8537780329e−14 / 1.2066372257e−14；另一批独立 holdout 的实际差为
2.6933072227e−15 / 5.5544181784e−16，均通过。
本次同作者流程对照是工程语义证据，未补齐独立作者旧环境或科学观测基准。

### 轨道单点 Dropout 性能

预先加载权重/生成掩码，预热后交替执行四条路径各 12 轮，返回主机后停止计时。
两条 controlled 路径使用相同 Dense/Add 计算图、相同成员掩码和 tf.function，
差别只有 K 次单行调用与一次 K 行调用。表中耗时为 ms，中位数 / P95。

| K | 同掩码逐成员 | 同掩码整批 | 中位加速 | 作者 predict 循环中位 | 常驻原生直接调用循环中位 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 22.678 / 32.220 | 2.474 / 2.595 | 9.17× | 159.332 | 77.113 |
| 30 | 46.984 / 59.295 | 3.107 / 3.226 | 15.12× | 440.457 | 217.981 |
| 60 | 84.631 / 102.176 | 3.966 / 4.122 | 21.34× | 864.132 | 431.100 |

K=30 的网络调用数由 30 降为 1；同掩码可比基线约 15.12×。
相对作者 predict 循环约 141.76×、相对原生 eager 循环约 70.16×，后两者还包含
数据管道、动态图调度和随机数生成差异，不能都归因于组批本身。
本次冷加载 3.077 s、整进程峰值 RSS 929,497,088 字节；未分路径测峰值内存。
该次仅测单点密度采样，当时 `orbit_supported=False`。后续结果见[沿轨传播](#resnet-沿轨传播)。

复现命令及输入/输出契约见[模型验证](MODEL_VALIDATION.md#tmd_resnetmodel)。
[机器可读记录](evidence/tmd_resnet_manual_2026-12-11.json)保留特征、成员结果、环境及全部计时。

本轮最终 `pytest --cov=thermodensity --cov-report=term-missing -q` 共527通过、0失败，
覆盖率91%；TMD专项18项通过。Ruff、mypy、pre-commit、锁文件、差异空白检查及
sdist/wheel构建全部通过。真实权重验证单独运行，普通自动化不加载该制品。


## ResNet 沿轨传播

2026-12-14，在 Apple M5 Max、TensorFlow 2.18.1、tf-keras 2.18.0、GPU:0 使用项目真实权重和隔离数据根。
取合成轨道 fixture 的 400 km、51.6° 初值，简化 EOP，开启 J2、阻力和共转，采用[手工合成情景](examples/tmd_resnet_manual.json)
各分量常量，2025-01-01 00:00 UTC 起算，每 60 s 输出，K=30、种子 0。95 分钟传播包含一个完整升交点周期，
两次均为 114 个接受步、1845 次密度求值，保存的密度、标准差、位置、速度及阻力加速度逐项最大绝对差均为零。
另以相同初值传播 120 s，同掩码整批与逐成员串行的保存样本最大绝对差为密度 7.79×10⁻¹⁹ kg/m³、
位置分量 3.56×10⁻⁹ m 以内、速度分量 1.08×10⁻¹⁰ m/s 以内、累计阻力 Δv 1.35×10⁻¹⁰ m/s 以内。
另用隔离 DuckDB 合成 OMNI 样本和真实权重传播 30 s，冻结重放密度最大差为零。
以上仅验证本机计算路径，未验证多圈多种子收敛、跨设备性能或真实轨道精度。

### ResNet 沿轨推理性能

2026-12-14，本机 Apple M5 Max、TensorFlow 2.18.1、tf-keras 2.18.0、GPU:0。
按[合成 CSV](examples/tmd_resnet_orbit_synthetic.csv)试跑 95 分钟，采用上节的卫星、力模型和采样设置，倾角改为 28.5°。
基线 `0313296` 与优化版分别独立预热后运行，耗时 9.89 s 和 6.02 s，均为 121 个接受步、1962 次密度求值。
96 个输出点的 42 个数值字段及 `drivers_json` 逐项一致。

同进程交替切换旧路径（每阶段传掩码和完整取样）与新路径，顺序为旧新、新旧、旧新。
计时包含 OrbitService.run 的预检、传播和保存，不含首次加载。6 次均与基线的上述 43 个字段一致。

| 路径 | 3 次运行耗时（s） | 中位耗时（s） | 整机 GPU 采样均值 |
| --- | --- | --- | --- |
| 旧 | 10.216、10.618、10.967 | 10.618 | 6.96% |
| 新 | 6.045、5.987、6.547 | 6.045 | 7.86% |

通过 macOS ioreg 约每 0.2 秒读取一次 AGXAccelerator 的 Device Utilization %，旧路径 137 个样本，新路径 80 个样本。
该读数包括其他应用，可能漏掉短时负载，不能据此确定单进程 GPU 占用率。测试期间有其他离线测试，耗时仅供本机参考。
另用两个合成特征点、种子 2026、K=10/30/60 对比新旧逐成员结果，全部精确一致。
[单点基准脚本](../scripts/acceptance/benchmark_tmd_resnet.py)新增 `orbit_resident_batch` 项。

## 测试策略

近100点连续性修复的最新证据见[原始窗口验收](#2026-12-11--近100点连续原始窗口修复验收)。
轨道三维比较与窗口的本次证据见[三维比较验收](#2026-12-11--三维比较与100点窗口验收)。
轨道比较物理量与地面轨迹的本次证据见[扩展比较验收](#2026-12-11--轨道比较物理量与地面轨迹验收)。
轨道比较交互的最新证据见[交互重做验收](#2026-12-11--轨道比较交互重做验收)。

自动化测试必须离线，使用本地 fixture 或 mock，实验样本要标明来源。真实源用于单独的手动 smoke test，以小区间核对接入、查询和重开持久性。已有的 pytest、覆盖率、独立模型回归、uv 锁校验、Ruff、mypy、pre-commit 和构建命令见 [README 测试与构建](../README.md#测试与构建)。缺少既定验收命令的配置时须补足，保留全部检查。

### 单元测试

至少覆盖以下主题。

- UTC 时间解析和时区转换。
- 经纬度网格生成。
- 数组维度和坐标匹配。
- 单位转换。
- OMNI 文件解析。
- GFZ API 解析。
- Kyoto HAPI 解析。
- fill value 处理。
- 缺测区间识别。
- 数据库 upsert。
- 模型输入校验。
- 结果 NetCDF 写入和读取。
- 差值和百分比计算。
- 时间轴、剖面坐标与二维采样形状（起止时刻含端点、步长整除、采样与总点数上限、固定经度或纬度范围、剖面格点分辨率）。
- 剖面绘图的时间与空间边界、轴标签、共用色标和 log₁₀ 与线性色标。
- 驱动时间插值：日与 3 h 档的进度、两点混合、请求默认值与非法值拒绝、三种请求对象透传、解析器拒绝未声明能力的模型、Manual 拒绝、`storm_interp` 的地磁活动声明与「必须搭配线性」的一致性校验、Database Provider 的阶梯与线性取值。

### 集成测试

使用本地 fixture 或 mock 服务验证以下流程。

- 数据下载流程。
- 数据入库和再次查询。
- 自动补齐缺失数据。
- 网络中断后的错误恢复。
- provisional 到 definitive 的数据更新。
- 数据源字段缺失时的降级。
- 多模型任务编排。
- 剖面任务按 `(time, axis)` 广播驱动值，进度总数等于采样点数，历史记录保留完整坐标与固定经度或纬度。
- 线性驱动在相邻已发布样本之间求值：日值与 3 h 档同时核对，且 3 h 档边界不再产生台阶而档内步长保持恒定。

### 驱动模式测试

离线 fixture 或 mock 分别验证 Automatic 原生调用、Database 读取和缺口同步、
Manual 输入错误拦截、模式隔离、来源追溯及网络异常时保持原始库完整。

### 模型回归测试

每个正式模型至少准备若干固定基准点，每点具备以下信息。

- 固定 UTC 时间。
- 固定高度。
- 固定经度和纬度。
- 固定驱动参数。
- 参考输出值。
- 参考来源和容差。

对比 Adapter 输出与官方示例、官方代码或经过核验的参考结果。容差必须根据模型实现和参考数据确定，并写入 [模型验证](MODEL_VALIDATION.md#固定基准密度误差)。

模型回归测试未通过时，模型状态不能标记为正式可用。

### 界面测试

至少核对以下行为。自动化部分由 `tests/web`（真实回环服务 + HTTP）与 `scripts/acceptance/verify_web_console.py` 覆盖，人工部分在浏览器里复核。

- 启动后本地服务可用，浏览器能打开控制台，页面标题与版本正确。
- 在宽窗与窄窗切换全部八个入口，当前页和导航选中项始终唯一。收展侧栏和日志，检查快捷跳转、轨道键盘焦点、模型信息、空状态和无障碍偏好。切换密度输出时，隐藏无关字段并保留输入。切换投影和比较量时，仅在图面与取样运行 ID 都就绪后允许查询。可重复的浏览器检查见 [studio-interface.cjs](../tests/js/studio-interface.cjs)。
- 参数输入和校验（非法 UTC、超范围高度、网格分辨率、Manual 文件）。
- 后台任务运行期间页面仍可操作，只有再次提交被拒绝（409）。
- 进度、阶段与日志实时更新。
- 任务取消后状态为 `cancelled`，已有成功模型仍可打开和导出。
- 计算成功后地图、并列图与差值图更新。
- 按[地图交互要求](REQUIREMENTS.md#地图)核对密度平面/球面、单轨地面/三维、模拟间与参考比较视图的滚轮、触控板/触屏捏合、平移、复位及取消；放大后取样坐标正确、拖动不误选、UTC 更新保留视野。离线手势回归入口为 `node tests/js/view-gestures.cjs`，比较状态与释放另由既有 JS 套件覆盖。
- 轨道三维地球：一圈二体预览和历史结果都显示离线海岸线、每 30° 经纬网及 E/W、N/S 刻度；赤道和本初子午线加亮。拖动和 ITRS/GCRS 切换时地理参照与地球一起旋转，背面标签隐藏；桌面双栏与窄屏画布都能完整显示地球，切换视图会释放几何和标签资源。海岸资源缺失时告警并保留网格。离线几何验证入口为 `node tests/js/orbit-earth.cjs`，HTTP 资源验证见 `tests/web/test_orbit.py`。
- 自然色底图：轨道地球离线加载 2048×1024 JPEG，陆海分布与海岸线、经纬刻度相符，无镜像、颠倒或经度偏移；拖动及 GCRS 时间切换保持对齐。记录 NASA 来源和静态合成性质，加载失败保留单色球、海岸线与刻度；切换视图释放纹理，迟到回调不写入已关闭场景。Node 检查 UV/绕序、色彩空间、过滤与生命周期；HTTP 检查来源哈希、图片尺寸及代表性陆海颜色。
- 地面轨迹能显示离线地图、经纬刻度与当前点；跨日界线不穿越整幅地图连线。轨道分析的复选框允许同时显示多个量、取消部分或全部；各图独立纵轴、同一实际 UTC 横轴，点击任一图与其他图/样本游标联动。常量、缺测、不等间隔时间点分别验证；播放不重复构造地图背景和全部曲线路径。离线检查见 `node tests/js/orbit-plots.cjs`。
- 三维球面视图：全球结果就绪后把「投影」切到「球面」，主显示区在原地图位置换成可旋转球面且不弹出独立窗口；模型、几何高度、UTC 与色标同当前参数一致；经纬网每 30° 一条、赤道与本初子午线加亮，经线标注同时给出该经度的地方平太阳时（UTC + 经度 × 4 分钟），跨日界显式标注 `±1d`，纬线标注位于球面左侧且不与经线标注同排；拖动时标注跟随球面移动、转到背面的标注隐藏；鼠标拖动与触控拖动都能改变水平与垂直角度，松手后按速度惯性旋转并自行停止，垂直角度被限制在 ±78° 内不越过极点；「复位视角」回到初始视角；「视图」选并列时并排出现两个独立球面、各自可拖动并共用色标与标注，切回单模型后第二个球面消失；切回 Plate Carrée 或 Robinson 后恢复 PNG 且球面隐藏；窗口缩放与移动端竖屏下球体完整居中、不被裁切，窄屏时并列视图折为单列；球面视图下点导出给出切换投影的提示；未运行全球结果时提示先运行。
- 保留结果组与比较选择：连续运行同一类模拟超过 8 次后，`GET /api/library?kind=` 仍返回最近 8 组且最新在前；比较页结果类型可在全球网格、定点时间序列、时变剖面之间切换；网格的 A/B 下拉框按结果组分组列出模型，可换选任意保留组合与「交换 A / B」；时序与剖面面板各有一组 A 模型、B 模型下拉框与交换按钮，选项按结果组分组、值为「结果组 ID:模型 ID」，交换后差值与偏差方向翻转；网格 A/B 同组或跨组时，只要 UTC、几何高度、网格与密度单位一致，均可选并列与三种差值视图。相同网格但 UTC 或高度不同时只允许并列，分面标题写明各自 UTC 与高度，请求差值返回明确错误；时序多选最多 4 组、剖面最多 2 组，超限被拒；网格不一致、模型不属于该结果组、结果组已被替换时均返回明确错误；切换数据根后清除原工作区的选择，恢复新工作区的近期结果。空库不显示原结果。
- 多模型偏差统计：同一结果组内两模型完成全球网格后，并列图下方出现「偏差统计」，注明参照为结果 B、绝对偏差为 `模型 − B`、相对偏差以 B 为分母；A 行给出平均偏差、平均绝对偏差、RMS 偏差、最大绝对偏差与平均/平均绝对/最大绝对相对偏差，B 行为参照零值；表内显示有效点/总点，零分母、非有限值、负密度与百分比溢出按差值图同一套掩膜屏蔽并说明原因，没有有效点时显示 `—`；跨组对齐时同样计算统计，未对齐时隐藏统计表并拒绝差值视图；经纬度点查询新增绝对偏差与相对偏差两列，方向与差值图一致，`B = 0` 时相对偏差为 `—`；模拟页点查询仍为模型/密度/驱动三列，交换 A/B 后参照与数值随之更新。定点时间序列与时变剖面在 A、B 对齐时给出同口径的两行统计（剖面按「剖面格点」计数）；未对齐、只有一个模型或扰动值两侧缺少记录时隐藏统计表并说明原因，比较量为扰动值且两侧都有记录时统计对象改为 Δρ、表结构不变。
- 时序与剖面差值视图：结果类型为「定点时间序列」或「时变剖面」并已选定可比较的 A、B 时，「视图」下拉框除叠加曲线/并列分面外列出绝对差、相对差与对数比；逐一切换都能出图，时序差值图为线性纵轴并带零基准线，剖面差值图为 A 相对 B 的一栏差值、色标以 0 为中心对称且标注 `%`（相对差）或 kg/m³（绝对差）；诊断行写明 A/B、公式、单位、屏蔽点数与屏蔽原因。两者都按显式 A、B 模型计算，可同组或跨结果组，只要 UTC 轴、位置与高度一致；剖面另要求同一方向、同一条剖面线与同一分辨率。只选一个模型、UTC 轴或位置不同、剖面线或分辨率不同时下拉框只剩叠加/分面，强制请求差值返回中文原因；先选差值视图再换选到不满足条件的组合时，画面自动退回叠加/分面，不出现空白或长久报错。图内文字全部为可渲染字符，本机无中文字体时也不出现方框。
- 扰动值作为比较量：完成 Δρ 计算后，时序与剖面的「量」下拉框都可选「扰动值 Δρ」。时序改为叠加已保存的曲线，剖面改为并列各模型的分面并共用对称发散色标；两者都只画有记录且与当前结果一致的模型（时序核对 UTC 轴、位置、高度，剖面另核对方向、固定坐标与分辨率），缺少记录的模型在诊断行点名，不补零、不插值；无任何记录时选项置灰并返回中文提示。A、B 都有记录时，视图下拉框给出与密度同形的绝对差 `Δρ_A − Δρ_B`、相对差 `100 × (Δρ_A − Δρ_B) / |Δρ_B|` 与对数比 `log10(|Δρ_A| / |Δρ_B|)`，切换后图与诊断同步更新，图下统计表改按 Δρ 汇总；只有一侧有记录时只保留叠加/分面，强制请求差值返回写明缺少哪一侧的中文错误。
- 切换与响应：从「多模型比较」切回「密度模拟」后，结果、驱动证据与运行历史立即渲染，点击「计算扰动值」在数秒内返回 Δρ 图与统计表，期间页面仍可滚动与切换；展开「查看模型实际驱动、来源与质量」给出摘要（样本数、时间范围、数值范围、来源与质量）并注明完整数组在运行历史与导出文件中，不再出现长时间无响应。

- 固定经纬度和高度的 UTC 时间序列在后台计算，且以 kg/m³ 更新图表。
- 二维时变剖面：分别选「固定经度 · 纬度–时间剖面」与「固定纬度 · 经度–时间剖面」都能运行，横轴为 UTC，纵轴为纬度或经度，颜色表示密度；固定经度或纬度缺填时提交被拒；剖面格点按 5°/2°/1° 生成 91、180 等格点数；log₁₀ 与线性色标可切换且色标标签随之变化；多模型并列共用同一色标；标题含起止时刻、固定经度或纬度与几何高度；切回全球经纬度图后剖面图隐藏，剖面不进入全球网格缓存，可从历史打开并[下载完整数据](DATA_DICTIONARY.md#面板数据下载包)。
- 扰动值面板：定点时间序列或二维剖面出图后，结果区下方出现该面板并标明窗口起止与采样点数；上部按参数分行画出本时间段内的驱动曲线，行首标注参数名与单位，同一行内每个模型一种颜色，悬停浮窗显示时刻、模型、参数名与数值；下部每个模型一张卡片，参考值默认取窗口中位数、`dTc` 为 0，越界、非数字或非整数 `dTc` 提交被拒并给出范围与单位；派生分量（NRLMSIS 的 3 h ap 历史）不出现输入框、只注明随日 Ap 取值，提交时缺失该字段仍可计算，单独指定不同值被拒；点「计算」后返回 Δρ 图与统计表，诊断行注明参考运行 ID、实际常量和「已保存」状态；参考运行在运行历史中为 Manual 记录；`perturbations/` 下出现 JSON 清单与 `.npy` 数组，清空内存缓存后重新请求 `/api/perturbation/inputs` 仍能按源运行 ID 恢复同一 Δρ；重启或切换输出后按源运行及坐标指纹核对扰动值，面板不把旧记录配到新结果；数组被改写或坐标不一致时报出校验原因而不是静默使用。
- 数据缺失和网络失败时显示明确提示。
- 环境参数预览以复选框多选参数，支持搜索、全选与清空；参数行可拖动排序，顺序即时保存并在下次查询时决定子图行序。图表按参数逐行生成子图，标题、单位、图例与坐标轴可读，横轴覆盖所选起止时刻并按真实时间等间隔分格（跨月跨年不跳格），刻度分两行显示月份与日期；鼠标悬停显示竖直参考线和该时刻的 UTC 时间与数值，空结果不显示空白图。
- 导出功能可用，历史可按任务或运行 ID 重新打开与重跑。
- 退出后服务停止，页面显示“本地服务已停止”。

## MVP 验收清单

以下 46 项必须逐项通过，程序能启动只是其中一部分。编号沿用旧规范 §10.2 的分组和条目顺序。勾选表示截至 v1.0.0 本地开发基线已满足，含明确沿用的历史证据。原审计为 44/46，基线复验关闭 A.5 后累计 45/46，D.7 仍未通过。 [实测证据](#实测证据)

### A. 工程和 Git

- [x] **A.1** 可在全新 Python 环境中按 README 安装。
- [x] **A.2** `uv.lock` 与 `pyproject.toml` 一致。
- [x] **A.3** 项目采用 `src` 布局和模块化架构。
- [x] **A.4** Git 仓库已初始化。
- [x] **A.5** `.gitignore` 排除数据库、缓存、原始数据和导出结果。
  已复验仓库根的 `data/`、`appData/`、`appVersion/` 和本机启动器的忽略规则。
- [x] **A.6** 每个阶段有独立、可追踪的 Git commit。
- [x] **A.7** README 包含安装、启动、数据目录、测试和故障排查方法。

### B. 数据系统

- [x] **B.1** 可以下载 OMNI 小时间隔数据并入库。
- [x] **B.2** 可以下载 OMNI 高分辨率数据并保留原始分辨率。
- [x] **B.3** 可以下载 GFZ 的 ap、Ap、Kp。
- [x] **B.4** 可以下载 Kyoto 的 Dst、AE、SYM-H。
- [x] **B.5** 可以查询任意已有时间段。
- [x] **B.6** 数据库重启后数据仍存在。
- [x] **B.7** 缺失时间段可以自动识别。
- [x] **B.8** 开启自动下载后，只下载缺失区间或需要刷新的区间。
- [x] **B.9** 网络断开时保留已有数据，并提示缺失项。
- [x] **B.10** fill value 不会被当作真实观测值。
- [x] **B.11** 数据来源、版本、时间分辨率和质量标识可查询。

### C. 模型计算

- [x] **C.1** NRLMSIS 2.1 通过固定基准点回归测试。
- [x] **C.2** JB2008 通过固定基准点回归测试。
- [x] **C.3** 两个模型的单位、时间和经纬度定义已核验。
- [x] **C.4** 模型输入缺失时会阻止计算或给出明确、可配置的处理结果。
- [x] **C.5** 模型超出适用高度时会阻止或明确警告。
- [x] **C.6** DTM 只有在代码、许可和回归测试通过后才能标记正式可用。

### D. 全球网格和地图

- [x] **D.1** 指定 UTC 时间和高度后，可以计算全球密度场。
- [x] **D.2** 默认 2° 网格输出维度为 91 × 180。
- [x] **D.3** 经纬度和密度数组一一对应，没有转置或错位。
- [x] **D.4** 密度单位为 kg/m³。
- [x] **D.5** 可以显示 log10 密度图。
- [x] **D.6** 地图有经纬度、海岸线、色标和单位。
- [ ] **D.7** 至少两个正式可用模型可以在同一网格上比较。
  同网格比较已实测。NRLMSIS 2.1 和 JB2008 的注册状态均为 `experimental`，正式使用和分发许可仍待确认。
- [x] **D.8** 多模型比较可以统一色标。
- [x] **D.9** 差值图的计算公式和单位明确。

### E. 结果管理

- [x] **E.1** 可以导出 NetCDF。
- [x] **E.2** 可以导出 CSV 和 Parquet。
- [x] **E.3** 可以导出 300 dpi PNG。
- [x] **E.4** 文件包含模型、时间、高度、网格、驱动来源和软件版本。
- [x] **E.5** 可以查询历史运行记录。
- [x] **E.6** 相同输入可以命中缓存；输入数据改变后不会错误命中旧缓存。

### F. 稳定性和代码质量

- [x] **F.1** 所有自动化测试通过。
- [x] **F.2** Ruff 检查通过。
- [x] **F.3** mypy 检查通过，或明确记录无法静态检查的第三方边界。
- [x] **F.4** 后台任务不会冻结界面：计算在 `Job` 线程中进行，页面轮询状态，期间仍可切换页面与调整显示选项。
- [x] **F.5** 网络异常不会导致应用崩溃。
- [x] **F.6** 数据库损坏或写入失败时有明确错误提示。
- [x] **F.7** 用户取消任务后资源得到释放。

## 正式发布门槛

最终发布前必须完成以下检查。

1. 在干净环境重新安装。
2. 执行全部自动化测试。
3. 执行代码质量检查。
4. 执行模型基准点回归测试。
5. 执行至少一次完整全球网格计算。
6. 执行多模型对比。
7. 检查 NetCDF 文件及元数据。
8. 检查数据库重启后的持久性。
9. 检查网络断开时的行为。
10. 检查 Git 工作区和提交历史。
11. 更新版本号和 CHANGELOG。
12. 生成最终验收报告。

只有全部必需项通过，才可以打正式版本标签（如 `v0.1.0`）。出现未通过项时必须标记为未完成，严禁声称已全部验收。正式发布还需 [MVP 清单](#mvp-验收清单) 全部通过、确认项目及第三方发布权利，并实测目标平台。 [发布权利核查](RELEASE_RIGHTS.md)

## 实测证据

### 2026-12-10 · 3.1.1 版本固定与整合

将模拟命名/回收站、轨道演化比较及显示/逐圈缓存三个提交整合为 3.1.1 开发基线。
本次完整非原生离线套件 **476 通过、0 失败、27 取消选择**；四份 Node 离线
脚本、五份前端语法检查、质量钩子、锁文件校验与 sdist/wheel 构建全部通过。
包元数据、锁文件、安装后运行时、三个 CLI 和两个构建产物元数据均为 3.1.1。
命令与环境说明见[本次构建日志](BUILD_LOG.md#2026-12-10--固定-311-并整合-main)。
本轮未运行原生模型或新增浏览器人工验收，不关闭既有真实轨道、目标平台与
发布权利事项，不创建正式标签。

### 2026-12-10 · 模拟命名与彻底删除

全量非原生离线 457 通过、0 失败、27 取消选择；后续删除墓碑读取拦截专项
122 通过，最终命名/永久删除专项 7 通过。旧 UUID 目录兼容、原科学文件哈希保全、
共享文件最后引用、确认/取消/失败回滚、中断暂存恢复、符号链接及 v7→v8 迁移均有
离线测试。隔离页面核验 Run3 默认值、自定义名、历史改名、新模拟及回收站入口，
页面 error 日志为空。质量钩子、前端检查与构建通过，详情见
[本轮构建日志](BUILD_LOG.md#2026-12-10--轨道模拟命名历史改名与回收站彻底删除)。
不增加原生模型、真实轨道或目标平台验收结论。

### 2026-12-10 · 3.1.0 物理计算审查

修复近赤道初值转换精度、上下高度事件顺序、终点阶跃积分和不可表示的输出间隔
四类缺陷。修复后完整非原生离线套件 **450 通过、0 失败、27 取消选择**；
状态/传播专项 40 通过，Ruff、格式、mypy、pre-commit、前端几何/绘图、锁文件、
sdist/wheel 和三个 CLI 版本检查通过。包及运行时版本统一为 3.1.0 本地开发基线。
八项缺陷回归先复现失败再验证修复，另四项新增一致性/合法时间轴测试。
命令、科学误差门槛与文件范围见[当期构建日志](BUILD_LOG.md#2026-12-10--310-物理计算审查与缺陷修复)。
本次未执行原生密度内核，不替代 V06/V07、真实轨道和完整发布验收，不创建正式标签。

### 2026-12-08 · 轨道模拟开发增量

新增状态/坐标、参数、传播、独立基准、存储及 HTTP 流程测试。专项 `tests/orbit tests/web/test_orbit.py` 41 通过；最终完整离线套件 `pytest -q -m "not native_model"` 379 通过、0 失败、27 取消选择。两个原生后端未在本轮执行，不能计为通过。Ruff、格式、mypy、锁文件和两份前端脚本语法检查通过。独立参考、阶段限制及当前性能证据见 [轨道验证](ORBIT_VALIDATION.md) 与 [构建日志](BUILD_LOG.md)。完整 v3 及正式发布门槛尚未满足。

### 2026-12-08 · 确认 v2.1.0 本地开发基线

当前工作区的路径相对化、副本隔离、跨副本启动与历史残留清理统一纳入 2.1.0。版本号从 2.0.0 提升到 2.1.0，`pyproject.toml`、`uv.lock`、README、运行时包元数据和 `/api/bootstrap` 保持一致。测试中的版本断言改为读取包元数据，不再把旧版本号写死。

本轮没有完成[正式发布门槛](#正式发布门槛)要求的全部真实模型、完整全球网格、NetCDF、网络断开和目标平台验收；D.7 与第三方分发权利也仍有未决项。因此 2.1.0 继续标记为本地开发基线，不创建正式 Git 标签。

| 核验 | 结果 |
| --- | --- |
| `.venv/bin/uv lock --check` | 通过，解析 75 个包；项目锁定版本为 2.1.0 |
| `env -u PYTHONPATH .venv/bin/python -c "import thermodensity; print(thermodensity.__version__)"` | `2.1.0` |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 364 通过、0 失败（69.09 s）；仅保留 pyatmos 的 `pkg_resources` 上游弃用警告 |
| `ruff check .`、`ruff format --check .`、`mypy src/thermodensity scripts` | 通过；174 个文件格式正确，109 个源文件类型检查通过 |
| `node --check`、`zsh -n`、`git diff --check` | 前端脚本、macOS 启停脚本与差异检查通过 |
| `python -m build --no-isolation` | sdist 与 wheel 构建成功，文件名和 wheel `METADATA` 均为 2.1.0 |
| `scripts/acceptance/verify_web_console.py --clean` | `status=passed`，12 项检查全部通过，bootstrap 报告 2.1.0 |

### 2026-12-07 · 合并扰动值比较分支并确认 v2.0.0

`feat/comparison-deviation-metrics` 以快进方式并入 `main`（10 个提交，无冲突），项目版本由 1.3.0 提升到 2.0.0。本轮核对的是版本一致性、回归结果与推送前的仓库状态；[正式发布门槛](#正式发布门槛) 中的干净环境安装、完整全球网格、多模型对比、NetCDF 元数据、目标平台实测与最终验收报告未在本轮执行，因此 2.0.0 只是本地开发基线，不打版本标签。

| 核验 | 结果 |
| --- | --- |
| `git merge-tree --write-tree main feat/comparison-deviation-metrics`、`git merge --ff-only` | 预检无冲突，快进 10 个提交至 `24fe2cd`，不产生合并提交，工作区干净 |
| `uv lock --check`、`env -u PYTHONPATH uv sync --locked` | 锁文件与 `pyproject.toml` 一致；可编辑包由 1.3.0 重装为 2.0.0 |
| `python -c "import thermodensity; print(thermodensity.__version__)"` | `2.0.0`，与 `pyproject.toml`、`uv.lock` 及 `/api/bootstrap` 断言一致 |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 362 通过、0 失败（70.92 s），与合并前基线一致 |
| `ruff check src tests scripts`、`ruff format --check`、`mypy src`、`node --check static/app.js` | 通过（159 文件格式、103 源文件类型检查） |
| `scripts/acceptance/verify_web_console.py --clean` | `status=passed`（12 项检查），`failures` 为空 |

### 2026-12-07 · 扰动值的差值视图与偏差统计

「量」选到扰动值后，视图下拉框此前只剩叠加/分面，统计表也被隐藏；用户无法像密度那样比较两个模型的 Δρ。本轮把同形的三种差值视图与两行统计接到 Δρ 上，密度分支不变。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 362 通过、0 失败（68.85 s），基线 359 |
| `tests/unit/test_grid_comparison.py`（22 项，新增 2 项） | `compare_perturbations()`：负值保留、相对差除以 `\|Δρ_B\|`（`-3 / \|1\| → -400%`）、对数比取幅度比、非有限/零分母/零分子的屏蔽计数逐项正确；`perturbation_summary()`：负扰动计入绝对族（3/4 点）、零参照只影响相对族、`mean = 2/3`、`max \|Δ\| = 3`、相对族 `mean = 0`、`max \|%\| = 100` |
| `tests/web/test_console.py`（39 项，新增 1 项、改写 2 项） | 时序：只有 A 有 Δρ 时 `views == ["overlay"]`、`analysis is None`、强制 `diff:absolute` 报「A、B 都有已保存的 Δρ」；两侧都有后 `views` 为四种，`analysis.quantity == "perturbation"`、`total_points == 4`，三种差值分别返回 `Δρ_A − Δρ_B` / `100 × (Δρ_A − Δρ_B) / \|Δρ_B\|` / `log10(\|Δρ_A\| / \|Δρ_B\|)`，换回密度仍是 `A − B`。剖面：同组两模型都算过 Δρ 后同样给出四种视图，`diff:relative` 出 PNG 且诊断含「差值对象是两侧已保存的 Δρ」，统计按 `4 × 37` 个剖面格点计数 |
| `scripts/acceptance/verify_web_console.py --clean` | `status=passed`（12 项检查）；`section_workflow` 新增同组双模型剖面：两个模型各算一次 Δρ 后 `views == ["panels", "diff:absolute", "diff:relative", "diff:log10"]`，`analysis.quantity == "perturbation"`，`diff:relative` 的 `formula` 含 `\|Δρ_B\|` 并出 PNG；返回 `perturbation_difference_views` |
| `ruff check src tests scripts`、`ruff format --check src tests scripts`、`mypy src`、`node --check static/app.js` | 通过（159 文件格式、103 源文件类型检查） |

公式的两个改动都来自「Δρ 有符号」这一事实：相对差若沿用 `Δρ_B` 作分母，B 为负时「扰动增大」会被画成负百分比；取 `|Δρ_B|` 后密度（ρ 恒正）与原式逐点相同，因此不需要两套公式。对数比对负数无定义，改取幅度比并在图例写明 `|Δρ|`。统计表只是把掩膜从「负值剔除」换成「保留负值、只剔零分母」，指标与列不变。

### 2026-12-07 · 剖面比较量支持扰动值

剖面的比较面板此前没有「量」控件，`/api/section` 也不解析 `quantity`，因此剖面无法选择扰动值；同时 `_perturbation_record_for()` 读剖面记录时没有传递方向、固定坐标与分辨率，存储用空几何重算指纹，已保存的剖面 Δρ 会被判成「与当前结果不一致」，即便补上控件也会显示为不可用。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 359 通过、0 失败（71.31 s），基线 358 |
| `tests/web/test_console.py`（37 项，新增 1 项） | 计算前 `quantities == {density: True, perturbation: False}` 且请求 `quantity=perturbation` 报「没有已保存的扰动值」；给 synthetic-b 算完 Δρ 后同一请求返回 `mode="perturbation"`、`panels == 1`、PNG，诊断行点名 `first` 未绘制并给「参考运行」；`selection.quantity == "perturbation"`、`analysis is None`、`views` 只含 `panels`；清空 `state.perturbations` 后仍能恢复（验证剖面指纹带几何）；`diff:relative` 报「只提供并列分面」；换回密度后三种差值视图与 `total_points == 4 × 37` 的统计表恢复 |
| `scripts/acceptance/verify_web_console.py --clean` | `status=passed`（12 项检查）；`section_workflow` 返回 `perturbation_panels = 1`，并断言 `/api/perturbation/inputs` 的 `kind` 为 `section`、`selection.quantity` 为 `perturbation`、`analysis` 为空、`quantities` 两项均可用 |
| `ruff check src tests scripts`、`ruff format --check src tests scripts`、`mypy src`、`node --check static/app.js` | 通过（159 文件格式、103 源文件类型检查） |

扰动值的选法与时序同源：同一个 `fillQuantitySelect()` 依据 `quantities[].available` 启用或禁用选项，同一个 `PerturbationStore` 按源运行 ID 与剖面几何校验记录，同一个「只画已有记录、不补零」的取舍。区别只在呈现：时序叠加曲线，剖面并列分面并共用对称发散色标，因此剖面额外要求 A、B 同方向、同固定坐标、同分辨率与同一 UTC 轴。

### 2026-12-07 · 时变剖面的 A/B 选择与相对差

剖面的三种差值此前只能按「恰好两组、模型集合与顺序一致」逐模型配对；两个结果组各含一个不同模型时，下拉框只剩并列分面，相对差不可用。本轮让剖面与时序共用同一套 A/B 解析、差值内核、掩膜与偏差统计。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 358 通过、0 失败（66.64 s），基线 356 |
| `tests/web/test_console.py`（36 项，新增 1 项） | 两组各含一个**不同**模型时 `views == ["panels", "diff:absolute", "diff:relative", "diff:log10"]`，`selection.a/b` 为「结果组:模型」；`diff:relative` 返回 `formula="100 × (A − B) / B"`、`unit="%"` 且出 PNG，诊断行 `A = second`、`B = first`；`analysis.rows` 两行且 `total_points == 4 × 37`；交换后参照改为新 B、绝对偏差整行反号；只给 `b` 报「请先选择 A 模型」，未知模型报「不包含该模型」，不同剖面线报「相同的固定坐标」 |
| `tests/unit/test_section.py`（20 项，新增 1 项） | 单对差值的面板标题为 `Second − First · difference latitude–time section`，色标标签保留 `100 × (A − B) / B [%]`，图内无中文字形；标题数量与面板数量不符时明确报错 |
| `tests/web/test_library.py`（9 项） | 剖面响应的 `selection` 改为与时序同构的 `{results, a, b}`，默认 A/B 为跨组的同一模型；分面标题仍为 ASCII |
| `scripts/acceptance/verify_web_console.py --clean` | `status=passed`（12 项检查、3.31 s）；新增 `section_workflow`：两个单模型结果组（synthetic-a / synthetic-b）产出三种差值视图，`diff:relative` 为 `%`，交换后参照与均值反号 |
| `ruff check src tests scripts`、`ruff format --check src tests scripts`、`mypy src/thermodensity scripts`、`node --check static/app.js` | 通过（159 文件格式、111 源文件类型检查） |

剖面的 A/B 与时序完全同源：`_result_refs()` 解析引用与默认配对，`compare_fields()` 提供同一掩膜下的 `Difference`，`_pair_analysis()` 生成同一张两行表；差别只有计数名词（剖面格点 / 采样点）与未对齐时的措辞（并列分面 / 叠加曲线）。

### 2026-12-07 · 扰动值持久化与时序比较的 A/B 选择

此前 Δρ 只存在内存中，结果一变即失效，也无法参与比较；时序比较只能按「恰好两组、模型集合一致」出差值图，没有 A/B 选择。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 356 通过、0 失败（68.53 s），基线 348 |
| `tests/unit/test_perturbation.py`（29 项，新增 5 项） | 时序与剖面记录往返（`inputs`/`stats`/`axis`/`fixed`/`resolution_deg` 一致）；篡改 `.npy` 后 `load()` 返回「数组校验失败」而不是数据；缺源运行 ID 与形状不符被拒；`draw_perturbation_deltas()` 对形状不符的 Δρ 抛 `Perturbation delta shape differs from the current result`，形状一致时照常出图 |
| `tests/web/test_perturbation_console.py`（8 项，新增 1 项） | 计算后 `perturbations/` 下有 `<key>.json`+`<key>.npy`，清单含 `version`/`fingerprint`/`array_sha256`/`source_run_id`/`reference_run_id`/`inputs`；清空内存缓存后重开结果仍恢复 Δρ，诊断行显示「已保存」 |
| `tests/web/test_console.py`（35 项，新增 2 项） | 显式 A/B：默认 `selection.a/b` 非空且不同、跨组指定后 `analysis.rows` 的 `result_id` 顺序正确、交换后参照与 `mean` 反号（`±1e-15`）、`a=<组>:missing` 报「不包含该模型」、仅给 `b` 报「请先选择 A 模型」；扰动值：计算前 400「没有已保存的扰动值」，一个模型算完为 1 条曲线并点名缺失模型，两个模型算完为 2 条，`analysis is None`、`views` 只含 `overlay`，诊断含「只提供叠加曲线」 |
| `scripts/acceptance/verify_web_console.py --clean` | `status=passed`；`series_workflow` 返回 `selection.a = series-…:synthetic-a`、`selection.b = series-…:synthetic-b`、三种差值视图与两条不同结果组，`A = synthetic-a` 的标签与交换后的 `A = synthetic-b` 均按选择生成；`perturbation.series_perturbation_curves = 1`（仅 A 有 Δρ，B 被点名未绘制） |
| `ruff check src tests scripts`、`ruff format --check src tests scripts`、`mypy src/thermodensity scripts`、`node --check static/app.js` | 通过（159 文件格式、111 源文件类型检查） |

Δρ 的可追溯性由文件本身承担：清单记录源运行与参考运行 ID、实际常量驱动、统计量、剖面几何，并用时间轴与坐标的指纹加数组 SHA-256 校验。因此「清空内存」不再是正确性前提，换结果时也不会出现旧 Δρ 被套用的情形。

### 2026-12-07 · 时序与剖面的差值视图、控制台溯源摘要

比较页此前只有网格有差值视图，时序与剖面只能叠加或并列；同时结果载荷把逐点驱动数组整包发给页面，从比较页切回密度模拟后点「计算扰动值」会让标签页长时间无响应。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 348 通过、0 失败（64.27 s） |
| `tests/unit/test_provenance.py` | 7 通过：`count` 计元素总数（含空值）、`valid` 只计有限值、`median`、时间标签首尾、3 维 `shape`、来源 8 条 + `omitted`、标量驱动 `shape == []`；真实尺寸记录摘要 `< 20 kB` 而原始 `> 2 MB` |
| `tests/web/test_console.py`（新增 3 项） | 时序与剖面各三种差值视图 200 且出 PNG，`views` 为 `overlay/panels + diff:absolute/diff:relative/diff:log10`，诊断含「屏蔽 0 点」；单组请求 400「恰好选择两组」，未知键 400「未知差值类型」，未对齐 400「同一 UTC 轴」，不同剖面线 400「相同的固定坐标」，只选一组时剖面 `views == ["panels"]`；前端下拉框、`view` 参数、回退一次与 `MAX_CODE_CHARS` 静态检查 |
| `tests/unit/test_section.py`、`tests/unit/test_time_series.py`（新增 3 项） | 差值图对称范围 `vmin == −vmax`、`RdBu_r`、每模型一栏标题、线性纵轴 + 零基线、图内文字无中文字形；模型数不匹配明确报错 |
| `tests/web/test_library.py::test_section_comparison_uses_one_panel_per_group` | 通过；分面标题为 ASCII（`121.47°E latitude section`），不再出现方框 |
| 负载实测（Chrome + CDP，合成工作区） | 修复前 `/api/results?page=simulation` 记录 41,789,561 字节（`inputs` 27.2 MB、`request` 1.7 MB），页面文本节点 68,440,783 字符，赋值 240 ms、布局 1371 ms；修复后同页 `provenance-text` 仅 3,619 字符、DOM 1,085 节点、JS 堆 2 MB |
| 浏览器端流程（同一 CDP 脚本） | 比较页时序「视图」下拉框为 `overlay/diff:absolute/diff:relative/diff:log10`，逐一切换图片均更新且诊断显示对应公式（`A − B [kg m-3]`、`100 × (A − B) / B [%]`、`log10(A / B) [1]`）；切回叠加恢复叠加图。把选择收到一组而当前视图仍是 `diff:absolute` 时，下拉框自动退为 `overlay` 且图片照常显示，无报错面板。回到密度模拟点「计算」后 Δρ 图与 2 行统计表在 403–405 ms 内出现，点击后立即执行的一次强制布局为 0 ms，页面未阻塞 |
| 扰动内核复测（`.workbuddy/tmp/repro_hang.py`、`stress_figures.py`） | 连续 6 轮参考运行 + Δρ 渲染均 0.17–0.21 s，证明点击后的等待不是计算本身卡住 |
| `ruff check src tests`、`ruff format --check src tests`、`mypy src` | 通过（150 文件格式、102 源文件类型检查） |

差值视图与网格差值图共用 `compare_fields()` 与其掩膜，因此同一对结果在三类视图、网格差值图与偏差统计里屏蔽的点一致。摘要是显式省略而不是静默填补：记录带 `per_point_arrays: "summarized"` 与说明，逐点数组只留在 `model_runs`、导出文件与运行历史详情中，需要逐点核对时必须走那两条路径。

### 2026-12-07 · 多模型比较的偏差统计

多模型比较此前只有并列图与差值图，没有按模型汇总的偏差指标。本轮在不改变并列、差值与点查询交互的前提下，为每个模型结果补上相对偏差与绝对偏差统计：参照固定为结果 B，与 `A − B` 及相对差分母一致；统计、差值图和点查询共用同一套掩膜。

| 核验 | 结果 |
| --- | --- |
| `tests/unit/test_grid_comparison.py` | 20 通过：原有差值公式/掩膜与坐标不一致拒绝；新增参照分母（2 → 4 为 +100%）、零分母只剔除相对族、负值/非有限/空数组、百分比溢出、大数均值/RMS/中位数不溢出、形状不一致、与差值图掩膜/方向一致，以及单点查询 8 组参数 |
| `tests/web/test_library.py` | 9 通过：原有保留、手动 A/B、跨组只并列、网格拒绝、时序、剖面与切换数据根；新增 `test_comparison_reports_per_model_deviations_against_b`（A/B 两行、参照 B、A 行 `−1e-15`、B 行零值、点查询两列与参照说明）与比较表静态列检查；跨组样例断言 `analysis.rows == []` 且点查询偏差列为 `—` |
| `tests/web/test_console.py::test_grid_run_map_sample_and_comparison` | 通过；模拟页点查询仍为模型/密度/驱动三列，未被比较页的新增列影响 |
| `env -u PYTHONPATH .venv/bin/pytest -q -m "not native_model"` | 307 通过、27 取消选择（58.74 s） |
| `scripts/acceptance/verify_web_console.py --clean` | `status=passed`；网格检查返回 `deviation_rows=2`，比较点查询 5 列且消息含「偏差参照 B」 |
| `ruff check .`、`ruff format --check .`、`mypy src/thermodensity scripts`、`node --check src/thermodensity/web/static/app.js` | 通过（文件数与类型检查结果见本轮构建日志） |

统计在内核层由 `deviation_summary()` 与 `single_deviation()` 提供，Web 层由 `StudioState._comparison_analysis()` 组装 `analysis`，页面渲染成分组表。参照 B 是差值公式 `A − B` 的分母，因此 A 行与差值图方向一致，B 行为零参照；这不是把 B 当作观测真值，跨模型差异也不能单独归因于模型物理。

### 2026-12-04 · 球面经纬网标注与保留结果组比较

球面视图原先只有纹理，没有任何坐标信息，并列视图也只显示第一个模型；比较页与模拟页都只绑定最新一组结果，时序无法比较。本轮补上经纬网与地方平太阳时标注、两个独立球面，以及按类型保留最近 8 组结果并手动选择比较对象的能力。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/pytest -q -m "not native_model"`（`--basetemp` 指向工作区） | 290 通过、1 失败、27 取消选择（61.60 s）；失败项为 `test_backup_uses_filesystem_spelling_for_ap_paths` 的沙箱 `mkdir(exist_ok=True)` 行为，单独复跑同样失败，与本次改动无关 |
| `tests/web/test_library.py` | 7 通过：每类保留 8 组且最新在前、比较页手动 A/B 与默认最新组、跨组只并列不差值、网格不一致拒绝、时序叠加 2 组（`mode=compare`、`curves=2`、诊断含「未插值对齐」）、剖面并列与方向校验、切换数据根清空、双球面与差值球面 |
| `tests/web/test_globe.py` | 8 通过：单模型纹理与缓存复用、经纬网 11 条经线/5 条纬线与地方时（`12:00`、`14:00`、`02:00`）、跨日界 `day_offset=-1` 与 `UTC-10:00`、并列球面需要两个结果且单模型默认不选 `both`、手动色标、无结果报错、页面钩子、平面接口拒绝球面投影 |
| `tests/web/test_console.py::test_static_assets_reference_existing_elements` | 通过：`app.js` 引用的元素 id 与 `data-globe-*` 钩子在 `index.html` 中都存在 |
| `pytest -q tests/model_regression` | 10 通过 |
| `ruff check .`、`ruff format --check .`、`mypy src/thermodensity scripts` | 通过，175 个文件格式正确，109 个源文件无类型问题 |
| `node --check static/app.js`、`node --check static/globe3d.js` | 通过 |
| 标注几何实测（Node 加载随包 three.js r155 + 最小 DOM/渲染器桩执行 `globe3d.js`） | 默认视角生成 15 个标注（11 经线 + 4 纬线），其中 8 个可见：`60°W/30°W/0°/30°E/60°E` 带 `12:00`，`30°S/30°N/60°N` 在左侧；赤道标注按设计不与经线标注同排；拖动 150 px（约 47°）后可见经线集合变为 `90°W…0°`，转到背面的标注被隐藏；重复 `setAnnotations` 不产生重复元素 |
| 投影验算（真实 three.js 矩阵，520×420 舞台） | 0°E 锚点投影落在 x=260（正中），±30° 关于中心对称；纬线标注随俯仰在侧翼移动，`cosθ` 低于该相机距离的地平线阈值（`1/d≈0.29`）时隐藏 |
| 无头 Chrome 界面复核 | 未执行：本沙箱内 Chrome 以 `--headless` 启动即崩溃（crashpad 报错、无截图产出），因此改用上面的 Node 通道核对标注几何，未做像素级目视核对 |

球面标注由 `web/render.py` 的 `local_mean_solar_time()` 与 `_globe_annotations()` 提供数据、`static/globe3d.js` 投影成 DOM 元素；结果库与选择解析在 `web/library.py` 与 `StudioState._comparison_selection()`。标注几何的 Node 复核只证明投影与淡出逻辑按几何计算工作，不代表任何模型的科学结果；地方平太阳时是由经度推算的坐标时间，不是行政时区。

### 2026-12-04 · 平静参考的 3 h ap 历史改由日 Ap 常量推导

扰动值面板原先为 NRLMSIS 的 `ap_history` 单独提供 6 个输入。平静参考按定义取稳定的平均活动水平，逐个填写 3 h 历史既没有观测依据，也容易被误填成某段暴时过程。现在模型在 `DriverRequirement.quiet_reference_from` 中声明派生关系（`ap_history` ← `Ap`），面板只保留 `F10.7`、`F10.7_81d`、`Ap` 三个输入，六个历史分量全部取 Ap 常数；派生分量不要求提交，旧客户端若仍提交且数值不同会被明确拒绝，不静默忽略。

| 核验 | 结果 |
| --- | --- |
| 真实 MSIS 元数据（合成驱动，`Ap=8`） | `reference_inputs` 返回 `F10.7`、`F10.7_81d`、`Ap` 三个独立输入与 `ap_history`（`derived_from=Ap`，`width=6`）；只提交前三项即可解析，`ap_history` 形状 `(3, 6)` 且全部分量为 8 |
| 真实 NRLMSIS 2.1 控制台流程（2024-05-10 00–03 UTC，Automatic storm，400 km，10°N 120°E，临时数据根） | `/api/perturbation/inputs` 只列出 `F10.7=233.2`、`F10.7_81d=176.2`、`Ap=105` 三个输入，`ap_history=105` 且 `derived_from=Ap`；按浏览器实际载荷只提交前三项即完成 Δρ 计算，诊断行为 `Ap=105、ap_history=105（随 Ap）`；额外提交 `ap_history=3` 返回 400 |
| pymsis 实际入参（`Ap=11`，monkeypatch 捕获 `aps`） | 一行 7 列全为 11，`geomagnetic_activity=-1`，仍走 storm-time 开关；日 Ap 与 6 个历史分量同值 |
| 参考运行来源 | `ap_history` 的 `source_version` 为 `manual constant from Ap`，其余仍为 `manual constant`，`quality_flags` 不变 |
| 冲突提交 | 额外提交 `ap_history=3` 时返回 400「ap_history 由 Ap 推导，不接受单独指定的参考值」；提交与派生值相同的数值照常接受，兼容旧页面 |
| `tests/unit/test_perturbation.py` | 24 通过：新增派生值复制、源驱动缺失时退回独立输入、重复值兼容与冲突拒绝，既有中位数、`dTc=0`、Manual 常量与绘图用例保持通过 |
| `tests/unit/test_model_contract.py` | 31 通过：新增 `test_quiet_reference_derives_the_ap_history_from_daily_ap`，确认只有 `ap_history` 声明派生且源 `Ap` 存在 |
| `env -u PYTHONPATH .venv/bin/pytest -q -m "not native_model"` | 281 通过、0 失败、27 取消选择（48.29 s） |
| `scripts/acceptance/verify_web_console.py --clean` | 11 项通过、0 失败 |
| `ruff check .`、`ruff format --check .`、`mypy src/thermodensity scripts` | 通过，154 个文件格式正确、108 个源文件无类型问题 |

结论：平静参考的 7 个 ap 输入值全部等于用户填写的日 Ap 常数，面板只索取一个 ap 值。这是合成参考对「该时段活动水平稳定」的建模假设；Automatic 与 Database 的真实暴时历史仍按 20 个 bin 逐项解析、核对与登记，未做任何简化。上文 2026-12-04「扰动图纵轴刻度与 MSIS ap 输入核对」中「平静参考把用户常数填入 6 个历史分量（另有独立的日 Ap 输入）」的描述由本条取代，其余结论仍有效。

### 2026-12-04 · 扰动图纵轴刻度与 MSIS ap 输入核对

扰动值面板的驱动图原先直接把「数据范围上下各留 8% 余量」的边界当刻度标签，于是出现 `-0.52`、`187.1` 这类并非数据值的数字，ap 指数甚至显示为负。现改为先取该行数据的真实最小/最大值，再按 1/2/5×10ⁿ 取整生成至多 4 个刻度，绘图范围取首末刻度，刻度线与数值一一对应。向量驱动在行标题注明分量数，参考值卡片注明常数填入全部分量。

| 核验 | 结果 |
| --- | --- |
| 无头 Chrome（合成模型 preview-a/b，37 个 UTC 采样点） | F10.7 数据 125.0–182.9 → 刻度 `120 / 160 / 200`；Ap 数据 11.0–29.0 → 刻度 `10 / 20 / 30`，不再出现负值；`ap_history` 行标题为 `ap_history · index · 6 个分量`，实际绘制 12 条线（2 个模型 × 6 个分量），线型依次为实线、`7 4`、`2 3`、`9 3 2 3`、`14 4`、`9 3 2 3 2 3`；图例同时列出模型颜色与「分量 1–6」线型；浮窗按模型列出 `#1 … #6` 六个数值；参考值卡片注明「ap_history 含 6 个分量，该常数填入全部分量」；控制台无报错 |
| 真实 GFZ ap（2024-05-10 12:00 UTC，只读查询 `data/db`） | 20 个 3 h bin 前 8 个为 `[22, 7, 9, 12, 12, 7, 9, 4]`；按 `history_columns` 得到 6 个历史分量 `[22, 7, 9, 12, 6.125, 5.125]`，与日 Ap `12` 组成 7 列 |
| 截获 pymsis 入参（同一时刻、Manual 驱动） | `aps = [[12.0, 22.0, 7.0, 9.0, 12.0, 6.125, 5.125]]`，7 列、6 个不同值，顺序与 pymsis 文档一致：日 Ap、当前/前 3/6/9 小时、12–33 h 均值、36–57 h 均值 |
| `tests/unit/test_model_contract.py` | 30 通过，含 `test_storm_history_preserves_explicit_components`（显式 6 分量原样进入 `aps`）与新增 `test_daily_mode_repeats_daily_ap_across_all_seven_columns`（daily 模式 7 列均为日 Ap） |
| `env -u PYTHONPATH .venv/bin/pytest -q -m "not native_model"` | 277 通过、0 失败、27 取消选择 |
| `ruff check .`、`ruff format --check .`、`mypy src/thermodensity scripts` | 通过，173 个文件格式正确、108 个源文件无类型问题 |

结论：MSIS 的 ap 输入没有被简化成单值。storm 模式构造 7 个不同值，daily 模式按 pymsis 要求把日 Ap 复制到 7 列，平静参考把用户常数填入 6 个历史分量（另有独立的日 Ap 输入，该条已由本节上方 2026-12-04「平静参考的 3 h ap 历史改由日 Ap 常量推导」取代），三者均有测试与实测证据。面板把 `ap_history` 的 6 个分量各画一条曲线，颜色区分模型、线型区分分量，行标题与参考值卡片同时注明分量数，浮窗列出每个分量的数值。

### 2026-12-04 · 扰动值展示面板

密度模拟的三种时变结果下方新增「扰动值」面板。Δρ = 当前结果 − 平静参考，平静参考保留同一 UTC 轴、高度与经纬度，只把该模型实际使用的驱动换成用户常量，按 Manual 模式由同一内核重算并单独登记。面板上部按参数分行绘制驱动曲线（行首标注参数名与单位，同一行内每个模型一种颜色；阶梯驱动保留平台端点，超 1500 点抽稀并提示），悬停浮窗给出时刻、模型、参数与数值；下部每模型一张参考值卡片，默认取窗口中位数、`dTc` 为 0，提交前按模型声明范围校验。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/pytest -q -m "not native_model"` | 275 通过、0 失败、27 取消选择（46.64 s） |
| `env -u PYTHONPATH .venv/bin/pytest -q -m native_model` | 27 通过、0 失败（8.06 s） |
| `tests/unit/test_perturbation.py` | 20 通过：驱动曲线折叠（一维与剖面）、参考值默认中位数与 `dTc=0`、`quiet_request` 保留坐标并还原 `storm_interp`、`resolve_inputs`/`manual_values` 与非法值拒绝、Δρ 与统计、`run_reference` 的 Manual 常量重算、曲线压缩/抽稀/载荷、一维与二维绘图、缺剖面轴报错 |
| `tests/web/test_perturbation_console.py` | 7 通过：`GET /api/perturbation/inputs` 的曲线与默认值、`POST /api/perturbation` 的结果与历史 Manual 记录、多模型各一行、剖面结果、非法请求、无时间结果报错、结果变更后清空 |
| `ruff check .`、`ruff format --check .` | 通过，173 个文件格式正确 |
| `mypy src/thermodensity scripts` | 通过，108 个源文件 |
| `scripts/acceptance/verify_web_console.py --clean` | 11 项通过、0 失败（新增 `perturbation`：默认常量返回 Δρ 图与参考运行 ID，越界参考值返回 400） |
| 无头 Chrome 复核（合成模型预览服务，仅验界面） | 面板出现在结果区下方，窗口标签为 `2026-12-02 16:00 UTC → 2026-12-04 04:00 UTC · 37 个 UTC 采样点`；驱动图 2 行（F10.7、Ap）、图例 2 个模型、参考值卡片 2 张；悬停浮窗显示时刻、模型、参数名与数值；把 F10.7 参考值由默认中位数 145.341 改为 140 后点「计算」，统计表均值由 7.094709e-14 变为 5.044740e-14，诊断行显示新常量与参考运行 ID；控制台无报错 |

面板的曲线与参考值默认值来自 `DriverTrace`（`ModelService.run_with_drivers()` 与 `base.driver_traces()`），控制台侧的压缩与抽稀在 `web/perturbation.py`，绘图在 `visualization/perturbation.py`。无头浏览器复核用的是临时合成模型，只证明布局、悬停与刷新链路可用，不代表任何模型的科学结果；真实数据下的 Δρ 数值未在本次执行中核对。

### 2026-12-04 · 驱动时间插值开关

NRLMSIS 的地磁活动选项新增 `storm_interp`：磁活动输入与 `storm` 相同，驱动按 `linear` 在相邻两个已发布样本之间求值，`interpolation_status` 记为 `time_linear`。控制台不再单独提供插值下拉，`StudioState` 按模型选项推导请求字段；命令行用 `--driver-interpolation` 覆盖，缺省时同样按选项推导。Manual 与 JB2008 明确拒绝，`storm_interp` 与 `step` 同时出现也直接报错。缓存键仅在 `linear` 时纳入该字段。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/pytest -q -m "not native_model"` | 248 通过、0 失败、27 取消选择（47.38 s） |
| `env -u PYTHONPATH .venv/bin/pytest -q -m native_model` | 27 通过、0 失败 |
| `ruff check .`、`ruff format --check .` | 通过，168 个文件格式正确 |
| `mypy src/thermodensity scripts` | 通过，105 个源文件 |
| 真实 CelesTrak 缓存上的剖面复算（400 km、120°E、961×91、6 min） | `storm` 复现用户原始运行的 min/max/mean（3.970928e-12 / 1.111478e-11 / 6.879221e-12）；`storm_interp` 为 3.630213e-12 / 1.114849e-11 / 6.813098e-12，与 `driver_interpolation=linear` 的结果逐元素相同 |
| 3 h 档边界台阶（同上，32/960 个相邻样本跨边界） | `step` 边界 log₁₀ 变化中位 0.0084、p95 0.0493、最大 0.0739 dex，档内中位 0.0019，比值 4.36；`linear` 边界中位 0.0018、p95 0.0051、最大 0.0070，档内 0.0019，比值 0.93 |
| 两模式密度差异（同上） | 中位 0.0062、p95 0.0346、最大 0.0728 dex，集中在边界附近的过渡区间 |
| `storm_interp` 与 `step` 同时出现 | `ModelError: NRLMSIS storm_interp requires linear driver time interpolation`，不做静默改写 |
| pymsis 混合比例精度 | 用本地 CSV 独立复算与 `get_f107_ap(interpolate=True)` 逐项比对，2024-12 段最大偏差 2.1e-10（日值）与 1.8e-9（ap 历史列），2026-12 段为 4.1e-11 与 2.0e-10；核对容差取 `1e-6` |

`tests/unit/test_driver_interpolation.py` 覆盖进度、混合、默认值与非法值、三种请求对象透传、解析器拒绝未声明能力、Manual 拒绝、`storm_interp` 的声明与一致性校验，以及 Database Provider 的两种取值；`tests/integration/test_nrlmsis_drivers.py` 用合成 CSV 核对 Automatic 的日值与 3 h 档混合，并断言 `linear` 下 3 h 档内每 6 分钟恒定推进 1 ap、边界无台阶，且边界样本与 `step` 完全一致；控制台测试覆盖 `storm_interp` 的推导、能力拒绝与 Manual 拒绝。

### 2026-11-24 · v1.2.0 Windows 迁移与浏览器控制台

界面层从 PySide6 桌面窗口改为本地回环 HTTP 服务加随包分发的静态页面：`src/thermodensity/web/` 提供 `StudioState`、`Job`、`render`、`Preferences` 与路由，`thermodensity` 启动后自动打开浏览器。macOS `.app` 与 `thermodensity.gui` 已删除。仓库根新增四个双击脚本（`start-macos.command`、`stop-macos.command`、`start-windows.cmd`、`stop-windows.cmd`），分别在后台拉起服务和停止服务；`thermodensity --start/--stop/--status` 是它们的实现，运行状态记录在被 `THERMODENSITY_RUNTIME` 指向的 `runtime.json`。Windows 还可由 `scripts/create_windows_shortcut.py` 生成桌面与开始菜单 `.lnk`（PowerShell `WScript.Shell`，工作目录指向仓库根，窗口样式最小化）。

| 核验 | 结果 |
| --- | --- |
| `env -u PYTHONPATH .venv/bin/pytest -q -m "not native_model"` | 169 通过、0 失败、22 取消选择（其中 `tests/web` 24 项） |
| `scripts/acceptance/verify_web_console.py` | 10 项检查全部通过：文档与静态资源、Host 与路径守卫、bootstrap、双模型网格、点选采样、三种差值图、时间序列、导出、历史打开与重跑、偏好落盘、跨实例重开、退出停服 |
| `thermodensity --start/--status/--stop` 手测 | 后台启动后返回、`--status` 显示 pid、真实端口与实例数、二次 `--start` 复用同一实例、`--stop` 后记录清除且再次 `--status` 退出 1；无实例时 `--stop` 提示并退出 0；删除 `runtime.json` 后 `--status` 仍报该实例、`--start` 接管它而不新开、`--stop` 仍能关闭；同时存在两个实例时 `--stop` 逐个关闭并报告数量 |
| `ruff check .`、`ruff format --check .` | 通过，156 个文件格式正确 |
| `mypy src/thermodensity scripts` | 通过，100 个源文件 |
| `pre-commit run --all-files` | 三个钩子（Ruff lint、Ruff format check、mypy）通过 |

#### Phase 4 浏览器控制台

控制台验收通过回环 HTTP 运行。第一条命令可直接在仓库根执行。第二条用于检查已有数据，先把 `ISOLATED_ROOT` 设置为独立副本的路径。

```bash
uv run --locked python scripts/acceptance/verify_web_console.py --json acceptance-web.json
uv run --locked python scripts/acceptance/verify_web_console.py --data-root "${ISOLATED_ROOT:?请先指定独立的临时数据目录}"
```

第一条使用合成内核和临时数据根，覆盖两模型同色标并列图、三种差值、最近格点采样、时间序列渲染、导出制品、历史打开与重跑（`cache_hit`）、偏好 JSON 落盘及 `/api/shutdown` 停服。报告逐项给出结论，退出码非零表示有失败项。默认保留临时数据根，`--clean` 只清理脚本生成的工作目录。

第二条在合成用例后查询模型注册表、总览告警和运行历史。当时检查的注册表含五个模型。对副本的检查只发 GET 请求，但打开工作区可能创建目录、初始化或迁移数据库。不要传入日常使用的数据根。

人工复核时另行启动控制台，检查顶栏版本、[当前导航](REQUIREMENTS.md#浏览器页面)、Studio设置内的总览与运行历史、地图控件、表格和日志，并验证退出后页面显示“本地服务已停止”。最初的六个一级入口后来增加了轨道模拟和模拟结果管理。双击启动脚本时，已有实例应只打开页面并复用进程。关闭脚本应能停止终端内的前台实例。脚本失败时窗口应保持可读。Windows 上另须确认双击快捷方式不残留控制台窗口。

### 2026-11-24 · D.7 本机研究核查

D.7 继续未勾选，累计 45/46。真实注册表中的 NRLMSIS 2.1 和 JB2008 均为 `experimental`。前者待核对 pymsis 打包时对 NRL Fortran 的修改及许可履行，后者待核对 Bowman Fortran 移植及其使用 SET 历史驱动的条件。 [发布权利核查](RELEASE_RIGHTS.md) · [当期构建日志](BUILD_LOG.md#2026-11-24--d7-本机研究核查)

```bash
uv run --locked python scripts/acceptance/verify_phase3.py --d7 --data-root "${ISOLATED_ROOT:?请先指定独立的临时数据目录}"
```

专项入口要求两个模型的实际注册状态均为 `available`、Adapter 与已核对模型和包版本一致、安装文件 SHA-256 匹配，并有针对该实现的本机非商业学术研究依据。门槛通过后进入同一 Phase 3 复验流程，要求首次网格运行为冷结果计算，随后验证缓存、分块、固定点和科学文件回读。D.7 关闭另须记录两个后端的独立回归，以及使用已核验历史驱动完成的真实同网格及桌面比较。历史 Phase 3 默认入口仍可用于技术复验。

本次在隔离根断网调用真实注册表，命令退出码为 2，分别报告两项状态和权利缺口。合成测试走通同一 2° 网格、三种差异和导出回读路径。真实双模型运算、原生双图及其共用色标的证据见下方 v1.0.0 和 Phase 3/4 历史记录。本次另用 NRL 2022 原版 Fortran 复现独立参考，详见 [模型验证](MODEL_VALIDATION.md#nrlmsis-21)。本次未产生真实双模型运行 ID。

### 2026-11-24 · 审计缺陷修复离线复验

以审计基线 `e3cd45e` 的 BUG-001 至 BUG-014 为范围，在分支
`codex/fix-audited-bugs` 分四批完成。审计探针保留原文；14 个旧行为探针在修复
后均按预期失败，正式回归测试改为断言正确行为。两个真实模型后端仍为
`experimental`，普通离线套件以 `native_model` 标记排除 22 项原生后端测试，
子进程并发与恢复测试改用带零调用哨兵的确定性合成 Adapter。

| 核验 | 结果 |
| --- | --- |
| macOS `sandbox-exec` 断网执行 `pytest -q -m 'not native_model'` | 146 通过、0 失败、22 取消选择 |
| 同一范围执行 `--cov=thermodensity --cov-report=term` | 146 通过、语句覆盖率 87%（5,492 条中 703 条未覆盖） |
| `pytest --collect-only -m native_model` | 22 个原生后端用例，未在本轮执行 |
| `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .` | 通过，153 个文件格式正确 |
| `.venv/bin/mypy src/thermodensity scripts` | 通过，100 个源文件 |
| `.venv/bin/python -m build --no-isolation` | 成功生成 1.1.0 sdist 与 wheel |
| `scripts/acceptance/verify_phase3.py --d7` | 按门槛预期退出 2；两个后端仍为 `experimental` 且使用依据未补齐 |

当前 shell 无 `uv`，因此 `uv lock --check --offline` 未执行；pre-commit 的三个钩子
均因找不到 `uv` 而在启动检查器前失败。钩子对应的 Ruff、格式和 mypy 已直接使用
现有 `.venv` 独立执行并通过。未安装或升级依赖。全部测试数据根、覆盖率文件、
构建输出和迁移故障注入均位于临时目录，没有读写用户的 `data/`、`appData/`、
`appVersion/`、数据库、缓存或历史导出。 [当期构建日志](BUILD_LOG.md#2026-11-24--审计缺陷修复)

### v1.1.0 本地开发基线

2026-11-22 复核文档重构提交 `b71c407`。46 项验收条文、勾选状态及 12 项发布检查逐条与重构前的版本一致。当前累计 45/46，D.7 仍未通过。该基线的总览缺少近期任务警告；后续修复见 [已关闭事项](OPEN_ISSUES.md#已关闭)。

本次在 macOS arm64 的隔离数据根运行断网 pytest，134 项通过，覆盖率 90%。其中模型回归再单独执行，10 项通过。锁文件、Ruff、mypy 和三个命令的版本检查通过。真实数据源、双模型全球场、原生桌面及跨目录恢复沿用下方 v1.0.0 的既有证据。本次的命令与结果见 [构建日志](BUILD_LOG.md#v110-版本复核)。

### v1.0.0 本地开发基线

2026-11-22 在 macOS 27.0 arm64、Python 3.11.18、uv 0.13.9 上复验。从 `659cbd24a708896b1ba0085e057f8748026ebc7c` 建立 `codex/v1-baseline`。A.5 已通过基线复测，D.7 仍未通过。原审计为 44/46 项。沿用其中的历史数据源证据并计入本次关闭项，累计 45/46 项满足。NRLMSIS 2.1 与 JB2008 均为 `experimental`，项目许可、第三方使用和再分发授权以及目标平台验证仍待确认。正式发布门槛见 [正式发布门槛](#正式发布门槛) 和 [发布权利](RELEASE_RIGHTS.md)。

#### 基线工程复验

| 实际命令 | 结果 |
| --- | --- |
| `uv lock --check` | 81 个锁定包，只有项目版本更新至 1.0.0 |
| `uv run --locked pytest -q --basetemp "$TEST_ROOT"` | 134 通过、0 失败、0 跳过 |
| `uv run --locked pytest -q --cov=thermodensity --cov-report=term-missing --basetemp "$COVERAGE_ROOT"` | 134 通过、0 失败、0 跳过，语句覆盖率 90%（5,291 条中 511 条未覆盖） |
| `uv run --locked pytest -q tests/model_regression --basetemp "$REGRESSION_ROOT"` | 10 通过、0 失败、0 跳过 |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 通过，146 个文件格式正确 |
| `uv run --locked mypy src/thermodensity scripts` | 99 个源文件通过 |
| `uv run --locked pre-commit run --all-files` | 3 个钩子通过 |
| `uv run --locked python -m build --installer uv --outdir "$DIST"`，另加 `--wheel` 直接构建 | 隔离生成 sdist、从 sdist 构建的 wheel、直接 wheel。使用 uv 本地缓存 |
| `uv export --locked --no-dev --no-emit-project --format requirements-txt`、`uv pip sync --require-hashes`、`uv pip install --no-deps` | 分别在全新 Python 3.11 环境安装直接 wheel 和 sdist，使用 52 个锁定运行时依赖，`uv pip check` 通过 |
| `thermodensity --version`、`thermodensity-data --version`、`thermodensity-grid --version` | 两个安装环境都在源码树外查询，三个入口均报告 1.0.0 |
| `git check-ignore -v`、`git ls-files` 与 `git ls-files --others --exclude-standard` | `data/`、`appData/`、`appVersion/` 和本机启动器均被忽略，无已跟踪和可暂存文件 |

本轮在现有发行包测试里增加合成 v0 制品和子目录，直接 wheel、sdist 和由 sdist 重建的 wheel 均排除 `appVersion`。测试函数数量与历史的 134 项相同。pytest 保留一条 pyatmos 的 `pkg_resources` 弃用告警。首次离线运行的 macOS 沙箱规则阻止 pytest 对项目目录获取文件元数据，调整为禁止读取数据内容并继续断网后完成三次测试。测试使用各自临时数据根和本地 fixture。

干净安装的命令如下。在另一个新环境中将 `ARTIFACT` 指向同次构建的 sdist 重复执行。

```bash
uv export --locked --no-dev --no-emit-project --format requirements-txt --output-file "$LOCKED_REQUIREMENTS"
uv venv --python 3.11 "$INSTALL_ROOT"
uv pip sync --python "$INSTALL_ROOT/bin/python" --require-hashes "$LOCKED_REQUIREMENTS"
uv pip install --python "$INSTALL_ROOT/bin/python" --no-deps "$ARTIFACT"
uv pip check --python "$INSTALL_ROOT/bin/python"
cd "$OUTSIDE_SOURCE"
"$INSTALL_ROOT/bin/thermodensity" --version
"$INSTALL_ROOT/bin/thermodensity-data" --version
"$INSTALL_ROOT/bin/thermodensity-grid" --version
```

活动 `.venv` 已通过 `uv sync --locked --offline --python 3.11` 同步。通过现有 `.app` 内执行脚本进入真实 Cocoa 主窗口，验证显示 1.0.0，使用临时数据根与独立 INI 偏好。首次尝试由 Qt 默认构造器仍解析到主机的原生偏好路径，改用现有偏好存储注入接口后通过。

#### 基线科学和历史复验

使用 v0 包内成员 `./data/mvp-audit.5SUW2n/scientific/` 的副本，重新计算 2025-01-01 12:00 UTC、400 km、2°。每个模型 91 × 180 格点，密度单位 kg/m³。已有 GFZ 和 SET 原始驱动按 SHA-256 校验。不同分块和固定点复验通过。绝对差、相对差和对数比的屏蔽数均为 0。验收回读 14 个文件，含 NetCDF、CSV、Parquet 和 6 张 300 dpi PNG。最终提交重新构建，直接 wheel 和 sdist（及其派生 wheel）的 Git 修订与交付提交一致，安装包生成的 NetCDF 也核对了 1.0.0 和交付提交。 [查阅归档](#历史证据)

| 模型及本次驱动 | 数值 SHA-256，与历史基准相同 |
| --- | --- |
| NRLMSIS 2.1 · Database 仅本地 GFZ | `a155e9510a74b0693bade869ba891e5d07d6a065e9acb802e8f74207060048e5` |
| JB2008 · Automatic 本地 SET | `86ceb05f500553fa0a769ea14109d469178602603af8e140756d22d71a45c7a6` |

在历史副本中打开了 JB2008 运行 `493666b1-8a3b-4a79-b541-9953ee113797`。读取到原软件版本 `0.1.0.dev5`、原 Git 修订 `18ebed6757a0cbc100e3c1cd465d06cdcc4961d1`、SET 的 `SOLFSMY.TXT` 和 `DTCFILE.TXT`，逐份核验来源哈希。NPZ 文件 SHA-256 为 `d395150e3cc938ee179b5fa945eaae739f676a4ed13dbddf4539d7efefb875f6`，数值 SHA-256 与表中 JB2008 一致。

#### 复现入口

以下为历史复验方式。使用原生内核前核实[使用条件](RELEASE_RIGHTS.md)，JB2008 Automatic 缓存失效时可能联网。先用 `uv sync --locked --python 3.11`。在已知历史数据的临时副本上运行，保留 DuckDB、GFZ 原始文件、SET 快照清单及目录结构。科学和数据根场景使用独立副本。控制台的导出检查需要空的结果缓存。空库场景使用空数据根，脚本本身注入 HTTP 错误。本机有 Natural Earth 1:110m 时，用 `CARTOPY_DATA_DIR` 指向包含标准 Cartopy 目录结构的地图资源根。

```bash
uv run --locked python scripts/check_environment.py
THERMODENSITY_DATA_ROOT="${EMPTY_INIT_ROOT:?请先指定独立的临时数据目录}" uv run --locked python scripts/init_database.py
uv run --locked python scripts/smoke_test_models.py \
  --data-root "${SCIENCE_ROOT:?请先指定独立的临时数据目录}" --nrlmsis-mode database --local-only --batch 2048
uv run --locked python scripts/acceptance/verify_phase3.py --data-root "${SCIENCE_ROOT:?请先指定独立的临时数据目录}"
uv run --locked python scripts/acceptance/verify_web_console.py --json "$REPORT_ROOT/acceptance-web.json"
uv run --locked python scripts/acceptance/verify_web_console.py --data-root "${CONSOLE_ROOT:?请先指定独立的临时数据目录}"
```

历史 Phase 5 稳定性脚本曾在两份含真实驱动的循环数据根上完成 24 轮复验：48 个网格、48 个缓存命中、24 次取消和 336 个制品，日志轮转一次；进程 RSS 从第 12 到 24 轮增长约 60 MB，长期内存上限仍待验证。恢复脚本曾依赖两个固定运行 ID 和已不再保留的 Phase 4 归档，复验 102 条观测及修订、两条原运行和 14 个制品。两份脚本及其输入在当前项目中均不可独立复现，已于 2026-12-08 清理；实现原文仍可从 Git 历史查阅。 [应用数据备份](USER_GUIDE.md#备份和恢复)

### 历史证据

此节记录原阶段和归档证据。v1.0.0 复验段落及以下历史数据源、真实全球场、Cocoa 与恢复结果来自当时的验收。2026-11-22 的代理指引整理单独记录离线回归，沿用这些历史科学证据。 [本轮构建日志](BUILD_LOG.md#2026-11-22--代理指引与技术文档重构)

旧 `AGENTS.md` v1.1 全文及 §0–15 的原文可用 `git show a3f8dc28f45e53da9a9e68fa24c74249b2df7f10:AGENTS.md` 查阅。Phase 0–5 的既往执行顺序、交付物和阶段条件保留在原规范、实施提交与 [构建日志](BUILD_LOG.md) 中。

本地 v0 快照位于源码仓库 `app/` 同级的 `../appVersion/v0/`。同目录的 `SHA256SUMS` 用于验证整包，`MANIFEST.json` 按去掉前缀 `./` 的相对路径记录成员 SHA-256。归档不随 Git 分发，仅在本地有对应快照时适用。以下命令从 `app/` 运行，将一份历史地图截图提取到仓库外并核验。

```bash
evidence_dir="$(mktemp -d "${TMPDIR:-/tmp}/thermodensity-evidence.XXXXXXXX")"
member="./data/jet-maps.jFqO8k/evidence/density-plate-carree.png"
/usr/bin/tar -xOzf ../appVersion/v0/ThermoDensityStudio-v0.tar.gz "$member" > "$evidence_dir/density-plate-carree.png"
(
  cd "$evidence_dir" &&
    printf '%s  %s\n' '004c185e6e9ce9617b59238b763d169380cd69481f66e136be69cec4bb4fddc2' density-plate-carree.png |
    shasum -a 256 -c -
)
```

| 证据 | v0 包内成员 |
| --- | --- |
| Phase 3 全球场验收 JSON | `./data/phase3-acceptance/verification.json` |
| MVP 科学验收 JSON | `./data/mvp-audit.5SUW2n/scientific.json` |
| 双模型地图截图 | `./data/jet-maps.jFqO8k/evidence/density-plate-carree.png` |

需要复跑真实驱动的验收时，先将 `member` 设为所需数据根的包内路径，再用 `/usr/bin/tar -xzf ../appVersion/v0/ThermoDensityStudio-v0.tar.gz -C "$evidence_dir" "$member"` 提取所需的数据根成员目录。将提取出的副本作为脚本的 `--data-root` 参数，输出写到独立临时工作区。

整理前原文保存在 v0 压缩包，表中路径相对解包根目录。已跟踪资料也可从本地 Git checkout 查看，例如 `git show 659cbd24a708896b1ba0085e057f8748026ebc7c:docs/PHASE5_ACCEPTANCE.md`。活跃文档中的基准值和许可条件继续引用这些历史证据。

| 历史原文在 v0 内的路径 | 整理前 Git 提交 |
| --- | --- |
| `docs/IMPLEMENTATION_PLAN.md` | `659cbd24a708896b1ba0085e057f8748026ebc7c` |
| `docs/PHASE2_PLAN.md`、`docs/PHASE2_ACCEPTANCE.md` | 同上 |
| `docs/PHASE3_PLAN.md`、`docs/PHASE3_ACCEPTANCE.md` | 同上 |
| `docs/PHASE4_PLAN.md`、`docs/PHASE4_ACCEPTANCE.md` | 同上 |
| `docs/PHASE5_PLAN.md`、`docs/PHASE5_ACCEPTANCE.md` | 同上 |
| `docs/MODEL_INPUTS.md`、`docs/MODEL_PROVENANCE.md`、`docs/DTM_EVALUATION.md` | 同上 |

#### Phase 0 工程初始化

`6803eeb` 建立 Git、项目锁定配置、目录、日志、初始数据库、桌面入口与文档。阶段验收覆盖全新环境安装、最小程序启动和版本输出。 [构建日志](BUILD_LOG.md#2026-11-20--phase-0-项目初始化)

#### Phase 1 数据库与数据源

`8059c7e` 建立 DuckDB schema、Repository、OMNI/GFZ/Kyoto/SET Provider、质量和覆盖检查、自动补齐与数据浏览。以离线 fixture 和独立的实时小窗口 smoke test 核对数据解析、数据库查询及持久化。 [真实 HTTPS 小窗口验收](BUILD_LOG.md#真实-https-小窗口验收)

#### Phase 2 模型与驱动

`6735334` 完成三种驱动模式、来源追溯及独立固定点核验。NRL 日 Ap 与 storm-time 独立参考来自 NRL Fortran。JB2008 精确驱动基准来自 Orekit，另用 SET 核对舍入影响。历史工程测试 78 通过，覆盖率 94%。DTM2013 缺可审核源码和验证。DTM2020 两变体各有构建和许可缺口。 [模型验证](MODEL_VALIDATION.md) · [发布权利](RELEASE_RIGHTS.md#dtm-版本评估)

#### Phase 3 全球网格与导出

`ca0052f` 记录 GFZ 与 SET 驱动的真实 2° 同场计算、分块与点值一致性、三种差异、科学文件回读、缓存及可取消后台任务。初次科学运行代码为 `8c090d4`。历史工程测试 99 通过，覆盖率 94%。 [科学文件与运行追溯](DATA_DICTIONARY.md#模型运行追溯)

#### Phase 4 原生桌面（已退役）

`fa79dc9` 记录 Cocoa 计算、同色标地图、经纬度点查、空库和网络失败恢复、跨进程打开原运行及 14 项导出。历史工程测试 115 通过。该阶段的 PySide6 窗口、`thermodensity.gui` 与 macOS `.app` 已在 v1.2.0 移除，等价检查改由本页顶部的 [Phase 4 浏览器控制台](#phase-4-浏览器控制台) 与 `tests/web` 覆盖。 [用户指南](USER_GUIDE.md)

#### Phase 5 稳定性和原 MVP 审计

`18ebed6` 完成故障注入、隔离安装和数据根异路径恢复。阶段另覆盖异常处理、重试、取消、缓存失效、备份恢复、安装说明、用户手册、模型验证说明与最终验收报告。原 24 轮重复验证中，48 个完整网格、48 个缓存命中、24 个块间取消、336 个制品均有效。历史审计 `659cbd2` 以 `18ebed6` 为代码基线，46 项中 44 项通过，缺口为 A.5 本机数据忽略及 D.7 至少两个正式可用模型进行同网格比较。历史测试为 134 通过、0 失败、0 跳过，语句覆盖率 90%，模型独立回归 10 项。历史数据源核对包含 OMNI、GFZ、Kyoto 的 9 个 HTTPS 小窗口、153 条观测与重开覆盖检查。v1.0.0 复验沿用这些在线数据源证据。 [未决问题](OPEN_ISSUES.md)

## 2026-12-09 · 面板下载、删除与轨道初值验收

离线 HTTP 用例见 `tests/web/test_result_controls.py`，覆盖三种初值、独立重算
J2 节点进动率、高度转换/非法近地点、三种密度输出的 CSV/NPZ 原数组回读、
比较/扰动及完整驱动下载、非对齐比较不插值、环境全量 CSV、取消清理、批量删除
原子性、文件哈希保全、持久回收站、轨道索引恢复及工作区内存清空。

浏览器使用独立临时根和合成适配器，验证 1440×960 下两列滚动与窄屏两区布局，
ITRS/GCRS 说明切换、400→500 km 太阳同步倾角/名称更新、轨道与密度结果勾选
删除恢复、SVG 地图/分析图及 WebGL PNG、完整 ZIP 实际下载。球面 PNG 保留单位
色标和分行地方时标签；纹理生成期间拒绝空白下载。控制台 error 日志为空。
原用户数据根与服务不参与试验；结果不代表原生模型或实际卫星验证。

逐次运行数和构建证据见 [构建日志](BUILD_LOG.md)。既有原生模型许可、完整 v3
验收与其他限制沿用 [未决问题](OPEN_ISSUES.md)，未因本次 UI 功能升级而改变。

## 2026-12-09 · 轨道情景与环境分析验收

研究情景的说明/预报字段、预报请求构造修复、合成默认值拦截，以及 AE、SYM-H、
F10.7 本地观测对照完成本轮离线与浏览器复验。完整离线 415 通过、27 取消选择；
最终轨道专项 68 通过，前端绘图 / 地理几何检查分别 8 / 10 项通过。隔离浏览器核对
缺口、跨日刻度和完整 JSON 下载；真实本地工作区只读打开既有结果并查询环境量，
原始科学制品哈希全部保持一致。详细证据见
[本轮构建日志](BUILD_LOG.md#2026-12-09--轨道研究情景环境分析与积分说明)，
功能契约见[轨道动力学](ORBIT_DYNAMICS.md)。原生模型 V06 与完整 v3 门槛未计为通过。

## 2026-12-09 · 轨道时变环境驱动验收

本轮非原生离线套件 **427 通过、0 失败、27 取消选择**，轨道专项 **80 通过**。
新增合成源/内核回归验证对应时段 Database/Automatic 冻结、NRLMSIS 暴时历史及
太阳滞后、JB2008 dTc 取样、质量拒绝、离线 JSON 重建、模板/上传和共转独立估算。
前端绘图/地球几何检查 9/10 组通过，Ruff、mypy、pre-commit、锁文件及构建通过。
隔离浏览器完成模板下载、上传、覆盖检查和合成模拟，确认同类多产品同图，未发现
脚本错误。详细命令与证据见[构建日志](BUILD_LOG.md#2026-12-09--轨道时变环境驱动序列输入与分析分组)。
这不包含真实数据回算、原生模型 V06/V07 或 HWM 验收，完整 v3 门槛保持未完成。

## 2026-12-09 · 逐圈均值与极区路径验收

本次非原生离线套件 **433 通过、0 失败、27 取消选择**，最终轨道专项 **86 通过**。
解析时间加权参考、部分圈/缺测、源文件哈希保全、旧结果/导出、极区与日期变更线
断线及投影误差均有离线回归。前端绘图 11 组、地球几何 10 组检查通过；Ruff、
格式、mypy、锁文件、构建通过。隔离浏览器核验三张逐圈图及 89° 近极轨地面路径。
均值为完整保存样本的时间积分近似，精度受原采样间隔影响；不更改模型/动力学。
完整实测见[构建日志](BUILD_LOG.md#2026-12-09--逐圈平均高度密度与极区地面轨迹修复)，
方法见[逐圈时间平均](ORBIT_DYNAMICS.md#逐圈时间平均)。

## 2026-12-09 · 相邻圈均高下降值修正

依用户澄清，下降值改为上一相邻完整圈均高减去当前圈均高，下降为正、上升为负；
首圈及部分圈/缺测/断档处留空，不累计。分析/HTTP/导出专项 **17 通过、0 失败**，
前端绘图 **12 组检查通过**，Ruff、格式、mypy 和构建通过。
JSON schema_version=2 以 mean_altitude_drop_m / previous_orbit 明确新口径。
此前的相对首圈值仅作为历史实现记录；现行定义见[逐圈时间平均](ORBIT_DYNAMICS.md#逐圈时间平均)，
本次证据见[构建日志](BUILD_LOG.md#2026-12-09--逐圈均高下降值改为相邻圈差)。


## 2026-12-10 · 轨道记录与演化比较验收

三维、地面、分析三个视图直接选择保存记录并同步；501 条历史分页、快速切换的
迟到响应、删除/工作区清理由 Node 离线用例覆盖。分析支持卫星经纬度、跨界断线和
共享 UTC 游标。轨道演化比较覆盖控制条件核对、全共同样本统计、显示抽稀、参考
CSV 验证/来源哈希和两模拟的同样本参考残差；赤道高度差及对跖距离有独立几何验证。
浏览器使用两条合成恒密度轨道及显式 synthetic 参考完成实际页面验收，error 日志为空。
本次完整离线和质量/构建结果见[构建日志](BUILD_LOG.md#2026-12-10--轨道记录选择轨道演化比较与经纬度分析)。
科学口径见[比较契约](ORBIT_DYNAMICS.md#轨道演化比较与参考评估)，不计为真实观测或原生密度模型精度验收。


## 2026-12-10 · 轨道显示窗口、逐圈缓存与日期命名验收

三维/地面全部及近100点、起点补齐、短结果、游标移动、底图复用；逐圈统计重开、
缓存失效重建、显式强制重算、忙碌排队、旧记录/工作区回调；默认日期名、三位补零、
跨日计数、删除不复用、迁移与1000组溢出均有离线回归。
全量非原生套件474通过，最后相关回归28通过（含随后新增的两个测试）；Node四份脚本、
pre-commit、锁文件校验及sdist/wheel构建通过。浏览器三项逐圈量出图、地面100点与
三维短窗口可见，error日志为空。储存实测及命令见
[构建日志](BUILD_LOG.md#2026-12-10--轨道显示窗口逐圈统计缓存与按日命名)。
仅为合成输入的功能验收，27个原生模型测试未运行，不构成真实轨道或发布精度结论。

## 2026-12-11 · 轨道比较交互重做验收

比较面板覆盖模式与主按钮切换、A/B 身份和交换、单条参考输入、忙碌/取消/重试、
输入失效后的保留展示与导出禁止、记录删除/工作区代次/任务 ID 防止旧回写，以及
显式来源的无阻力生成与手动用于比较。独立 UTC 滑块和单点前后导航联动所有比较图，
切换显示量、改名重绘保留游标；演化默认 3 图、参考默认 2 图，其他量分组选看。
Node 用离线桩验证上述交互、JSON 范围标识、完整统计/来源保留及缺测；原有地图、
地球和逐圈统计检查继续通过。人工在隔离临时根用两条合成恒密度轨道及由其导出的
合成参考 CSV 检查演化、单条/两条参考、无阻力生成、游标/选图与桌面/窄屏布局，未接入真实
观测或原生密度内核；不作为轨道精度验收。数值契约保持原有精确 UTC 与全共同样本统计。
检查结果及本轮范围见[构建日志](BUILD_LOG.md#2026-12-11--轨道演化比较交互重做)。

## 2026-12-11 · 轨道比较物理量与地面轨迹验收

模拟间比较常驻选择栏覆盖 28 项物理量叠加/差值、3 项独立圈界的完整圈统计、密度比及
原有空间分离/RTN，不提供空间环境驱动。模拟间/单条参考/两条参考分别显示 64/35/68 项
可选图。地面图独立使用全部共同 UTC 节点的投影路径，支持轨迹显隐、缩放及 UTC 联动；
Node 与 Python 检查日期变更线、隐藏缺测、稀疏样本、旧可选字段和奇异角，不补值或外推。

本轮完整非原生套件 **478 通过、0 失败、27 取消选择**；最后专项 **122 通过、0 失败**，
四份前端离线脚本及 Ruff/格式/mypy、锁校验、sdist/wheel 构建通过。隔离浏览器使用两条
5 h、89° 合成恒密度轨道和由 A 导出的显式 synthetic 参考 CSV，核对三种比较范围、
逐圈各 2 点、显隐/缩放/游标，以及 1440/700/440 px 无横向溢出，浏览器 error 日志为空。
未使用真实观测或原生密度内核，既有科学与发布未决事项不关闭；详见
[本轮日志](BUILD_LOG.md#2026-12-11--轨道比较物理量与地面轨迹)。

## 2026-12-11 · 三维比较与100点窗口验收

地面比较保留8位小数坐标，直接显示同 UTC 经差、纬差、三维距离与完整样本角差极值。
合成5 h、89°恒密度对照的终点经差 −0.007379199°、纬差 0.189975299°、三维分离
22542.610 m，证实完整路径重叠不能认定同时刻坐标无差异；这些值不是用户轨道或观测结论。

三维比较采用 WGS84→ITRS 等比例位置和真实高度，支持模拟间/单条/两条参考、旋转、缩放、
显隐及共同 UTC 游标。地面与三维分别切换全部/近100个显示点，检查起点补齐、途中、终点、
短轨迹、缺测/时间缺口与窗口状态保留；完整样本统计不变。独立几何测试核对10 m弦距限和
只保留原始顶点，Node 使用真实 Three.js 几何、离线 GPU/图像桩检查资源与迟到加载。
实际 WebGL 浏览器核对三种比较范围、100个地面样本、离开比较页画布数0、返回画布数1、
1280/700/440 px 无横向溢出，error 日志为空。完整非原生套件480通过、27取消选择；
最终专项与质量证据见[构建日志](BUILD_LOG.md#2026-12-11--三维比较经纬分离读数与100点窗口)。

## 2026-12-11 · 近100点连续原始窗口修复验收

上一轮100点测试使用等间隔显示节点，未检出取用标量抽稀样本导致的假时间缺口。
本轮改用2881点/48 h、60 s输出的合成轨道复现，分析节点间隔可达900/1260 s，
而实际原始采样连续。近100点现在按服务查询连续原始共同样本；单轨从科学文件读取。
Python、HTTP与Node覆盖抽稀/原始索引映射、开头/中段/末尾/短轨迹、2个分析点仍绘制
100个原始点与99条三维连接、真实参考缺口、失效窗口、错误及迟到响应保护。

浏览器验证模拟间、单条及双条合成参考、单轨地面/三维窗口，末尾均为原始2782–2881号
100点。地面仅在日期变更线断开，三维显示完整弧段；起点补齐及快速跳转正确，无脚本错误。
完整非原生套件482通过、27取消选择，最终专项与质量/构建见
[本轮日志](BUILD_LOG.md#2026-12-11--修复近100点误用抽稀样本造成的断续)。
不新增真实观测或原生模型精度结论。
