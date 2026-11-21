# Phase 4 桌面验收

2026-11-21 在 macOS 27 arm64、Python 3.11.18、PySide6 6.12.0、uv 0.13.9 上通过 Phase 4 验收。实施分支为 `codex/phase4-desktop-gui`，从已验收的 Phase 3 提交 `ca0052f` 开始。真实运行记录使用代码提交 `db695fa934ce0ace1566f3dc3b80d21bd6522a39`。验收报告随后的提交只更新文档。

## 功能验收

| 项目 | 结果与证据 |
| --- | --- |
| 七个页面与数据根 | 通过。可在桌面操作模拟、比较、模型目录、历史、总览、浏览和同步。offscreen 验证首次目录选择、持久化和显式环境变量优先。Cocoa 用独立空目录启动，显示缺少记录和可用入口 |
| 后台任务与终态 | 通过。Qt 事件循环在慢模拟及慢 HTTP fixture 下载期间处理定时器。GUI 验证取消、双模型部分成功、失败信息和缓存阶段。原生窗口单独验证模拟、导出、缺口、失败重试与取消 |
| 三种驱动模式 | 通过。原生同时运行 NRLMSIS Database 仅本地与 JB2008 Automatic。offscreen 验证模式隔离、Manual 文件时标与单位错误、SHA-256、来源记录与历史重跑 |
| 地图与点值 | 通过。原生核对 2° 矩阵、Plate Carrée、Robinson、真实海岸线、手动色标和非对称格点。离线测试覆盖无底图、图外点击、两极及 ±180° 接缝 |
| 双模型比较 | 通过。原生验证统一色标并列图、A−B、相对 B 的差异、log₁₀(A/B) 和指定点双模型对照。三张差异图均屏蔽 0 个点 |
| 科学导出 | 通过。通过桌面导出按钮后台生成 14 个文件。回读 NetCDF 为 1×1×91×180，密度逐值相等。PNG 可解码且 dpi 约 300。所有登记制品的 SHA-256 逐文件复核。offscreen 确认导出未发起新计算 |
| 数据查询与同步 | 通过。通过 mock 验证慢下载、断网、失败重试成功、逐源开关阻止下载、取消保留已有记录、查询和 CSV。数据查询回归区分 ap/Ap、多个来源与分辨率，时间序列测试验证缺口断线。SET 显式历史同步复用已验证的 Provider；本轮原生使用已归档 SET 快照 |
| 模型与历史 | 通过。注册表显示许可及验证，两个研究模型保留 experimental，DTM 三个变体分别列出。原生重跑命中缓存并关联原运行，跨进程离线重开保留原 ID。服务测试覆盖 Manual 路径缺失和损坏缓存，旧点记录显示历史详情 |
| Git、文档与构建 | 通过。保留原 99 项测试与模型回归容差。计划、模拟与结果链路、同步与数据中心、原生验收修订及报告分别提交 |

## 真实 Cocoa 桌面

复制 Phase 3 的 DuckDB、原始 GFZ/SET 驱动和 SET 快照清单至独立目录，结果缓存起初为空。从原目录只读本地 Natural Earth 1:110m 海岸线。原数据库 SHA-256 前后保持一致。通过 Qt 测试点击实际 Cocoa 窗口按钮，文件夹对话框预置目标路径。真实案例使用应用进程范围的 HTTP 拦截，计算及历史重开均未发出 HTTP 请求。

固定输入为 2025-01-01 12:00:00 UTC、400 km 几何高度、2°。每个模型计算 91×180、16,380 个格点。完整数值 SHA-256 与 [Phase 3 归档](PHASE3_ACCEPTANCE.md) 一致。

| 模型 | 首次运行 | 重跑运行 | 数值 SHA-256 |
| --- | --- | --- | --- |
| NRLMSIS 2.1 · Database 仅本地 | `eb418a20-b451-489a-9196-545e579f6f89` | `b1146f68-ef3a-4257-add0-d69969b36dd8` | `a155e9510a74b0693bade869ba891e5d07d6a065e9acb802e8f74207060048e5` |
| JB2008 · Automatic 本地 SET | `5c7b723d-5cf1-4a5f-be21-ffc68520f760` | `0e1c3ff1-2f0b-408e-add3-7a896ae76ea3` | `86ceb05f500553fa0a769ea14109d469178602603af8e140756d22d71a45c7a6` |

