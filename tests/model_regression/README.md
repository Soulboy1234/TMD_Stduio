# model_regression

Phase 2 起存放模型基准点回归测试，要求独立参考输出及有依据的容差。

## JB2008 后端身份

默认固定点和量化网格回归同时检查历史包版本 `1.2.7`、计算记录中的同一版本和 `pyatmos JB2008 numerical kernel`。请先核查[本机使用条件](../../docs/RELEASE_RIGHTS.md#co-05-使用范围)。

官方对照只在已配置原版适配器的隔离测试进程内执行。以本地已核实的官方 ZIP 和 `JB2008.f` 为准，核对完整 SHA-256，编译未改动的文件，登记二进制指纹。独立适配器须实际调用该库，在注册表声明 `SpaceWx Fortran` 与 `SpaceWx-b18c1607239d`，并在计算记录中提供同一版本、`SpaceWx JB2008 original Fortran` 和 `source_sha256`。NRL 对照须使用独立编译的原版和原参数，隔离默认轮子。

在上述环境中向 `pytest -m native_model` 添加 `--expect-spacewx-original`。该选项只指定预期身份，不能安装或切换内核。注册表与预期不符会在收集测试前终止。每个固定点及量化网格须通过相同数值断言和独立身份断言。不得根据待测输出推断预期版本，也不得用原版结果代替默认安装验收。见[本机记录](../../docs/BUILD_LOG.md#2026-12-17-co-05-依赖与原版复验)。
