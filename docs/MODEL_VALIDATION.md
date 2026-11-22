# 模型验证

Phase 2 使用固定输入与独立参考验证接口、单位和数值。适用高度、驱动及未决问题分别见 [模型输入](#模型驱动单位与时间) 和 [待核查事项](OPEN_ISSUES.md)。

## NRLMSIS 2.1

pymsis 0.13.0 在 macOS arm64 使用 CPython 3.11 wheel，包含原生 Fortran 后端。Python 包 MIT，NRL MSIS2 源码许可限于学术非商业用途。分别参见 [pymsis](https://github.com/SWxTREC/pymsis) 与 [NRL 源码许可](https://github.com/SWxTREC/pymsis/blob/main/MSIS2_LICENSE)。

固定基准来自 pymsis 发布包随附的 `msis2.1_test_ref_dp.txt`，为独立于 Python Adapter 的 NRL Fortran 双精度参考。测试沿用上游文本输出精度约束，相对容差 0.2%，并核对 CGS 参考密度及 He 数密度换算和局地温度。见 [NRLMSIS 参考回归](../tests/model_regression/test_nrlmsis21.py)。

原生 Automatic 下载和缓存、Database 精确窗口与补齐、真实 2.1 后端批量计算使用离线测试验证。独立数值基准覆盖 daily-Ap 与 storm-time。Automatic 和 Database 的离线风暴路径亦对照同一独立 Fortran 输出，离线驱动 fixture 为合成值。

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

复现入口为 `scripts/smoke_test_models.py`。对已同步环境可运行 `uv run --locked python scripts/smoke_test_models.py --nrlmsis-mode database --local-only --batch 2048`。实际参数和来源经脚本输出的 run_id 查询。单位与输入标签见 [模型驱动](#模型驱动单位与时间)。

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

1995-06-15 12:00 UTC 的真实 CelesTrak CSV 子集经 pymsis Automatic 本地文件路径读取，53.5°N、122.3°E、400 km 输出 8.574947935×10⁻¹³ kg/m³ 和 837.174 K。365 日子集的 SHA-256 以 `4338d300c78e` 开头。受当前网络全量响应截断影响，2025 示例的 CelesTrak 在线冷缓存首跑留待复验。


## 2° 全球网格

Phase 3 用 2025-01-01 12:00 UTC、400 km 的已归档 GFZ 与 SET 历史驱动验证全球流程。密度在每块须有限、严格为正并通过原 Adapter 的数量级守卫。NRLMSIS 为 10⁻²⁵–10 kg/m³，JB2008 为 10⁻²⁵–10⁻³ kg/m³。上下界是覆盖各自适用高度的工程单位和异常值守卫。越界使该模型运行失败，保留异常和历史，停止发布结果。温度须有限且为正，NRLMSIS 缺测组分保留 NaN。

独立基准包含 250–550 km 热层密度，以及 400 km 的两模型 GFZ/SET 同点验证。验收仅在指定 400 km 场景检查较宽的 10⁻¹⁴–10⁻¹⁰ kg/m³ 范围，用于识别数量级或单位错误。它不参与其他高度的引擎判定。点与分块输出的相对核验容差为 10⁻⁶，保留各独立参考基准原有容差。 [Phase 3 验收](ACCEPTANCE.md#phase-3-全球网格与导出)

## Phase 5 复验

2026-11-22，Apple M5 Max、macOS 27 arm64、Python 3.11.18。独立模型回归使用原 NRL Fortran 和 Orekit 参考及既有容差。真实全球场使用独立数据根、空结果缓存和已归档 GFZ/SET 驱动。2025-01-01 12:00 UTC、400 km、2° 的两个 91×180 场均与 Phase 3、Phase 4 数值 SHA-256 完全一致。另从 Phase 5 恢复的数据根断网核验 Phase 4 原运行及 NetCDF、CSV、Parquet、PNG。

NRLMSIS Automatic 分开进行了两次上游路径验证。既有 CelesTrak CSV（SHA-256 前缀 `6f97041fb12e`）在网络被禁用的进程中加载，2026-10-10 12:00 UTC、400 km、2° 得到 91×180 场。另在无 CSV 的独立 pymsis 包目录联网首跑 2025-01-01 12:00 UTC、53.5°N、122.3°E、400 km，原生 CelesTrak 下载生成 2,895,003 字节文件，SHA-256 前缀 `28759f0972ca`，密度 6.333205227609939×10⁻¹² kg/m³。联网首跑运行 ID 为 `a8933041-080b-4a2d-8698-e30db79edc09`。此点使用 CelesTrak 实际驱动，与 GFZ Database 基准各自追溯。上游发布状态及细节仍按 Provider 质量证据记录。[Phase 5 验收](ACCEPTANCE.md#phase-5-稳定性和原-mvp-审计)

## 模型驱动、单位与时间

请求使用带时区的 UTC 或按约定解释为 UTC 的 NumPy datetime64。经纬度为地理经纬度，海拔为几何高度 km。经度范围 −180° 至 +180°，纬度范围 −90° 至 +90°。采样顺序及各维的含义由调用方通过 NumPy 广播决定。

### NRLMSIS 2.1 驱动

| 驱动 | 单位 | 时间标签 |
| --- | --- | --- |
| `F10.7` | sfu | 请求 UTC 日的前一日，标签为该日 00 UTC |
| `F10.7_81d` | sfu | 请求 UTC 日为中心的 81 日平均，标签为中心日 00 UTC |
| `Ap` | index | 请求日，标签为 00 UTC |
| `ap_history` | index | 20 个连续 3 h 源采样标签，最新优先。6 个实际值，依次为当前、3/6/9 h 前、12–33 h 平均和 36–57 h 平均 |

Automatic 调用 pymsis 0.13.0 的 `utils.get_f107_ap(dates, interpolate=False)`。库从 CelesTrak 下载 SW-All.csv 至包目录，历史请求使用文件及进程内缓存，超出缓存结尾时尝试刷新。pymsis 的公开 `use_space_weather_file()` 可切换本地 CSV。使用本项目时，在启动 Python 前设置 `PYMSIS_SPACE_WEATHER_FILE`，以便 Provider 核对同一文件。应用按公开格式交叉核对精确 UTC 记录，识别缺失、异常通量替换和已标明的预测。发布方的中心平均成分质量、历史 Kp 或 Ap 处理级别存在未知。自订文件来源标记为用户 CSV。

Database 读取 GFZ Fobs 的连续 81 天、GFZ 日 Ap 和 GFZ 3 h ap，日期窗口围绕请求日。中心平均由原始 81 样本算术平均得到，数值可能与 CelesTrak 的已发布中心平均有差异。离线模式缺样本立即报错，在线模式依 Phase 1 策略补齐缺口和检查更新。

Automatic 与 Database 默认使用 storm-time。可通过 `model_options={"geomagnetic_activity": "daily"}` 选择日 Ap。Manual 加入 `ap_history` 时使用 storm-time 开关 −1。只提供前三项时运行官方 daily-Ap 开关 +1。pymsis 的 7 列输入在 +1 模式中的后 6 列按其上游 Fortran 用例使用日 Ap 作为有限序列化占位，模型只使用第 1 列，不对外声明使用了历史值。当前 pymsis API 只处理整秒，亚秒输入会被显式拒绝。

输出总密度 kg/m³、温度 K，以及 N₂、O₂、O、He、H、Ar、N、异常 O、NO 的数密度 m⁻³。

### JB2008 驱动

| 驱动 | 单位 | 时间标签 |
| --- | --- | --- |
| `F10.7`、`F10.7_81d`、`S10.7`、`S10.7_81d` | sfu | 请求 UTC 日前 1 日 |
| `M10.7`、`M10.7_81d` | sfu | 请求 UTC 日前 2 日 |
| `Y10.7`、`Y10.7_81d` | sfu | 请求 UTC 日前 5 日 |
| `dTc` | K | 请求时刻。整点使用该小时，其他时刻使用两个相邻整点线性求值并舍入至整数 K |

太阳指数标签为数据发布日 00 UTC。SET 已发布时滞对应日的 81 日中心平均，Provider 不使用替代指标或重新构造 S/M/Y 驱动。SET 的 DTCFILE 是官方 Dst/ap 风暴修正流程的产品。引擎核对真实邻接小时与有效范围，并记录规则和时标。只读入模型实际接收的 dTc。Dst 与 3 h ap 属于上游修正算法的输入，无直接使用时不生成逐次实际值。

Automatic 复用 Phase 1 SET 解析、HTTP 和内容寻址归档。两份文件校验与所需覆盖均通过才替换缓存清单。近期超期和本地覆盖缺失会触发更新，旧的原始快照保留。Database 只读取已显式归档的 SET SOLFSMY.TXT / DTCFILE.TXT。该模式下缺失数据会给出产品及 UTC 时间。Manual 接受已经应用对应时滞和小时取样规则的 9 个值，dTc 标签为请求时刻。

适用高度 90–2500 km，太阳坐标支持 1950–2050。输出为 kg/m³、局地温度 K 和 pyatmos 核心实际返回的温度参数 `TEMP[0]`（exospheric temperature，包含 dTc，先于局地修正）。来源 [SET 模型与文件格式](https://spacewx.com/jb2008/)。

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
