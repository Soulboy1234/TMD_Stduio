# 空间环境数据字典

Phase 1 数据库位于 `data/db/thermodensity.duckdb`，实际根目录由 `THERMODENSITY_DATA_ROOT` 决定。资料核对日期为 2026-11-20。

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

NASA 小时数据中的 Kp、ap、F10.7 保持源文件的小时记录分辨率。按 3 小时取地磁 ap 用 GFZ `ap` 产品，按日 Ap 用 GFZ `Ap` 产品。NASA 小时及日 F10.7 的调整约定见 OMNI 数据说明。Kyoto 小时 AE 的 HAPI 目录覆盖 1957-07 至 1988-01，其他时期应查询实际可用产品的覆盖。

- NASA 产品元数据的 `/info` 与数据一同快照保存。每日产品列号 50 对应调整 F10.7。引用及产品说明见 [OMNI 小时及日数据](https://omniweb.gsfc.nasa.gov/html/ow_data.html)、[OMNI 高分辨率](https://omniweb.gsfc.nasa.gov/ow_min.html)、[CDAWeb HAPI](https://cdaweb.gsfc.nasa.gov/hapi)。
- GFZ API 数据为 CC BY 4.0。引用 GFZ Potsdam、具体产品和下载日期。Kp 系列引用 DOI 10.5880/Kp.0001。[API 说明](https://kp.gfz.de/en/data) · [DOI](https://doi.org/10.5880/Kp.0001)
- Kyoto 的数据许可、引用和时间覆盖随 `/info` 保存。服务发布的版本代码 `Mm` 中，主版本 0 为实时或快速发布，1 为临时，2 为最终，次版本是该级别的转换批次。Dst DOI 10.17593/14515-74000，ASY/SYM DOI 10.14989/267216，AE 的引用按对应产品 `/info`。[HAPI 目录](https://wdc.kugi.kyoto-u.ac.jp/hapi/catalog) · [数据政策](https://wdc.kugi.kyoto-u.ac.jp/wdc/Sec3.html)
- SET 文件的公开 HTTPS 快照已用部分内容验证。太阳文件首部标出发行版与 `Ssrc` 规则，代码分别保留。SET 数据引用及再分发条件仍待确认，快照接口默认不在在线补齐目录。[NASA CCMC JB2008](https://ccmc.gsfc.nasa.gov/models/JB2008~2008/) · [SET 太阳指数](https://sol.spacenvironment.net/JB2008/indices/SOLFSMY.TXT) · [SET dTc](https://sol.spacenvironment.net/JB2008/indices/DTCFILE.TXT)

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

OMNI HAPI 以响应元数据中的数字填充值为准，按数值比较保留文本精度差异，原文如 `999.90` 可追溯。零值有效。空白、空值或 NaN 标记为 `missing`，源填充值为 `fill_value`，非有限或违反已声明物理范围的值为 `suspect`。这三类的标准值为 NULL。基础范围检查包含非负太阳通量/等离子体标量、Kp 0–9、ap/Ap 0–400。SET 日通量中由源标志明确说明为插值或邻值填补的样本标为 `interpolated`，保留其数值和来源。同步有效覆盖接受 `valid`、`derived`，源级别另存为 `definitive`、`provisional`、`quicklook` 或 `unknown`。应用自身没有插值步骤。

## DuckDB 结构

| 对象 | 主键与含义 |
| --- | --- |
| `schema_migrations` | 迁移版本、应用 UTC 时间 |
| `observation_revisions` | `revision_id`。观测自然键为 `source, product_id, cadence_seconds, time_utc, parameter`。保留标准值、单位和坐标系，源时间/值/单位/标志、转换规则、质量、处理级别、源版本及入库和再次见到时间 |
| `current_observations` | 自然键下优先选择最高处理级别，再按 Kyoto 可排序版本号和最新入库修订选择。最终数据中的空值仍保留为缺口 |
| `omni_observations` | OMNI 当前宽视图，键为 `time_utc, product_id, cadence_seconds`。量纲列名如 `bx_gsm_nt`、`vx_gse_kms`、`proton_density_cm3`，提供变量对应的质量和源文件映射 |
| `space_weather_indices` | 指数当前长视图，`index_name` 为规范参数名，来源、分辨率、时间、版本、质量和快照可追溯 |
| `raw_files`、`download_job_files` | SHA-256、大小、相对路径、原始 URL、ETag、Last-Modified 和首次记录的下载时间。任务关联数据、HAPI info 及重试中已收到的响应 |
| `download_jobs` | `job_id`。产品、区间、起止、状态、尝试次数、结果行数、错误 |
| `coverage_checks`、`dataset_coverage` | 检查 ID、产品和参数、检查时刻和区间。连续区间为 `available`、`missing` 或 `stale`，带有区间内观测最近成功见到时间 |
| `model_runs`、`model_run_inputs`、`app_settings` | 运行、实际驱动和设置的 schema，供后续阶段使用 |

逻辑键中的时间为 DuckDB `TIMESTAMPTZ`，连接时区固定 UTC，查询窗口使用半开区间 `[start, end)`。快照按数据源、产品和 SHA-256 归档在数据根目录的 `raw/`。同一自然键同一处理级别的连续重复观测只更新最近见到时间。更正、状态晋升或同级修订回退保留历史。版本级别、产品及修订的具体取值可用 `DataService.query_dataframe(..., revisions=True)` 查询。

## Phase 2 模型运行

Schema v2 复用 `model_runs` 和 `model_run_inputs`。一次广播请求的完整 UTC、位置、高度和模式存储在 `request` JSON。兼容列 `time_utc` 和 `altitude_km` 指首样点，`grid_resolution_deg` 在点计算中为空。驱动数组和标签分别记录在 `actual_driver_values`、`driver_time_tags`，观测修订、来源 URLs、哈希和质量在 `source_records`。 [运行追溯](MODEL_PROVENANCE.md)


## 全球计算记录

DuckDB v3 的 `model_runs` 新增任务 ID、缓存键、原始缓存 run_id 和 NPZ 文件 SHA-256。 `model_run_artifacts` 保存每次运行的制品路径、格式和文件 SHA-256，比较制品关联两条运行。全球规则网格和实际驱动的精简格式见 [模型运行追溯](MODEL_PROVENANCE.md)。
