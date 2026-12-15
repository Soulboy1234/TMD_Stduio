# 贡献指南

本文说明在本仓库提交改动的流程与红线。全局工程规则以 [代理指引](AGENTS.md) 为准，
测试与验收标准以 [验收](docs/ACCEPTANCE.md) 为准；两者与本文冲突时，以
[代理指引](AGENTS.md) 和 [验收](docs/ACCEPTANCE.md) 为准。

- 仓库：`https://github.com/Soulboy1234/TMD_Stduio`
- 维护人：Wenbo（`liwb@cma.gov.cn`）
- 许可：MIT，全文见 [LICENSE](LICENSE)；第三方组件另有条款，见
  [发布权利核查](docs/RELEASE_RIGHTS.md)
- 安全问题的报告渠道见 [安全策略](SECURITY.md)，**不要**用公开 Issue 报告漏洞

## 适用范围

项目是本地优先的热层大气质量密度模拟与可视化桌面软件，优先级依次为
科学计算正确性、数据可追溯性、稳定性、可维护性、界面美观。任何改动都须能回答
“单位、时标、坐标、适用范围与数据来源是什么”，并保留可复核的证据。

## 开工前

1. 安装 Python 3.11 与 [uv](https://docs.astral.sh/uv/)，同步锁定依赖：

   ```bash
   uv sync --locked --python 3.11
   uv run --locked pre-commit install
   ```

2. 检查工作区状态，保护已有修改；不要在他人未提交的改动上叠加提交：

   ```bash
   git status --porcelain=v1 -uall
   git log -5 --oneline
   ```

3. 从最新 `main` 建分支，分支名能看出任务性质，例如
   `feat/grid-export-netcdf`、`fix/sync-cancel-timeout`、`docs/contributing`、
   `data/omni-status`。`main` 需保持可运行。

4. 先写清接口与验收条件，再实现最小可验证增量；涉及模型、驱动或数据契约的改动，
   先读 [架构](docs/ARCHITECTURE.md)、[数据字典](docs/DATA_DICTIONARY.md) 与
   [模型验证](docs/MODEL_VALIDATION.md) 的相关小节。

## 提交约定

- 使用 Conventional Commits，一次提交只做一件事，例如
  `fix(comparison): keep negative perturbations in relative difference`。
- 提交信息用英文小写主题行，正文写清动机、影响与验证方式，与现有历史风格一致。
- 提交前确认 `git diff` 只包含本次意图内的改动，不夹带格式化噪声或无关文件。
- 未经项目所有者明确授权，**不要** `git push`、打标签或发布；禁止
  `git reset --hard`、强制推送和改写他人提交。
- 文档与代码在同一次改动内保持一致：改了规范就同步更新引用它的文档、测试与
  `docs/BUILD_LOG.md`。

## 提交前自检

在仓库根执行[统一离线检查](docs/ACCEPTANCE.md#离线提交与合并检查)。提交前使用 `--fast`，合并前执行完整入口并在 PR 附证据与审查引用。下列分项命令用于复核和排错。原生套件只在核实使用条件后运行，未执行项须单列。

```bash
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src/thermodensity scripts
uv run --locked pytest -q -m "not native_model"   # 不调用待核查的具体模型实现
uv run --locked pytest -q                          # 全量，含模型回归
uv run --locked python scripts/acceptance/verify_web_console.py --json acceptance-web.json
git diff --check
```

只改文档时至少执行 `git diff --check`，并核对相对链接、标题锚点与文字引用；
涉及代码或配置时按 [测试策略](docs/ACCEPTANCE.md#测试策略) 选择分层。

## 测试纪律

- 自动化测试只用离线 fixture 与 mock；实时数据源仅用于手动 smoke test。
- 禁止为让测试通过而删除、跳过或用 `xfail` 掩盖失败，禁止降低验收标准。
- 新增行为须带断言其真实语义的测试；数值改动须说明基准来源。
- 合成 fixture 必须标明“合成”及用途，禁止用模拟数据冒充观测。

## 不得提交的内容

以下内容一律留在本地，且已由 `.gitignore` 覆盖：

| 类别 | 示例 |
| --- | --- |
| 凭据 | API key、访问令牌、口令、私钥、`.env` 实际值、Cookie |
| 个人数据 | 真实邮箱、手机号、住址、内网地址、他人姓名与账号 |
| 数据根 | `data/` 或用户另选数据根下的数据库、原始响应、缓存、日志、导出、浏览器配置 |
| 产物 | `build/`、`dist/`、覆盖率报告、`*.npz`、`.duckdb` 文件 |
| 本机信息 | 绝对个人路径、机器名、内部共享目录地址 |

新增配置项时，把真实值放进环境变量，并在 `.env.example` 用占位符登记变量名与
含义，不要写出可用的真实凭据。若误提交了敏感信息，参照
[安全策略](SECURITY.md#凭据误提交的处理) 处理并轮换凭据——仅删除文件不足以消除
历史泄漏。

## 行为准则

- 讨论针对代码、数据与证据，不针对人；复核意见须给出可验证的依据。
- 不夸大结论：未验证的能力写作“待验证”，失败的检查如实记录，不宣称已通过。
- 尊重数据供应方条款与引用要求，转载上游数据前先核对再分发条件。

## 报告问题与提议改动

- 缺陷与功能提议使用 [Issue 模板](.github/ISSUE_TEMPLATE/bug_report.md)，附版本
  （`thermodensity --version`）、平台、复现步骤与日志片段；日志中先清除个人路径、
  数据根位置与任何凭据。
- 代码改动通过 Pull Request 提交，模板会要求填写需求、验证命令与敏感信息自查结果。
- 安全漏洞、凭据泄漏与真实用户数据外泄走 [安全策略](SECURITY.md) 的私有渠道。
