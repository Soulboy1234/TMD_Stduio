# Phase 3 验收报告

2026-11-21 在 macOS Apple Silicon 上通过 Phase 3 验收。NRLMSIS 2.1 与 JB2008 均用真实历史驱动和实际内核，在 2025-01-01 12:00:00 UTC、400 km 几何高度运行。各自输出 2° 全球 91 × 180 密度场，计算、结束状态、驱动和科学文件都可从 DuckDB 追溯。两模型保留 `experimental` 研究状态。正式业务许可和完整桌面页面分别属于已有许可核查和 Phase 4 的工作范围。

## 复现

使用仓库根目录及锁定环境。已有适用的归档时，使用独立数据根，保留此前 DuckDB、GFZ 原始文件与 SET 快照清单中的相对目录结构。新数据根可先在线准备驱动。

```bash
uv sync --locked --python 3.11

# 首次在空数据目录准备历史驱动时执行。已有完整本地归档时可跳过。
uv run --locked python scripts/smoke_test_models.py \
  --data-root data/phase3-acceptance \
  --nrlmsis-mode database --jb2008-mode automatic

# 已有 Natural Earth 资料时指向该目录。目录下按 Cartopy 标准布局保存 shp/shx/dbf。
export CARTOPY_DATA_DIR="$PWD/data/phase3-acceptance/map-assets"

uv run --locked python scripts/verify_phase3.py \
  --data-root data/phase3-acceptance \
  > data/phase3-acceptance/verification.json
```

