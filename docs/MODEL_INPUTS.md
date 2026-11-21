# 模型驱动、单位与时间

请求使用带时区的 UTC 或按约定解释为 UTC 的 NumPy datetime64。经纬度为地理经纬度，海拔为几何高度 km。经度范围 −180° 至 +180°，纬度范围 −90° 至 +90°。采样顺序及各维的含义由调用方通过 NumPy 广播决定。

## NRLMSIS 2.1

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

## JB2008

| 驱动 | 单位 | 时间标签 |
| --- | --- | --- |
| `F10.7`、`F10.7_81d`、`S10.7`、`S10.7_81d` | sfu | 请求 UTC 日前 1 日 |
| `M10.7`、`M10.7_81d` | sfu | 请求 UTC 日前 2 日 |
| `Y10.7`、`Y10.7_81d` | sfu | 请求 UTC 日前 5 日 |
| `dTc` | K | 请求时刻。整点使用该小时，其他时刻使用两个相邻整点线性求值并舍入至整数 K |

太阳指数标签为数据发布日 00 UTC。SET 已发布时滞对应日的 81 日中心平均，Provider 不使用替代指标或重新构造 S/M/Y 驱动。SET 的 DTCFILE 是官方 Dst/ap 风暴修正流程的产品。引擎核对真实邻接小时与有效范围，并记录规则和时标。只读入模型实际接收的 dTc。Dst 与 3 h ap 属于上游修正算法的输入，无直接使用时不生成逐次实际值。

Automatic 复用 Phase 1 SET 解析、HTTP 和内容寻址归档。两份文件校验与所需覆盖均通过才替换缓存清单。近期超期和本地覆盖缺失会触发更新，旧的原始快照保留。Database 只读取已显式归档的 SET SOLFSMY.TXT / DTCFILE.TXT。该模式下缺失数据会给出产品及 UTC 时间。Manual 接受已经应用对应时滞和小时取样规则的 9 个值，dTc 标签为请求时刻。

适用高度 90–2500 km，太阳坐标支持 1950–2050。输出为 kg/m³、局地温度 K 和 pyatmos 核心实际返回的温度参数 `TEMP[0]`（exospheric temperature，包含 dTc，先于局地修正）。来源 [SET 模型与文件格式](https://spacewx.com/jb2008/)。

### 将 SET 数据显式写入 Database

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
