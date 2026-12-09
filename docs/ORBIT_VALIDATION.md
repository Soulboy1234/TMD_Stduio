# 轨道验证与交付状态

2026-12-08，分支 `codex/v3-orbit-implementation`，开发基线 `a46e3a9`。
本次实现属于 v3 开发增量，**未满足完整 v3 完成判据，不提升模型状态或应用版本**。
物理/接口规范集中在 [轨道动力学](ORBIT_DYNAMICS.md)，原目标见
[开发计划第 10、11 节](DEVELOPMENT_PLAN.md#10-验证矩阵与验收证据)。

## 阶段状态

| 阶段 | 当前证据和限制 |
| --- | --- |
| P0 | 固定常数、误差门槛、公开 ERFA 数值、Astropy 状态参考及 Orekit 软件基准；真实 EOP 供应、高频原生模型限制及许可仍待补证 |
| P1 | 三种初值、退化角、ENU、状态旋转导数、UTC/TAI、日历月、跨日与闰秒拒绝均有离线测试；真实未来 EOP 精度没有验证 |
| P2 | 二体 24 h、J2 长期进动、合成阻力、DOP853、分段、稠密输出事件、取消、累计量与圈统计已实现并测试 |
| P3 | 常量/异步时序参数、CSV/JSON、冻结 Manual 通用耦合、伪第三模型 24 h 已测试；NRLMSIS 当前整秒时间近似已接入冻结 Manual 并经 mock 验证；2026-12-09 已补 Automatic/Database 驱动冻结、JSON 重建和 Manual CSV 的合成回归；原生双模型 V06/真实源 V07 仍未完成 |
| P4 | Job/API、schema v6、块写入、完整文件哈希、历史、冻结重跑和导出已测试；进程中断 partial 的自动恢复尚未完成，磁盘完全不可写时保留目录并报错 |
| P5 | 唯一新增一级入口、配置/预检/运行、三维/地面轨迹、分析/播放/圈界、历史/导出已接入；三维地球及地面轨迹均有离线底图，分析量可多选并共用 UTC 游标，已在浏览器实测；属性着色、力箭头、任意圈窗和导入前曲线等高级交互仍需完善 |
| P6 | 精确共同 UTC 的 RTN 独立传播比较、同轨密度 Service 与无阻力参考已实现；长序列比较展示及完整 V11/V13 仍需补证 |
| P7 | ERFA/Astropy、Orekit 的二体/J2/合成恒密度参考已完成；真实原生模型、真实轨道观测、Windows 和完整发布验收均未完成 |

## 离线参考的来源

2026-12-08 后续 MSIS 增量按用户确认采用当前整秒时间近似，不再以原生精确亚秒
入口作为沿轨启用条件。新增 mock 测试核对时间取整、真实位置/驱动、边界、
传播、快照和导出；本次没有新增原生模型或真实轨道精度证据。
实现见 [MSIS 时间近似](MSIS_ORBIT_PLAN.md)，当期验证结果见 [构建日志](BUILD_LOG.md)。

所有自动化使用临时数据根。以下数字均为数值参考或合成情景，不是卫星观测。

1. `tests/fixtures/orbit/synthetic_request.json`：独立配置的 400 km 合成初值，
   m=500 kg、A=10 m²、Cd=2.2、ρ=4e-12 kg/m³。Decimal 40 位独立算术给出
   无共转初始阻力加速度 5.174997035085009e-6 m/s²，初始半长轴速率
   −790.406438804356 m/day；计划中的圆整值仅作说明。
2. `test_state.py` 的 ERFA c2t06a/gc2gd 公开数值用于边界校验。
   `astropy_frames.json` 则在 Astropy 8.0.3 的独立 GCRS→ITRS 路径生成完整状态，
   使用随包 IERS_B、禁用下载，保存实际 DUT1/极移与依赖版本。
   当前测试位置门槛 1e-5 m、速度 1e-4 m/s。这验证转换实现，不代表真实 EOP 误差。
3. `orekit_12_2_1.json`：Orekit 12.2.1 + Hipparchus 3.1，Maven Central 二进制，
   固定 μ、半径、J2、质量/面积/Cd，J2000 TT 历元对应 UTC 2000-01-01T11:58:55.816Z。
   GCRF/GCRS 轴、J2 固定惯性 z、无共转、无 EOP，三个 24 h 案例每 600 s 保存一次。
   采用 Orekit 的 NewtonianAttraction、J2OnlyPerturbation、DragForce/IsotropicDrag，
   独立 DormandPrince853，实现与 SciPy 分离。各 jar SHA-256、JVM/桥接版本在 fixture。
   门槛锁定为最大位置差 <10 m、最大速度差 <0.02 m/s，不随结果放宽。
   这组基准不覆盖真实 EOP、共转风场或原生密度内核。
   全时段保存采样的最大/末端位置速度差与 RTN 差记录在
   [数值差值证据](evidence/orbit-reference-20261208.json)。

参考生成器为 `scripts/acceptance/generate_orekit_reference.py`，只读取显式提供的本地
jar/JVM，不自动下载。JPype1 仅在独立临时工具环境使用，不加入应用依赖。
本机旧 Java 8 / JPype 组合崩溃，未产出参考；最终使用临时 Amazon Corretto
17.0.21.1.2 与 JPype1 1.8.1 成功生成。Corretto 官方压缩包 SHA-256 为
`111f743800958e4b013f46a53c7f86dd43a0815a0ca8407a52ed699d2d855b60`。
未把 JVM、jar、用户路径或大体积结果放入仓库。

## 验证入口

```bash
uv run --locked pytest -q tests/orbit tests/web/test_orbit.py
uv run --locked pytest -q -m "not native_model"
uv run --locked python scripts/acceptance/verify_orbit.py --days 1 7 30 90 --output /tmp/orbit-performance.json
```

原生回归没有在本轮执行，沿用已有 experimental 与权利缺口，不将取消选择的原生
用例计为通过。原生双模型沿轨 V06 也没有被合成第三模型测试替代。
最终非原生套件 379 通过、27 取消选择；专项 41 通过，pre-commit 和 sdist/wheel 构建通过。最终合成 90 天为 129,601 点，传播及块写出 259.57 s，峰值 RSS 273.56 MiB。
完整本轮数量、构建和性能结果见 [构建日志](BUILD_LOG.md) 和 [性能证据](evidence/orbit-performance-20261208.json)；性能脚本默认每个案例
使用新进程与隔离临时根。它测合成恒密度及当前 I/O，不测获许可原生内核或真实预测。

## 未关闭的验收门槛

- V06/V07：NRLMSIS 已采用用户确认的整秒时间近似并开放冻结 Manual，原生耦合对照待补（[定位与实现](MSIS_ORBIT_PLAN.md)）；JB2008 沿轨原生输入/输出、dTc 舍入
  与滞后边界逐项核验。Automatic/Database 的模型输入快照、冻结重建和质量追溯已通过合成回归；真实源端到端及原生输出对照仍待补证。
- V09/V12：真实磁盘耗尽、进程中断后的块恢复与索引一致性演练；当前 partial 留存和
  启动告警不能视作完整恢复能力。冻结重跑还需更全面的后端/依赖版本兼容性判定。
- V13：高级三维属性配色/箭头、当前圈/任意时间窗、参数导入曲线、悬停回查、长序列
  同页对照和桌面宽屏自动化。当前浏览器人工实测仅是合成单方案及输入切换。
- V10/V14/P7：共转与完整 EOP 的独立传播对照、真实模型 30/90 天性能、Windows 构建及
  全部原生验收。真实观测验证、业务用途及对外分发依原有许可门槛单独判断。