验证脚本限制 HTTP，要求已有完整 GFZ 记录和 SET 清单。它运行两个模型、重跑验证缓存、抽点对照 Phase 2、回读导出并逐个校验文件。要测首次计算，请使用具备上述驱动的独立数据根，且其结果缓存尚无该输入键。直接生成导出的 CLI 见 [README](../README.md#全球网格模拟)。

本次输出保存在 `data/phase3-acceptance/exports/grid-4631385d-c09e-4e0f-8a40-ddeaaf8be8d4/`。该目录包含每模型的 NC、CSV、Parquet、PNG，以及 `paired.png`、三张差异图、`comparison.nc` 和 `summary.json`，共 14 个文件。逐点对照、图片解码属性和计时保存在 `data/phase3-acceptance/verification.json`。原始驱动、数据库、模型缓存和文件均在 Git 忽略目录。

## 实际驱动

| 模型与模式 | 原始来源及质量 | 实际值 |
| --- | --- | --- |
| NRLMSIS 2.1 · Database（仅本地） | GFZ 的 Fobs、日 Ap、3 h ap。Ap/ap 为 definitive，Fobs 逐样本发布质量未知。时间原标签、观测修订和原始文件哈希可从运行记录查询 | Fobs 前一日 217.6 sfu，81 日 GFZ Fobs 中心均值 194.8975308642 sfu，日 Ap 81，六项风暴值 111、80、48、56、15.875、5.875 |
| JB2008 · Automatic | 本地 SET 发版快照，`SOLFSMY.TXT` 8_1_0，SHA-256 `17890ee054a6765c627e732de5907ab234e39ac1149fa8cfdb7e67a0898cba44`。 `DTCFILE.TXT` SHA-256 `e5c00d21ea5b8517fb985fdc7ae0c33828297e33faaebd9bc310d73008448744`。保留 Ssrc 标记，逐样本历史版本和处理级别部分未知 | F 日值/中心均值 210.4/189.2、S 192.9/174.6、M 216.9/197.9、Y 206.6/187.4，单位 sfu。请求整点 dTc 为 189 K |

来源为 Phase 2 实际归档的 GFZ 官方响应和 SET 下载内容。核验脚本逐源重算 SHA-256。GFZ 实际使用的 Fobs 原始快照哈希前缀为 `7a59e21e8212`、`9749c4d02598`、`d28b4dfe522c`，日 Ap 和 3 h ap 分别为 `2efe7bc8c936` 与 `ed79d91bada9`。JB2008 的滞后日和整小时由既有 Resolver 解析，两模型此次均无补值。测试用 Manual 合成值只用于离线软件回归。 [GFZ 数据](https://kp.gfz.de/en/data) · [SET JB2008](https://spacewx.com/jb2008/) · [驱动时间规则](MODEL_INPUTS.md)

## 数值与科学文件

密度单位为 kg/m³。均值和中位数按网格点计算。

| 模型 | 最小值 | 最大值 | 均值 | 中位数 |
| --- | ---: | ---: | ---: | ---: |
| NRLMSIS 2.1 | 5.133496e−12 | 1.225008e−11 | 7.976570e−12 | 7.558194e−12 |
| JB2008 | 6.437381e−12 | 1.287704e−11 | 8.945568e−12 | 8.676270e−12 |

- WGS84 纬度轴 −90° 至 +90°，经度轴 −180° 至 +178°，数组顺序为纬度、经度。两模型各 16,380 个密度值均有限、为正，并符合 400 km 场景数量级。NRLMSIS 的局地温度和九项组分，及 JB2008 的局地和外逸层温度均已保存。
- 每模型核验七个点，覆盖两极的首末经线、非对称位置 −16°/62°、首块两侧 −80°/12° 和 −80°/14°。抽点与 Phase 2 点入口的密度完全一致。997 点每块有 428 点尾块，4096 点每块有 4092 点尾块，两种分块的全球密度最大相对差为 0。
- 四维 NetCDF 回读形状为 `(1, 1, 91, 180)`，时空轴、密度、温度与组分逐值一致。CSV 和 Parquet 每模型均有 16,380 个唯一模型/时空坐标，密度按完整浮点精度回读。组分缺测仍表示为 NaN。
- 观察了使用同一 log10 色标的双模型海岸线图。六个 PNG 均可解码，读取 dpi 为 299.9994。单图 2280 × 1470 像素，并排图 4560 × 1470 像素。底图使用 Natural Earth 1:110m coastline 4.1.0，原始 ZIP SHA-256 为 `664449b39070027e882abb295974d182afec18ca21107273d17e9e8bf6f64817`。无海岸线时的回退另有离线自动化测试。 [Natural Earth 数据](https://www.naturalearthdata.com/downloads/110m-physical-vectors/110m-coastline/)
- 比较定义 A 为 NRLMSIS，B 为 JB2008。A−B 范围 −2.919045e−12 至 +9.086134e−14 kg/m³，相对 B 的差为 −25.8082% 至 +1.35542%，log10(A/B) 为 −0.129644 至 +0.00584698。实测该场三个公式均无屏蔽点。手算用例覆盖非有限值、负密度、零分母、对数零及浮点溢出。绝对差允许零密度；相对差允许 A 为零；对数要求两边严格为正。
- 数值 SHA-256 与文件 SHA-256 分开。抽点、缓存和导出运行均可独立查询。全部导出逐文件重算 SHA-256，与 DuckDB 制品表匹配。

| 模型 | 首次 run_id | 缓存命中 run_id | 数值 SHA-256 |
| --- | --- | --- | --- |
| NRLMSIS 2.1 | `7cea1ab3-f585-4756-a5d5-ee16f6bd084a` | `ef062b5c-e464-4834-9eee-2656d3ea86c1` | `a155e9510a74b0693bade869ba891e5d07d6a065e9acb802e8f74207060048e5` |
| JB2008 | `458cbd57-9f9e-4276-aec4-7b9d4d3819da` | `0eb95270-c6c1-42bf-9009-7897d8e68aa8` | `86ceb05f500553fa0a769ea14109d469178602603af8e140756d22d71a45c7a6` |

## 性能与恢复

实测平台是 Apple M5 Max、64 GiB RAM、macOS 27 arm64，uv 0.13.9 和 Python 3.11.18。关键依赖为 NumPy 2.4.6、DuckDB 1.5.6、pymsis 0.13.0、pyatmos 1.2.7、pyerfa 2.0.1.5、Numba 0.68.1、llvmlite 0.50.0、h5netcdf 1.8.3、h5py 3.16.0、PyArrow 24.0.0、Matplotlib 3.11.2、Cartopy 0.26.0 与 Pillow 13.0.0。

| 2° 模型任务 | 完整计算墙钟秒 | 同输入重跑墙钟秒 |
| --- | ---: | ---: |
| NRLMSIS 2.1 | 0.234 | 0.090 |
| JB2008 | 2.231 | 0.119 |
| 双模型任务合计 | 2.478 | 0.226 |

计时包括解析本地驱动、分块内核或缓存校验、缓存发布与 DuckDB 写入。JB2008 首次包含 Numba 编译。测量不含抽点、读回和导出。进程内 `ru_maxrss` 是包含 Python、已加载库、数据库和 JIT 的累积峰值。计算前为 205,946,880 字节，首次计算后为 524,648,448 字节，缓存重跑后为 537,493,504 字节。整条验证命令由 `/usr/bin/time -l` 测得 6.35 秒，最高常驻集为 752,812,032 字节，包含导出与核验。此测量用于 Apple Silicon 上的交互评估。

同键并发仅一次内核工作，驱动值、质量、源版本、模型选项和包版本变化可使缓存失效。自动化验证首块前、块间或发布前取消，内核异常、损坏缓存及缺少可信历史的缓存可重跑，旧 Phase 2 库内容在 v3 升级后仍可查询。DuckDB 沿用进程内串行写入。

## 工程门槛与交接

| 检查 | 结果 |
| --- | --- |
| 基线 `uv run --locked pytest -q` | 78 通过、0 失败、0 跳过 |
| 最终 `uv run --locked pytest -q` | 99 通过、0 失败、0 跳过 |
| `uv run --locked pytest --cov=thermodensity --cov-report=term-missing` | 99 通过，语句覆盖率 94% |
| `uv lock --check` | 通过 |
| `uv run --locked ruff check .` 与 `uv run --locked ruff format --check .` | 通过 |
| `uv run --locked mypy src/thermodensity scripts` | 79 个源文件通过。Cartopy 与既有未标注模型库设为第三方类型边界 |
| `uv run --locked pre-commit run --all-files` | 3 个钩子通过 |
| `uv run --locked python -m build` 与锁定环境的 `--no-isolation` 构建 | wheel 和 sdist 均生成。干净 Python 3.11 环境按锁装 wheel，在仓库源码路径外运行 CLI。两模型数值哈希匹配，NetCDF 读回均为 1×1×91×180，导出内 Git 修订与构建一致 |

pytest 保留原有的 pyatmos `pkg_resources` 弃用警告。独立模型基准用例和原容差均保留。5°、2°、1° 对外可选，0.5° 等待高分辨率性能验收。Windows/Linux 运行、跨进程任务协调、CelesTrak 同日在线冷启动与模型许可复核仍在待核查项中。 [待核查事项](OPEN_ISSUES.md)

分支为 `codex/phase3-global-grid`，基线 `6735334`。功能与验收脚本依次提交为 `6a6acd6`（计划）、`be07887`（网格与 NetCDF）、`55e3a2b`（任务、缓存与历史）、`4aacae8`（比较、地图与导出）、`8c090d4`（真实驱动核验）。输出内记录的代码修订为 `8c090d49d013382231c3d6a63b678e2a6de07fe0`。

Phase 4 可用 `SimulationService.create_task` 将 `task.run` 调度至 Qt Worker，将 `Progress`、结果与异常转为信号，并接入 `task.cancel`。结果展示使用 `compare_fields`、`draw_map` 和 `GridExportService.export`，通过 `SimulationService.history.get(run_id)` 查运行与制品。 [架构与接口](ARCHITECTURE.md)
