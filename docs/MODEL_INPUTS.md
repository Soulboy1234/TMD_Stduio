# 模型驱动、单位与时间

请求使用带时区的 UTC 或按约定解释为 UTC 的 NumPy datetime64。经纬度为地理经纬度，海拔为几何高度 km。经度范围 −180° 至 +180°，纬度范围 −90° 至 +90°。采样顺序及各维的含义由调用方通过 NumPy 广播决定。

## NRLMSIS 2.1

| 驱动 | 单位 | 时间标签 |
| --- | --- | --- |
| `F10.7` | sfu | 请求 UTC 日的前一日，标签为该日 00 UTC |
| `F10.7_81d` | sfu | 请求 UTC 日为中心的 81 日平均，标签为中心日 00 UTC |
| `Ap` | index | 请求日，标签为 00 UTC |
| `ap_history` | index | 20 个连续 3 h 源采样标签，最新优先。6 个实际值，依次为当前、3/6/9 h 前、12–33 h 平均和 36–57 h 平均 |

Automatic 调用 pymsis 0.13.0 的 `utils.get_f107_ap(dates, interpolate=False)`。库从 CelesTrak 下载 SW-All.csv 至包目录，历史请求使用文件及进程内缓存，超出缓存结尾时尝试刷新。公开的 `PYMSIS_SPACE_WEATHER_FILE` 与 `use_space_weather_file()` 支持本地 CSV。应用按公开格式交叉核对精确 UTC 记录，识别缺失、异常通量替换和已标明的预测。发布方的中心平均成分质量、历史 Kp 或 Ap 处理级别存在未知。自订文件来源标记为用户 CSV。

Database 读取 GFZ Fobs 的连续 81 天、GFZ 日 Ap 和 GFZ 3 h ap，日期窗口围绕请求日。中心平均由原始 81 样本算术平均得到，数值可能与 CelesTrak 的已发布中心平均有差异。离线模式缺样本立即报错，在线模式依 Phase 1 策略补齐缺口和检查更新。

Manual 加入 `ap_history` 时使用 storm-time 开关 −1。只提供前三项时运行官方 daily-Ap 开关 +1。pymsis 的 7 列输入在 +1 模式中的后 6 列按其上游 Fortran 用例使用日 Ap 作为有限序列化占位，模型只使用第 1 列，不对外声明使用了历史值。当前 pymsis API 只处理整秒，亚秒输入会被显式拒绝。

输出总密度 kg/m³、温度 K，以及 N₂、O₂、O、He、H、Ar、N、异常 O、NO 的数密度 m⁻³。
