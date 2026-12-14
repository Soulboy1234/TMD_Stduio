# 离线测试样本

| 目录 | 来源与用途 |
| --- | --- |
| `space_weather/` | 按 GFZ、Kyoto、SET 和 NASA OMNI 字段手工构造的合成样本，检验解析、边界、缺测和版本处理。`omni_daily.html` 覆盖日 F10.7 和填充值。`omni_high_res_synthetic.html` 覆盖 HAPI 连接失败后通过 OMNIWeb 获取同产品的解析、入库、来源与覆盖检查。 |
| `orbit/` | `synthetic_request.json` 是合成的 400 km 轨道请求。`astropy_frames.json` 和 `orekit_12_2_1.json` 是独立软件生成的数值参考，版本、生成条件和适用范围见[轨道验证](../../docs/ORBIT_VALIDATION.md#离线参考的来源)。 |
| `tmd_resnet/` | `author_features.json` 保存用作者原函数编码的合成输入及参考特征，用于核对[模型输入列](../../docs/MODEL_VALIDATION.md#tmd_resnetmodel)。 |

以上样本仅用于回归检查，不代表真实观测。浏览器控制台另用[合成适配器和本地回环服务](../web/conftest.py)验证交互、驱动模式隔离与失败恢复。真实历史驱动的复验记录见[历史证据](../../docs/ACCEPTANCE.md#历史证据)。