首次任务 ID 为 `b649a6cf-d95a-4c06-ac71-b255f881b089`。从历史页重跑产生任务 `a3120ce4-0e04-41f2-a49a-849bef36c19d`，两模型均为 `cache_hit` 且 `driver_revision_changed=false`。桌面测得首次约 3.02 秒、重跑约 0.49 秒，包含任务调度和确认。完全关闭应用后，在新的 Cocoa 进程从历史恢复该首次任务，两模型保留原运行 ID 及数值 SHA-256。

在 Robinson 并列图上点击纬度 −16°、经度 62°。实际取样行 37、列 121，从 0 开始。NRLMSIS 密度为 1.0865714578089936×10⁻¹¹ kg/m³，JB2008 为 1.2171423722987368×10⁻¹¹ kg/m³，和对应矩阵值吻合。并列图和导出使用手动 log₁₀ 色标 −11.3 至 −10.8。导出摘要 SHA-256 为 `2c3b0c5848573058d4ba631702697e22f08d6c4d98a38ebea4f88919d84ad1b6`。

| 本地证据 | 路径（Git 忽略） |
| --- | --- |
| 任务、核验值与跨进程记录 | `data/phase4-accepted.Xs0VFe/evidence/compute.json`、`reopen.json` |
| 地图与点值 | `data/phase4-accepted.Xs0VFe/evidence/` 下的 `density-plate-carree.png`、`comparison-robinson-point.png` |
| 差异、缓存与重开 | 同一目录中的 `difference-1.png`–`difference-3.png`、`cache-hit.png`、`reopened-original.png` |
| 14 份登记制品 | `data/phase4-accepted.Xs0VFe/exports/grid-44a792ff-361f-41e6-8e0f-27071a42b727/` |
| 空工作区和断网恢复 | `data/phase4-accepted-empty.H4YTWl/evidence/` 下的 `empty.json`、空总览、缺驱动、网络失败及取消截图 |

空工作区在 Cocoa 中用应用范围的连接错误模拟断网。验证 GFZ F10.7 缺 81 个样本时给出完整 UTC 区间，Kp 同步失败后保留覆盖缺口，点击失败任务重试后可取消。项目测试中的本地 HTTP fixture 另验证恢复网络后的重试成功。首次文件夹选择器由 offscreen 启动测试覆盖。实时上游立即可用性、系统级断网和 Windows/Linux 原生部署留待目标环境核查。

### 复现

使用已有 Phase 3 归档。以下命令建立新目录并复制所需历史数据，保留原验收库。

```bash
native_root=$(mktemp -d "$PWD/data/phase4-native.XXXXXX")
empty_root=$(mktemp -d "$PWD/data/phase4-empty.XXXXXX")
cp -R data/phase3-acceptance/db data/phase3-acceptance/raw "$native_root"
mkdir "$native_root/cache"
cp -pR data/phase3-acceptance/cache/jb2008 "$native_root/cache/"
export QT_QPA_PLATFORM=cocoa
export CARTOPY_DATA_DIR="$PWD/data/phase3-acceptance/map-assets"
uv run --locked python scripts/verify_phase4.py compute --data-root "$native_root"
uv run --locked python scripts/verify_phase4.py reopen --data-root "$native_root"
uv run --locked python scripts/verify_phase4.py empty --data-root "$empty_root"
```

## 工程检查

| 命令 | 结果 |
| --- | --- |
| 基线 `uv run --locked pytest -q` | 99 通过、0 失败、0 跳过 |
| 最终 `uv run --locked pytest -q` | 113 通过、0 失败、0 跳过 |
| `uv run --locked pytest --cov=thermodensity --cov-report=term-missing` | 113 通过、0 失败、0 跳过，总语句覆盖率 91% |
| `uv lock --check` | 通过，解析 81 项锁定包 |
| `uv run --locked ruff check .` | 通过 |
| `uv run --locked ruff format --check .` | 通过，145 个文件 |
| `uv run --locked mypy src/thermodensity scripts` | 通过，93 个源文件 |
| `uv run --locked pre-commit run --all-files` | 3 个钩子通过 |
| `uv run --locked python -m build --outdir data/phase4-checks/build-accepted` | 通过，生成 sdist 与 wheel |
| 基于锁文件的独立 wheel 环境 | 通过。在仓库源码目录外验证桌面原生启动、两个版本入口、数据查询和全球网格 CLI |

pytest 有 1 条上游 pyatmos `pkg_resources` 弃用告警。发布许可、跨进程协调、缓存归档与恢复及长期运行待 Phase 5 继续验证。本阶段未修改数据库 schema。早期点运行保留原语义，模型许可和实验状态沿用 Phase 2/3 验证结论。

[用户指南](USER_GUIDE.md) · [构建日志](BUILD_LOG.md) · [待核查事项](OPEN_ISSUES.md)
