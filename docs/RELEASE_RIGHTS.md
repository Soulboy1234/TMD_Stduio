# 发布权利核查

按[权利与分发要求](#权利与分发要求)查各组件及对应核查记录。下文按记录日期区分官方原版、项目使用的 Python 包和本地模型资产。尚待确认的事项见[发布与交付](OPEN_ISSUES.md#发布与交付)。

## 轨道验证资料

2026-12-15 查阅 [ICGEM 长期场目录](https://icgem.gfz.de/tom_longtime)、[2023 格式说明](https://icgem.gfz.de/docs/ICGEM-Format-2023.pdf)、[ICGEM 网站条款](https://icgem.gfz.de/imprint)及 [IGS SP3-d 格式说明](https://files.igs.org/pub/data/format/sp3d.pdf)（2016-02-21 版，第 5 页）。当前仅支持本机研究已核对的 ICGEM EGM96 静态场文件，原始 SHA-256 为 `5247a9e9c316dd2c8f8fd491d53be0e163cb5cb3676b021754240cc9e44cb43b`。格式文档用于独立实现解析，系数、第三方星历、反演密度和 IERS 数据由使用者按来源条款本地提供。未确认随软件再分发权，本次不捆绑这些资料。历史实验数据来源见[两星回算](ORBIT_VALIDATION.md#champ-与-grace-a-沿轨密度和传播回算)。

## CO-05 使用范围

2026-12-17，沿用[原版研究核查](#2026-12-14-官方内核复核)。本机归档的 NRL、SpaceWx 原始发布件、JB2008 协议、Fortran 文件和 pymsis 接口源包均复核原指纹。使用未改动的原版、独立接口及离线基准输入。未分发第三方内核或驱动。原始声明和协议随隔离的本机编译件保留。

同日比对 [pyatmos 1.2.7](https://pypi.org/project/pyatmos/1.2.7/) 和 [pymsis 0.13.0](https://pypi.org/project/pymsis/0.13.0/) 的 PyPI 发行件和本机文件，复核 [ATMOS](https://github.com/lcx366/ATMOS/tree/ac957e7aa9732ba7786163599974275a9e5fe8cd) 和 [pymsis](https://github.com/SWxTREC/pymsis/tree/d8170cbde127aa802fc48b9deaf328f25ce32eb5) 上游版本。按 [setuptools 移除说明](https://setuptools.pypa.io/en/stable/deprecated/pkg_resources.html) 使用 82.0.1 作独立缺依赖试验。默认发行包仅检查文件、接口和合成替身，未执行这两份移植或修改版的原生计算。原有使用依据、再分发和 D.7 核查事项保留。

## 2026-12-14 官方内核复核

2026-12-13 至 14 日复核。所有者未提供单独授权，仅核对公开条款并在隔离环境开展本机非商业学术研究。
以下适用范围不延伸到二进制分发、商业服务、第三方翻译或 GitHub 发布。

- **NRLMSIS 2.1**　重新下载[官方原版](https://map.nrl.navy.mil/map/pub/nrl/NRLMSIS/NRLMSIS2.1/nrlmsis2.1.tar.gz)，SHA-256 与下文原版一致。按原协议 §2、§4，使用原始参数、未改动的 Fortran 文件和独立 F2PY 接口，在临时包附原协议及 §4(c) 声明。pymsis 0.13.0 的 MIT 接口取自锁文件所列 sdist（SHA-256 `8c3bd36fa188361a5caa92ae054e9f0a93b8a5de6935e201c312d9d0fdbbbe70`）。[软件包条款](https://raw.githubusercontent.com/SWxTREC/pymsis/v0.13.0/MSIS2_LICENSE)与[构建脚本](https://raw.githubusercontent.com/SWxTREC/pymsis/v0.13.0/tools/download_source.py)仍有下述修改权限与说明问题。未取得预编译修改版的补充授权。
- **JB2008**　[SpaceWx 许可](https://spacewx.com/wp-content/uploads/2026/10/JB2008_License_Agreement.pdf)及[官方 ZIP](https://sol.spacenvironment.net/JB2008/downloadables/jb2008.zip)哈希与下文一致。按 §3、5、6，仅从自己的程序调用原版 `JB2008.f`（SHA-256 `b18c1607239db881940a7b91635a7af39edc82306cf10854ec12080397227999`），使用隔离的外部接口与归档驱动。§7 的输出发表条件仍适用。[ATMOS 源码](https://raw.githubusercontent.com/lcx366/ATMOS/ac957e7aa9732ba7786163599974275a9e5fe8cd/pyatmos/jb2008/JB2008_subfunc.py)自述从 Fortran 翻译。在两个上游仓库的公开 issue 检索中未找到可证明两份修改或翻译获许可的答复。未找到依据不等于权利方否认授权。
- **Swarm**　用户已确认接受 [ESA 条款](https://earth.esa.int/eogateway/documents/20142/1564626/Terms-and-Conditions-for-the-use-of-ESA-Data.pdf)（1.1，2023-09-20）并限定内部科研用途。Data provided by the European Space Agency (ESA). [数据门户](https://swarm-diss.eo.esa.int/)的原始数据、内部对照报告及统计不进入 Git。后续公开使用须另查 §B.5、B.9、B.10 等条件。
- **版本库**　构建件排除作者参考代码，但 Git 另有三份 `models/tmd_resnet/reference/*.py.txt` 受跟踪，现有本地接入授权没有明确其公开分发范围。合并或推送前还须确认这部分历史内容。未修改或发布第三方源码、模型权重及驱动文件。

## D.7 核查范围

2026-11-24 复核当时的安装环境、锁定分发件和权利人公开条款。D.7 核查范围为项目所有者在自己电脑上进行个人、非商业的学术研究。该次核查的 NRLMSIS 与 JB2008 均登记为 `experimental`。各自的具体依据见下文。

## 权利与分发要求

| 对象 | 已核对条款与需确认事项 |
| --- | --- |
| ThermoDensity Studio | 2026-12-07 由项目所有者确认采用 **MIT**：`LICENSE` 为完整 MIT 全文（`Copyright (c) 2026 Wenbo`），`pyproject.toml` 声明 `license = "MIT"` 与 `license-files = ["LICENSE"]`，构建元数据带 `License-Expression: MIT`，sdist 与 wheel 均随附该文件。该许可只覆盖本仓库自行编写的代码与文档，不改变第三方条款：NRLMSIS 2.1 与 JB2008 的非商业限制、数据供应方的引用与再分发要求仍独立适用，因此 MIT 不构成对模型或数据再分发的授权。远端历史提交 `a2210b1` 曾含同名许可，本次为重新确认，不是沿用旧提交的推定。 |
| pymsis 0.13.0 与 NRLMSIS 2.1 | NRL 原版许可覆盖本机非商业学术研究。当前 pymsis 修改版 wheel 的权利链仍需确认。 [NRLMSIS 2.1 本机研究核查](#nrlmsis-21-本机研究核查) |
| pyatmos 1.2.7 与 SET JB2008 | 官方 Fortran、Python 移植、驱动和输出各有适用条件。当前 Python 移植的本机研究依据仍需确认。 [JB2008 本机研究核查](#jb2008-本机研究核查) |
| TMD_ResNetModel | [本地接入与测试授权](#tmd_resnetmodel-本地接入授权)涵盖真实权重测试。权重与 Notebook 不随仓库或安装包分发。三份参考源码副本受 Git 跟踪，公开分发范围待核。 |
| NASA OMNI、GFZ 与 Kyoto WDC | 按实际产品注明来源、版本及引用。GFZ Kp/ap/Ap 产品已有 CC BY 4.0 和 DOI 记录。Kyoto 允许科学使用，通常需在发布 quicklook 前联系 WDC，已发布的实时 AE 数字值及 provisional 适用其公开例外。出版和演示须注明数据供应方、Kyoto WDC 及相应 DOI。Kyoto 声明地磁指数禁止商业应用。OMNI 的汇编产品及贡献数据按相应产品元数据核对发行条件。 [数据字典](DATA_DICTIONARY.md) · [OMNI](https://omniweb.gsfc.nasa.gov/html/ow_data.html) · [GFZ](https://kp.gfz.de/en/data) · [Kyoto](https://wdc.kugi.kyoto-u.ac.jp/wdc/Sec3.html) |
| CelesTrak SW-All.csv | 已核对来源、格式说明入口和引用。主动发布整份上游 CSV 或含该文件的备份前，需确认 CelesTrak 与数据贡献方的再分发条件。 [Space Data](https://celestrak.org/SpaceData/) |
| Natural Earth 1:110m 海岸线 | 权利人将站上发布的栅格及矢量地图数据标明为公有领域。2026-12-08 从已存在的本地 4.1.0 shapefile 派生 `web/static/orbit-coastlines.geojson`（134 段、经纬度保留 5 位小数），随 sdist/wheel 分发供轨道三维地球离线显示；文件属性保留数据入口、版本、用途、许可入口和原始 .shp/.shx/.dbf SHA-256。生成器为 `scripts/build_orbit_coastlines.py`，只读取显式提供的本地文件；原 Cartopy PNG 底图路径继续读取本地缓存。本次沿用既有公有领域条款核查，未重新联网下载。 [Natural Earth 使用条款](https://www.naturalearthdata.com/about/terms-of-use/) |
| NASA Blue Marble 自然色贴图 | 2026-12-09 从 NASA 官方资源下载原始 `land_ocean_ice_2048.jpg`（2048×1024、266,599 字节），未重采样或改色，随包保存为 `web/static/earth-natural-color-2048.jpg`。官方 Blue Marble 2002 页面说明这些图像向教育者、科学家、博物馆及公众免费提供；NASA 媒体指南允许教育/信息用途，包括计算机图形模拟，并要求注明 NASA 来源、不得暗示背书，另行标注的第三方版权素材须按其条款处理。本图官方署名为 NASA/GSFC、Reto Stöckli（地表/浅海）、Robert Simmon（海色/合成），未发现本图单独的第三方版权声明。页面显示 NASA/GSFC 静态合成底图说明；`earth-natural-color.source.json` 保留完整署名、来源/使用条款 URL、访问日期、观测时段、原图 SHA-256 与用途。素材按 NASA 指南使用，不将本仓库 MIT 当作素材许可，也不将历史合成当作实时观测。 [官方来源与署名](https://science.nasa.gov/earth/earth-observatory/the-blue-marble-true-color-global-imagery-at-1km-resolution/) · [NASA 媒体使用指南](https://www.nasa.gov/nasa-brand-center/images-and-media/) |
| Qt 与原生依赖 | v1.2.0 起界面层不再使用 Qt，锁定依赖中已无 PySide6，分发包只含 Python 源码、静态页面与科学库。若日后重新引入 Qt 或制作独立桌面安装包，须按拟分发组合复核 LGPL/GPL 或商业条款与第三方声明。 [Qt for Python 许可清单](https://doc.qt.io/qtforpython-6/licenses.html) |
| three.js r155（三维球面） | 2026-12-17 核对[官方 npm 包](https://registry.npmjs.org/three/-/three-0.155.0.tgz)及其 SHA-512。保留 `three@0.155.0`，将 `build/three.module.min.js` 原样随包分发为 `static/vendor/three.module.min.mjs`（645,566 字节，SHA-256 `da09bac718fc60c80f72ee712c43bf7d7c497fdf84f505c46328f1b0c11d800d`）。保留文件头 `@license` 和 `static/vendor/three.LICENSE` 原文（Copyright 2010-2023 Three.js Authors），sdist 和 wheel 均需包含代码和许可。 [three.js 许可](https://github.com/mrdoob/three.js/blob/r155/LICENSE) |
| DTM2013、DTM2020 | DTM 模型和驱动的具体许可、独立验证和 Fortran 构建状态继续由独立条目跟踪。 [DTM 评估](#dtm-版本评估) |

备份和结果可包含原始驱动、实际输入、模型输出和图表。对外共享前，项目所有者应按涉及的模型、数据和拟发布形式核对各自条款并取得所需授权。正式发布还要求两种模型可正式比较及目标平台实际验证。[正式发布门槛](ACCEPTANCE.md#正式发布门槛)

模型接入前须核对并记录底层代码、包装包及驱动数据的适用许可。许可未确认时可进行接口设计和 mock 测试。按已核实条款允许的模型仅限相应场景的本地测试，未经确认不得宣称获准业务部署。OMNI、GFZ、Kyoto 等数据按发布方要求署名，注明实际产品、数据版本和 DOI 或产品引用。

## NRLMSIS 2.1 本机研究核查

以下来源均于 2026-11-24 核查。

- **实际实现。** 锁定 `pymsis 0.13.0`，对应 tag 提交 `d8170cbde127aa802fc48b9deaf328f25ce32eb5`。CPython 3.11 macOS arm64 wheel 与 `uv.lock` 的 SHA-256 `ec4c3a20aab38edcf24d293c5a471a65642347c02b24a1839e6c73f875aae48c` 一致。已安装的 `msis.py`、`msis21f.cpython-311-darwin.so` 和 `msis21.parm` 与 wheel 对应文件逐字节一致。Adapter 显式指定 `version="2.1"`，包装层调用 `msis21f`，Meson 将 NRL 2022-04-04 的 2.1 Fortran 与独立 F2PY 包装层编译为该扩展。其参数文件与 NRL 原版的 SHA-256 相同。ThermoDensity Studio 通过包装 API 调用现成后端，项目源码、wheel 和 sdist 以依赖方式使用 pymsis。 [Adapter](../src/thermodensity/models/nrlmsis21.py) · [pymsis 0.13.0 发布](https://github.com/SWxTREC/pymsis/releases/tag/v0.13.0) · [Meson 构建](https://github.com/SWxTREC/pymsis/blob/v0.13.0/src/meson.build) · [NRL 原版 tarball](https://map.nrl.navy.mil/map/pub/nrl/NRLMSIS/NRLMSIS2.1/nrlmsis2.1.tar.gz)
- **条款明确覆盖。** Python 包的 MIT 许可要求在副本或实质部分中保留版权和许可声明。NRL 原版 tarball（SHA-256 `41e47b29f795d36a5cc252b2858aa2a384c4a7323ace3d48d3ea2f2b37a1a6a8`）内的 `nrlmsis2.1_license..txt` 是《Open Source Academic Research License Agreement》。第 2 条允许研究、学术及非营利的使用、复制、修改，禁止商业使用。第 4(b) 条要求改动者注明所改内容和日期、公开源码并交付给作者或 NRL Code 7630，第 4(c) 条要求每份副本随附协议并在包含 MSIS 或衍生软件的包中保留规定的声明。第 4(a) 条对收费转让软件、衍生物或模型数据产品要求 NRL 知识产权法律顾问书面同意。原版在本机非商业学术使用有公开许可依据。 [Python MIT](https://github.com/SWxTREC/pymsis/blob/v0.13.0/LICENSE) · [NRL 原版 tarball](https://map.nrl.navy.mil/map/pub/nrl/NRLMSIS/NRLMSIS2.1/nrlmsis2.1.tar.gz)
- **当前 wheel 仍需确认。** pymsis 的 `MSIS2_LICENSE` 文本要求事先取得 NRL 法律顾问书面同意才可修改，和 2.1 原版协议不同。v0.13.0 的构建步骤对 2.1 源码执行编码清理，修改 `msis_init.F90` 的参数路径长度，并修改 `msis_calc.F90` 的质量密度求和以避开未初始化输出位。锁定 wheel 的随附许可文件只有 Python MIT，sdist 的 `MSIS2_LICENSE` 也与原版 2.1 协议不同。公开构建脚本和 PR 可核对补丁内容，但当前证据缺少 wheel 所依据的 NRL 条款说明及改动交付、规定声明的证据，或覆盖该变更的单独授权。向 pymsis 维护者查询具体构建和授权来源，由 NRL Code 7630 或 IP Counsel 确认适用条款。取得依据前保持当前适配器为 `experimental`。另一条可行路径是独立接入未经修改的 2022 原版 Fortran，保留原许可和规定声明，并以同样的驱动及数值基准验证新后端。 [固定版 MSIS2_LICENSE](https://cdn.jsdelivr.net/gh/SWxTREC/pymsis@v0.13.0/MSIS2_LICENSE) · [构建脚本](https://github.com/SWxTREC/pymsis/blob/v0.13.0/tools/download_source.py) · [求和 PR](https://github.com/SWxTREC/pymsis/pull/102) · [路径 PR](https://github.com/SWxTREC/pymsis/pull/106) · [NRL Code 7630](https://www.nrl.navy.mil/ssd/branches/7630/)
- **历史驱动。** D.7 的 NRLMSIS 路径使用 GFZ Potsdam JSON API 已存档的观测 F10.7（`Fobs`）、日 `Ap` 和 3 小时 `ap`。以 81 个 Fobs 日值计算中心均值，地磁数据分别取 definitive 的日值和三小时值。GFZ 对这些量注明 CC BY 4.0。保留 GFZ Potsdam、实际产品、下载时间、版本或状态、来源哈希，引用 DOI 10.5880/Kp.0001 及 Matzka 等人论文。CelesTrak 属于另一驱动路径。 [GFZ 数据与 API](https://kp.gfz.de/en/data) · [GFZ 格式、许可和引用](https://kp.gfz.de/app/format/Kp_ap_Ap_SN_F107_format.txt) · [数据 DOI](https://doi.org/10.5880/Kp.0001) · [论文 DOI](https://doi.org/10.1029/2020SW002641) · [实际驱动](MODEL_VALIDATION.md#nrlmsis-21-驱动)

## JB2008 本机研究核查

以下来源均于 2026-11-24 核查。

- **实际实现。** 锁定 PyPI `pyatmos 1.2.7` 的 2024-11-05 wheel，SHA-256 `e9a81a7dd754770c0c8c7f3c32c4799ac8cd306abc5ca41443ec353c30029ac6` 与 `uv.lock` 一致。Adapter 直接导入 `pyatmos.jb2008.JB2008_subfunc.JB2008`，通过 Numba/llvmlite JIT，显式传入时空参数及 SET 指数。已安装核心与 wheel、ATMOS 提交 `ac957e7aa9732ba7786163599974275a9e5fe8cd` 的对应文件逐字节一致，文件最早引入于 2021-06-07，自述翻译自 Bruce R. Bowman 2008 年 Fortran。Python 包声明 MIT，需保留版权及许可文本。 [Adapter](../src/thermodensity/models/jb2008.py) · [PyPI 1.2.7](https://pypi.org/project/pyatmos/1.2.7/#files) · [实际核心源码](https://github.com/lcx366/ATMOS/blob/ac957e7aa9732ba7786163599974275a9e5fe8cd/pyatmos/jb2008/JB2008_subfunc.py) · [最早引入提交](https://github.com/lcx366/ATMOS/commit/7145ef616d77e8ded32cbd0b9faad6911d3098a0)
- **历史来源与条款。** 2017-10-22 存档的 SET 页面公开了 `JB2008.for.txt`，并链接同日存档的 JB2006/JB2008 License。该许可允许免费使用和符合鸣谢条件的分发，同时明确禁止修改、适配和翻译源码及驱动。旧代码链接返回的可读源文件存档时间为 2023-06-29（SHA-256 `177a98e99e5fed1a95f7eea60d1b834688a5ea3e390bd025a171fa90c657caca`）。现官网链接的 `jb2008.zip`（SHA-256 `0b310c9e259b5ca9285d570610d52afa5964d82506ea4fb43e995a8332535d6a`）含 2023 年 Fortran 与 SET README，README 标注 2008 SET 版权保留及官网许可。可读源码的存档时间与现行 ZIP 内的构建材料日期均晚于移植首次提交。旧版条款的翻译限制已有直接证据，移植实际使用的是哪份发布件、下载时适用条款及有无单独授权仍未知。 [2017 SET 代码页面](https://web.archive.org/web/20171022181251id_/http://sol.spacenvironment.net/~JB2008/code.html) · [2017 SET 许可](https://web.archive.org/web/20171022181245id_/http://sol.spacenvironment.net/~JB2008/License.html) · [2023 旧址源码存档](https://web.archive.org/web/20230629035610id_/https://sol.spacenvironment.net/~JB2008/code/JB2008.for.txt) · [现行官方资源](https://spacewx.com/jb2008/) · [现行官方 ZIP](https://sol.spacenvironment.net/JB2008/downloadables/jb2008.zip)
- **现行官方模型。** 2026-10 路径下的 SpaceWx 协议（PDF SHA-256 `71cd2c6c31f2f86ac7925c4918b4a69f202acbae168c3bb4c62c439e9a8953b4`）第 3 条允许为自身研究、教育、工程及内部用途安装、编译、使用及从自有程序调用官方软件。第 5 条只允许为编译和与自有程序接口所必需的修改、适配或翻译，禁止分发修改版及将修改版的结果表示为 JB2008 结果。现行条款确认了官方发布件的研究调用范围。早期移植授权须由其来源发布件、当时的条款或单独许可确定。 [SpaceWx 协议](https://spacewx.com/wp-content/uploads/2026/10/JB2008_License_Agreement.pdf)
- **驱动与输出。** 第 6 条将 `SOLFSMY.TXT` 和 `DTCFILE.TXT` 及更新文件提供给该协议定义的 Software 使用。未经 SpaceWx 书面同意，禁止作为独立数据产品或作为商业产品、服务的一部分再分发。对本项目的具体移植使用这些历史文件是否适用，仍需确认。第 7 条允许使用和分享计算得出的密度、温度及衍生图表和分析于科研、工程出版物、报告、论文及演示，须采用 SpaceWx 的 Publication Acknowledgement 与引用。商业数据产品、服务及系统性替代软件需另获许可。对外使用前应取得对应版本的鸣谢文本。 [SOLFSMY.TXT 源](https://sol.spacenvironment.net/JB2008/indices/SOLFSMY.TXT) · [DTCFILE.TXT 源](https://sol.spacenvironment.net/JB2008/indices/DTCFILE.TXT) · [SpaceWx 协议](https://spacewx.com/wp-content/uploads/2026/10/JB2008_License_Agreement.pdf)
- **未决事项。** 由 ATMOS/pyatmos 维护者 Chunxiao Li 提供原 Fortran 发布件、取得时间与条款，由 SpaceWx/SET 确认翻译和分发依据、终端研究使用及历史驱动和输出条件。当前 `pyatmos 1.2.7` 保持 `experimental`。若证据排除该后端，另行评估官方 Fortran 77 `JB2008.f` 与独立包装接口。官方示例使用 GNU Fortran legacy 模式和固定字段 I/O。需验证目标平台工具链、保留原版源码及声明、沿用已归档 SET 指数，并在注册前重跑 Orekit、SET 及同网格验收。 [SpaceWx 联系方式](https://spacewx.com/contact-us/) · [ATMOS 项目](https://github.com/lcx366/ATMOS) · [独立数值基准](MODEL_VALIDATION.md#jb2008)

## DTM 版本评估

2026-11-21 权利核查针对 DTM2013 的具体源版本及 DTM2020 operational、research 两种变体。DTM2013 尚缺可核验源代码与系数版本，以及明确的本地运行许可。SWAMI/MCM 的 DTM2020 许可限定学术、非商业用途，并约束修改、传播和复制。业务、气象业务或其他非学术用途须先取得对应授权。项目尚未引入 DTM2020 原始源码、系数或 wrapper，两条目录记录保持 `license_pending`。 [MCM 许可](https://github.com/swami-h2020-eu/mcm/blob/a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0/docs/license.rst) · [各变体驱动、基准和编译试验](MODEL_VALIDATION.md#dtm-验证)

## 2026-12-08 · 轨道工具依赖与基准

- SciPy 1.17.1 已是当前环境的间接依赖，本次列为 `>=1.15,<2` 的直接依赖并锁定，用于 DOP853、事件求根和极值定位。已核对安装分发件的 SciPy BSD 三条款许可；源码与引用见 [SciPy](https://github.com/scipy/scipy/tree/v1.17.1)。本项目通过依赖使用，不复制第三方求解器源码。
- 独立数值参考采用 Orekit 12.2.1（[Apache-2.0 原文](https://github.com/CS-SI/Orekit/blob/12.2.1/LICENSE.txt)）与 Hipparchus 3.1，通过 Maven Central 获取本地 jar 并保存指纹。JPype1 1.8.1 和临时 Corretto 17 JVM 仅用于生成器，不作为应用依赖或分发内容。仓库只保存自编生成器、输入、数值输出及来源说明。
- Astropy/随包 IERS_B 和 ERFA 公开参考用于离线坐标验证，版本与实际 EOP 在 fixture；没有引入实时自动下载。新增测试不调用尚存权利缺口的两个原生密度后端，也不将合成情景表述成观测。

这些工具的许可不改变原有 MSIS、JB2008、驱动产品和输出的限制，不构成业务部署或对外分发授权。

## TMD_ResNetModel 本地接入授权

2026-12-15，项目所有者确认 TMD ResNet 由本人开发并拥有全部权限，明确授权本次充分测试，包括真实权重推理、模型结构、随机采样和轨道调用。该确认记录本次测试依据。本次未要求对外分发模型或变更发布状态。

2026-12-11 项目所有者明确要求优先复用“我的代码”，复制所需源码与权重到当前模型目录，
并使用真实权重核对手工单点和 Dropout 性能。本次授权覆盖相应本地复制、适配、测试。
原代码未随附单独 LICENSE；不从项目 MIT 许可推导模型代码、权重、训练数据或输出的
公开再分发/业务使用许可，相关范围保持待核。完整 HDF5 与含历史输出/路径的 Notebook
留存在模型子包本地，Git 与构建件排除这些文件，指纹单独记录。
TensorFlow/tf-keras 通过可选依赖使用；本机安装元数据分别为 Apache 2.0 / Apache 2.0，
未修改上游包。独立基准和发布范围待核期间，模型状态保持 experimental。
