# 验收记录

## v1.0.0 本地开发基线

2026-11-22 在 macOS 27.0 arm64、Python 3.11.18、uv 0.13.9 上复验。从 `659cbd24a708896b1ba0085e057f8748026ebc7c` 建立 `codex/v1-baseline`。§10.2 A.5 已通过复测，D.7 仍未通过。原审计为 44/46 项。沿用其中的历史数据源证据并计入本次关闭项，累计 45/46 项满足。NRLMSIS 2.1 与 JB2008 均为 `experimental`，项目许可、第三方使用和再分发授权以及目标平台验证仍待确认。正式发布门槛见 [AGENTS.md §11.6](../AGENTS.md#116-最终发布门槛) 和 [发布权利](RELEASE_RIGHTS.md)。

### 本次工程复验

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

### 本次科学和历史复验

使用 v0 包内成员 `./data/mvp-audit.5SUW2n/scientific/` 的副本，重新计算 2025-01-01 12:00 UTC、400 km、2°。每个模型 91 × 180 格点，密度单位 kg/m³。已有 GFZ 和 SET 原始驱动按 SHA-256 校验。不同分块和固定点复验通过。绝对差、相对差和对数比的屏蔽数均为 0。验收回读 14 个文件，含 NetCDF、CSV、Parquet 和 6 张 300 dpi PNG。最终提交重新构建，直接 wheel 和 sdist（及其派生 wheel）的 Git 修订与交付提交一致，安装包生成的 NetCDF 也核对了 1.0.0 和交付提交。 [查阅归档](#历史证据)

| 模型及本次驱动 | 数值 SHA-256，与历史基准相同 |
| --- | --- |
| NRLMSIS 2.1 · Database 仅本地 GFZ | `a155e9510a74b0693bade869ba891e5d07d6a065e9acb802e8f74207060048e5` |
| JB2008 · Automatic 本地 SET | `86ceb05f500553fa0a769ea14109d469178602603af8e140756d22d71a45c7a6` |

在历史副本中打开了 JB2008 运行 `493666b1-8a3b-4a79-b541-9953ee113797`。读取到原软件版本 `0.1.0.dev5`、原 Git 修订 `18ebed6757a0cbc100e3c1cd465d06cdcc4961d1`、SET 的 `SOLFSMY.TXT` 和 `DTCFILE.TXT`，逐份核验来源哈希。NPZ 文件 SHA-256 为 `d395150e3cc938ee179b5fa945eaae739f676a4ed13dbddf4539d7efefb875f6`，数值 SHA-256 与表中 JB2008 一致。

### 复现入口

先用 `uv sync --locked --python 3.11`。在已知历史数据的临时副本上运行，保留 DuckDB、GFZ 原始文件、SET 快照清单及目录结构。科学和桌面场景使用独立副本，Cocoa 的 `compute` 需要空的结果缓存。GUI 的 `empty` 模式使用空数据根，本身注入 HTTP 错误。本机有 Natural Earth 1:110m 时，用 `CARTOPY_DATA_DIR` 指向包含标准 Cartopy 目录结构的地图资源根。

```bash
uv run --locked python scripts/check_environment.py
THERMODENSITY_DATA_ROOT="$EMPTY_INIT_ROOT" uv run --locked python scripts/init_database.py
uv run --locked python scripts/smoke_test_models.py \
  --data-root "$SCIENCE_ROOT" --nrlmsis-mode database --local-only --batch 2048
uv run --locked python scripts/acceptance/verify_phase3.py --data-root "$SCIENCE_ROOT"
QT_QPA_PLATFORM=cocoa uv run --locked python scripts/acceptance/verify_phase4.py compute --data-root "$DESKTOP_ROOT"
QT_QPA_PLATFORM=cocoa uv run --locked python scripts/acceptance/verify_phase4.py reopen --data-root "$DESKTOP_ROOT"
QT_QPA_PLATFORM=cocoa uv run --locked python scripts/acceptance/verify_phase4.py empty --data-root "$EMPTY_DESKTOP_ROOT"
uv run --locked python scripts/acceptance/verify_phase5_stability.py --root "$CYCLE_A" "$CYCLE_B" --cycles 24
uv run --locked python scripts/acceptance/verify_phase5_restore.py --data-root "$RESTORED_PHASE4_ROOT"
```

`verify_phase5_stability.py` 从同目录的 `verify_phase3.py` 导入固定时间和 RSS 工具。两份循环数据根均含真实历史驱动，分别独立保存运行。若系统断网策略拦截 macOS 的 `/bin/ps`，可在保留进程采样的情况下禁止 Python 连接外部网络。本次对循环使用 Python 网络审计钩子，其余数据验证使用 macOS 沙箱断网。已有失败记录扣除后形成零计数，先前的字典比较会把它误判为新错误。脚本改为比较两个 `Counter`，继续严格核验每类新增记录。24 轮复验完成 48 个网格、48 个缓存命中、24 次取消和 336 个制品，日志轮转一次。进程 RSS 从第 12 轮的 1,086,357,504 字节升到第 24 轮的 1,146,748,928 字节，长期内存上限仍待验证。

`verify_phase5_restore.py` 需要含运行 `eb418a20-b451-489a-9196-545e579f6f89` 和 `5c7b723d-5cf1-4a5f-be21-ffc68520f760` 的 Phase 4 已恢复数据根。将 v0 包内成员 `./data/phase4-accepted.Xs0VFe/` 提取到仓库外，使用 `thermodensity-data backup --previous-root` 传入库中登记的旧数据根，再用 `verify-backup` 和 `restore` 解开。基线从 v0 内的原数据完成这一流程，复验 102 条观测及修订、两条原运行和 14 个制品。 [应用数据备份](USER_GUIDE.md#备份和恢复)

## 历史证据

本机 v0 压缩包位于仓库根的 `appVersion/v0/ThermoDensityStudio-v0.tar.gz`，同目录的 `SHA256SUMS` 用于验证整包，`MANIFEST.json` 以去掉前缀 `./` 的相对路径记录成员 SHA-256。以下命令从仓库根运行，将一份历史地图截图提取到仓库外并核验。

```bash
evidence_dir="$(mktemp -d "${TMPDIR:-/tmp}/thermodensity-evidence.XXXXXXXX")"
member="./data/jet-maps.jFqO8k/evidence/density-plate-carree.png"
/usr/bin/tar -xOzf appVersion/v0/ThermoDensityStudio-v0.tar.gz "$member" > "$evidence_dir/density-plate-carree.png"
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

需要复跑真实驱动的验收时，先将 `member` 设为所需数据根的包内路径，再用 `/usr/bin/tar -xzf appVersion/v0/ThermoDensityStudio-v0.tar.gz -C "$evidence_dir" "$member"` 提取所需的数据根成员目录。将提取出的目录作为脚本的 `--data-root` 或 `--root` 参数，输出写到独立临时工作区。

整理前原文保存在 v0 压缩包，表中路径相对解包根目录。已跟踪资料也可从本地 Git checkout 查看，例如 `git show 659cbd24a708896b1ba0085e057f8748026ebc7c:docs/PHASE5_ACCEPTANCE.md`。活跃文档中的基准值和许可条件继续引用这些历史证据。

| 历史原文在 v0 内的路径 | 整理前 Git 提交 |
| --- | --- |
| `docs/IMPLEMENTATION_PLAN.md` | `659cbd24a708896b1ba0085e057f8748026ebc7c` |
| `docs/PHASE2_PLAN.md`、`docs/PHASE2_ACCEPTANCE.md` | 同上 |
| `docs/PHASE3_PLAN.md`、`docs/PHASE3_ACCEPTANCE.md` | 同上 |
| `docs/PHASE4_PLAN.md`、`docs/PHASE4_ACCEPTANCE.md` | 同上 |
| `docs/PHASE5_PLAN.md`、`docs/PHASE5_ACCEPTANCE.md` | 同上 |
| `docs/MODEL_INPUTS.md`、`docs/MODEL_PROVENANCE.md`、`docs/DTM_EVALUATION.md` | 同上 |

### Phase 2 模型与驱动

`6735334` 完成三种驱动模式、来源追溯及独立固定点核验。NRL 日 Ap 与 storm-time 独立参考来自 NRL Fortran。JB2008 精确驱动基准来自 Orekit，另用 SET 核对舍入影响。历史工程测试 78 通过，覆盖率 94%。DTM2013 缺可审核源码和验证。DTM2020 两变体各有构建和许可缺口。 [模型验证](MODEL_VALIDATION.md) · [发布权利](RELEASE_RIGHTS.md#dtm-版本评估)

### Phase 3 全球网格与导出

`ca0052f` 记录 GFZ 与 SET 驱动的真实 2° 同场计算、分块与点值一致性、三种差异、科学文件回读、缓存及可取消后台任务。初次科学运行代码为 `8c090d4`。历史工程测试 99 通过，覆盖率 94%。 [科学文件与运行追溯](DATA_DICTIONARY.md#模型运行追溯)

### Phase 4 原生桌面

`fa79dc9` 记录 Cocoa 计算、同色标地图、经纬度点查、空库和网络失败恢复、跨进程打开原运行及 14 项导出。历史工程测试 115 通过。 [用户指南](USER_GUIDE.md)

### Phase 5 稳定性和原 MVP 审计

`18ebed6` 完成故障注入、隔离安装和数据根异路径恢复。原 24 轮重复验证中，48 个完整网格、48 个缓存命中、24 个块间取消、336 个制品均有效。历史审计 `659cbd2` 以 `18ebed6` 为代码基线，46 项中 44 项通过，缺口为 A.5 本机数据忽略及 D.7 两个正式可用模型。历史测试为 134 通过、0 失败、0 跳过，语句覆盖率 90%，模型独立回归 10 项。历史数据源核对包含 OMNI、GFZ、Kyoto 的 9 个 HTTPS 小窗口、153 条观测与重开覆盖检查。v1.0.0 复验沿用这些在线数据源证据。 [未决问题](OPEN_ISSUES.md)
