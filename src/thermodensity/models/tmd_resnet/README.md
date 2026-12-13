# TMD_ResNetModel 本地资产

本目录由项目所有者于 2026-12-11 授权，从作者提供的 API v3 复制用于本地接入和测试。
运行代码只从本目录的 `weights/` 读取 HDF5；不需要研究目录，不含外部软链接。

- `adapter.py`：Database/Manual 接口、元数据和密度均值/标准差。
- `features.py`：复用作者 `tool.py` 的 67 列编码，去掉不使用的日均列。
- `screening.py`：OMNI原生1分钟样本筛选、有效分母均值、当前缺测与空历史窗口双侧线性补缺、逐窗计数和审计摘要。
- `runtime.py`：直接加载原完整模型（不编译优化器），原生 MC Dropout 和冻结成员掩码。
- `reference/*.py.txt`：原始 `model.py`、`tool.py`、`dataIO.py` 的副本，仅规范行尾空白（源指纹另存）。`.txt` 用于防止
  被误导入；基准只提取原始预测函数，避免依赖 Notebook 显示组件。
- `reference/*.ipynb`：本地保留原手工情景、训练预处理与太阳指数准备 Notebook；含旧输出和工作站信息，
  不进入版本库与构建件。
- `weights/*.hdf5`：108,111,384 字节的完整原权重，不进入 Git 或构建件。
- `assets.json`：这些副本的 SHA-256 和字节数，以及源码的源摘要与空白规范化记录；复制后无需回读来源目录。

`uv sync --locked --extra tmd-resnet` 安装可选后端。模型缺文件或依赖时显示 unavailable，
其它模型不受影响；权重哈希在加载时核对，错误会明确报告。当前只支持本机受控研究，
代码/权重再分发范围尚未确认，不能从项目 MIT 许可推导作者资产的发布许可。
验证规则与复现入口见项目 `docs/MODEL_VALIDATION.md` 的 TMD 章节。
