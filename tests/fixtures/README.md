# fixtures

Phase 1 起存放可离线复现的最小数据样本，记录来源、版本及再分发条件。

`space_weather/` 中的 GFZ、Kyoto 和 SET 数据是手工编写的合成用例，覆盖源字段、
边界、缺测和版本语义。它们仅用于离线测试，既不是原始发布文件也不作为科学结果。

Phase 4 的 GUI 工作流使用在测试代码内定义的合成适配器、Manual JSON 和 GFZ HTTP 响应。它们检验操作、模式隔离和失败恢复。真实数值验收使用另行归档的历史驱动快照，提取入口见 [验收历史证据](../../docs/ACCEPTANCE.md#历史证据)。

- `space_weather/omni_high_res_synthetic.html`：合成HRO列表，只借用NASA官方原产品的列名/单位/结构；数值是人工fixture，非真实观测。用于HAPI连接失败后的同产品解析、入库、来源与覆盖回归。
