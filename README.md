# ThermoDensity Studio

ThermoDensity Studio 面向本地热层大气质量密度模拟与可视化。当前为 Phase 5 本地研究开发版 `0.1.0.dev5`。可在 PySide6 窗口完成 NRLMSIS 2.1 与 JB2008 全球模拟、点位查询、模型比较、空间环境查询与同步、科学导出和历史重跑。可同步 NASA OMNI、GFZ 和 Kyoto WDC 数据，并通过 Pandas 或 Xarray 查询。后续阶段见 [实施计划](docs/IMPLEMENTATION_PLAN.md)。

## 安装与启动

首选测试平台为 macOS Apple Silicon。需要 Git、Python 3.11 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。如没有 Python 3.11，可先执行 `uv python install 3.11`。在仓库根目录执行：

```bash
uv sync --locked --python 3.11
uv run --locked python scripts/check_environment.py
uv run --locked thermodensity --version
uv run --locked thermodensity
```

也可使用 `uv run --locked python -m thermodensity` 启动。首次启动选择已有目录或新建目录。桌面会在后台初始化或升级 DuckDB，保留已有数据。窗口顶部显示当前数据根，底部显示日志目录。

### 安装本地构建制品

在验收所用的 macOS Apple Silicon 上，wheel 与 sdist 均可安装到独立的 Python 3.11 环境。先在仓库导出锁定的运行时依赖并构建制品，然后选其中一种安装。

```bash
uv sync --locked --python 3.11
uv export --locked --no-dev --no-emit-project --format requirements-txt -o /tmp/thermodensity-runtime.txt
uv run --locked python -m build
uv venv --python 3.11 /tmp/thermodensity-local
uv pip sync --require-hashes --python /tmp/thermodensity-local/bin/python /tmp/thermodensity-runtime.txt
uv pip install --no-deps --python /tmp/thermodensity-local/bin/python dist/thermodensity_studio-0.1.0.dev5-py3-none-any.whl
# 从 sdist 安装时，将上条命令的文件替换为 dist/thermodensity_studio-0.1.0.dev5.tar.gz
cd /tmp
/tmp/thermodensity-local/bin/thermodensity --version
/tmp/thermodensity-local/bin/thermodensity-data --version
/tmp/thermodensity-local/bin/thermodensity-grid --version
/tmp/thermodensity-local/bin/thermodensity
```

本机可能另有未跟踪的 `ThermoDensity Studio.app` 和 `appData/`。该启动器使用本机脚本、Python 环境和路径，适用于已有配置的机器。安装到独立环境时使用包提供的 `thermodensity` 入口，并选择对应数据根。当前版本的安装实测以及发布条件见 [Phase 5 验收](docs/PHASE5_ACCEPTANCE.md)。

## 本地数据与日志

CLI 默认使用启动目录下的 `data/`。桌面优先使用非空的 `THERMODENSITY_DATA_ROOT`，其次使用上次成功打开的目录。应用和数据库脚本按需创建 `raw/`、`processed/`、`db/`、`cache/`、`exports/`、`logs/`。默认数据目录不纳入 Git。

- 使用 `THERMODENSITY_DATA_ROOT` 为 GUI 与脚本指定同一个数据根目录。相对路径从命令的工作目录解析。
- 通过 `THERMODENSITY_LOG_LEVEL` 选择 `DEBUG`、`INFO`、`WARNING` 或 `ERROR`。默认 `INFO`。
- 数据库文件为 `db/thermodensity.duckdb`。日志位于 `logs/`，包含 `app.log`、`download.log`、`model.log` 和 `error.log`。下载日志记录任务 ID、窗口、尝试次数和质量统计。

## 备份与恢复

通过 `THERMODENSITY_DATA_ROOT` 指定要备份的工作区。命令的目标父目录应已存在。

```bash
THERMODENSITY_DATA_ROOT="$PWD/data" uv run --locked thermodensity-data backup /tmp/thermodensity-backup
uv run --locked thermodensity-data verify-backup /tmp/thermodensity-backup
uv run --locked thermodensity-data restore /tmp/thermodensity-backup /tmp/thermodensity-restored
THERMODENSITY_DATA_ROOT=/tmp/thermodensity-restored uv run --locked thermodensity
```

备份包括库、所需本地科学文件、结果缓存和已登记的本地导出。恢复到新目录后，可校验并离线打开原运行。外部原始文件与导出请根据备份清单另行保存。[备份、历史与故障排查](docs/USER_GUIDE.md#备份和恢复)

## 桌面操作

1. 在「全球密度模拟」选择 UTC、几何高度和网格。每个模型可独立选择 Automatic、Database 或 Manual。
2. 点击「开始计算」。任务进度和运行 ID 显示在窗口底部。点击地图或输入经纬度查询最近网格点。
3. 双模型使用「多模型比较」查看统一色标及三种差异图。点击模拟页「导出当前结果」保存科学数据、地图与 JSON。
4. 在「运行历史」筛选任务，打开原结果或用已记录参数重跑。「数据源与同步」管理历史数据覆盖和下载。

[桌面用户指南](docs/USER_GUIDE.md) · [Phase 4 验收](docs/PHASE4_ACCEPTANCE.md)

## 空间环境数据

在项目根目录列出产品并检查一个短 UTC 窗口。默认模式为离线，时间窗口为 `[start, end)`。

```bash
uv run --locked thermodensity-data catalog
uv run --locked thermodensity-data sync gfz Ap 2024-05-10T00:00:00Z 2024-05-13T00:00:00Z
uv run --locked thermodensity-data sync gfz Ap 2024-05-10T00:00:00Z 2024-05-13T00:00:00Z --mode online
uv run --locked thermodensity-data sync kyoto min_asysym 2024-05-10T21:00:00Z 2024-05-10T21:03:00Z --mode manual
```

- `online` 请求缺失及到期区间，`manual` 强制更新指定窗口。产品有窗口大小上限，较宽区间会拆分。通过 `--parameter` 可指定关注的参数。
- 默认刷新最近 30 天中超过 24 小时且非最终的数据，最多尝试 3 次，单次超时 25 秒。设置 `THERMODENSITY_SYNC_REFRESH_RECENT_DAYS`、`THERMODENSITY_SYNC_REFRESH_AFTER_HOURS`、`THERMODENSITY_SYNC_MAX_ATTEMPTS`、`THERMODENSITY_SYNC_TIMEOUT_SECONDS` 可调整策略。
- 同步退出码 `0` 表示覆盖完整，`1` 表示仍有缺口或下载任务失败，`2` 表示命令、配置或数据库错误，`130` 表示用户中断。失败或取消时已入库的数据保持可用。用 `thermodensity-data jobs --status cancelled` 筛选已取消任务。用 `thermodensity-data retry UUID` 重试所列范围下载任务。
- SET 的 JB2008 太阳指数和 dTc 由模型 Automatic 快照接口管理。历史同步默认产品可通过 `catalog` 枚举。字段、时间标签、质量和来源见 [数据字典](docs/DATA_DICTIONARY.md)。

在同一锁定环境的 Python 中运行以下查询。

```python
from thermodensity.core.config import load_settings
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.services.data_service import DataService

window = TimeWindow(parse_utc("2024-05-10T00:00:00Z"), parse_utc("2024-05-13T00:00:00Z"))
data = DataService(ObservationRepository(load_settings().database_path))
filters = {"source": "gfz", "parameters": ("Ap",), "cadence_seconds": 86400}
frame = data.query_dataframe(window, **filters)
dataset = data.query_xarray(window, **filters)
```

查询可附加 `product_id` 和 `revisions=True`。Pandas 保留带 UTC 时区的时间列，Xarray 使用 `observation` 维度和 UTC 时间属性。

## 模型计算

在锁定环境运行 Python。以下代码在同一 UTC、位置与 400 km 高度计算两个模型。结果以 kg/m³ 和 K 返回，`run_id` 可查询实际驱动、文件哈希和运行版本。

```python
from thermodensity.services.model_service import ModelService

service = ModelService.from_config()
point = dict(time="2025-01-01T12:00:00Z", altitude_km=400, latitude=53.5, longitude=122.3)

for model in ("nrlmsis21", "jb2008"):
    result = service.calculate(model=model, **point)
    print(model, result.density_kg_m3, result.temperature_k, result.run_id)
    history = service.history.get(result.run_id)
    print(history["provider_id"], history["provenance_status"])
```

- **Automatic** 是默认模式。NRLMSIS 调用 pymsis 的 CelesTrak 缓存，JB2008 读取由应用管理的 SET 缓存。网络、上游覆盖和数据质量会影响可算日期。可在启动 Python 前用 `PYMSIS_SPACE_WEATHER_FILE` 设置符合 CelesTrak 格式的已下载 CSV。
- **Database** 通过 `driver_mode="database"` 选择。NRLMSIS 自动检查并补齐 GFZ 的 Fobs、Ap 和 ap，`synchronize=False` 使用已有数据。JB2008 使用显式入库的 SET 专用数据，来源缺失时会列出参数和日期；参见 [SET 入库说明](docs/MODEL_INPUTS.md#jb2008)。
- **Manual** 通过 `driver_mode="manual"` 和 `manual_drivers` 提供 `ManualValue(values, unit, time_tags)`。模型的 `required_drivers` 和 `optional_drivers` 可由 `service.registry.metadata()` 查询。
- 经度、纬度、高度及时间可传入可广播数组。例如 `altitude_km=[[350], [400]]` 和 `longitude=[122.3, 123.3, 124.3]` 产生 `(2, 3)` 输出。NRLMSIS 可使用 `model_options={"geomagnetic_activity": "daily"}` 显式选择日 Ap。
- 模型条目分别列出软件验证与许可状态。NRL 源码与 SET 软件和数据的使用受各自条款约束。DTM 变体及未决项见 [DTM 评估](docs/DTM_EVALUATION.md)。

```bash
uv run --locked python scripts/smoke_test_models.py --batch 2048
```

[驱动说明](docs/MODEL_INPUTS.md) · [固定基准](docs/MODEL_VALIDATION.md) · [运行追溯](docs/MODEL_PROVENANCE.md) · [Phase 2 验收](docs/PHASE2_ACCEPTANCE.md)

## 全球网格模拟

已有 GFZ 与 SET 历史驱动时，可直接计算 2025-01-01 12:00 UTC、400 km、2° 的全球场。

```bash
uv run --locked thermodensity-grid \
  --data-root data/phase3-acceptance \
  --time 2025-01-01T12:00:00Z --altitude 400 --resolution 2 \
  --model nrlmsis21:database --model jb2008:automatic --local-only --progress
```

- `--model MODEL[:MODE]` 可指定一个或两个模型，省略模式时为 Automatic。 `--local-only` 关闭 Database 自动同步。Automatic 仍按各 Provider 的规则使用本地缓存或下载。
- 支持 5°、2° 和 1°。网格纬度包含两极，经度从 −180° 开始并排除 +180°。输出单位为 kg/m³，二维数组按纬度、经度排列。
- 导出目录默认是数据根下的 `exports/grid-<UUID>/`，也可用 `--output` 指定父目录。每个模型有 NetCDF、CSV、Parquet 和 300 dpi PNG。双模型另有共用色标图、三种差异图和 `comparison.nc`。 `summary.json` 包含实际驱动、质量、运行 ID 及文件 SHA-256。
- 默认显示 log10 密度。用 `--scale linear` 或 `--projection robinson` 调整地图。Cartopy 读取本机 Natural Earth 1:110m 海岸线，可通过 `CARTOPY_DATA_DIR` 指定已有资源。缺失时仍绘制带标签的经纬网并报告原因。
- Manual 模式使用 `--model nrlmsis21:manual --manual-drivers PATH`。JSON 顶层键是模型 ID，模型下每个驱动使用 `{"values": ..., "unit": ..., "time_tags": ...}`。文件来源和 SHA-256 保存到历史。具体参数见驱动规范。

从空数据目录准备真实驱动、运行逐点核验和检查现有产物的方法见 [Phase 3 验收](docs/PHASE3_ACCEPTANCE.md)。 [驱动规范](docs/MODEL_INPUTS.md)

## 测试与构建

```bash
uv lock --check
uv run --locked pytest -q
uv run --locked pytest --cov=thermodensity --cov-report=term-missing
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src/thermodensity scripts
uv run --locked python -m build
uv run --locked pre-commit run --all-files
```

可执行 `uv run --locked pre-commit install` 安装本地提交钩子。自动化测试使用临时本地目录、Qt offscreen、合成 fixture 和 mock HTTP。上述在线命令可用于单独执行真实源小窗口验收。

## 故障排查

- 找不到 `uv` 时，按官方安装说明安装并确认命令已加入 PATH。
- 安装时若选到系统 Python，执行 `uv sync --locked --python 3.11`。可运行环境检查脚本核对架构、版本和已安装的依赖。
- 无桌面会话可直接使用 `thermodensity-grid`。可用 `thermodensity --version` 或运行 GUI 自动化测试验证安装。桌面启动应在可用的图形会话中执行。
- 同一数据根忙时等当前进程的操作结束再试，或切换到独立数据根。遇到空间不足或数据库损坏时，查看 `logs/error.log`，并可从已校验的备份恢复到新目录。模型和下载日志按任务或运行 ID 定位，详见 [用户指南](docs/USER_GUIDE.md)。

[架构](docs/ARCHITECTURE.md) · [开发日志](docs/BUILD_LOG.md) · [待核查事项](docs/OPEN_ISSUES.md)

This software incorporates the MSIS® empirical atmospheric model software designed and provided by NRL. Use is governed by the Open Source Academic Research License Agreement contained in the file nrlmsis2.1_license.txt. [NRL release and license](https://map.nrl.navy.mil/map/pub/nrl/NRLMSIS/NRLMSIS2.1/)
