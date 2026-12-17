# CO-07 初版分镜与配图保留记录

[5.1.2 审查](../AUDIT_5_1_2.md#问题与关闭条件)中的两份候选资料成组保留在原路径。
[初版制作日志](../BUILD_LOG.md#2026-12-15-95-分钟后宣传片讨论稿)和[后续实录方案](../PROMO_STORM.md#声画设计)均引用初稿，初稿内嵌四格配图。
《95 分钟后》使用隔离工作区的合成情景，片中读数仅供分镜讨论。

| 文件 | 原路径及恢复目标 | 来源 |
| --- | --- | --- |
| [初版分镜](../PROMO_STORYBOARD.md) | `docs/PROMO_STORYBOARD.md` | `77ecfe6` 首次提交，`8879e4b` 增补新版入口 |
| [四格配图](keyframes.jpg) | `docs/promo/keyframes.jpg` | `77ecfe6` 首次提交，保留原始 JPEG |

## 验证与恢复

[SHA-256 清单](storyboard.sha256)对应原审查基线 `04e91c4`，路径相对仓库根。
在含该提交的仓库根执行以下命令，先核验当前原件，再从 Git 提取到全新临时目录核验恢复副本。

```bash
set -eu
manifest="$PWD/docs/promo/storyboard.sha256"
shasum -a 256 -c "$manifest"
dest="$(mktemp -d)"
git archive 04e91c4 docs/PROMO_STORYBOARD.md docs/promo/keyframes.jpg | tar -xf - -C "$dest"
(cd "$dest" && shasum -a 256 -c "$manifest")
```

若未来获准归档，先记录两份文件的实际新旧路径和提交号，再成组使用 `git mv`。
单独记录相对链接修订，核对两处历史入口、分镜内图片和其他文档引用，保留原始清单。
回退时先还原链接修订，再按映射反向移动两份文件。如原路径已有其他内容，先在临时目录核对差异，保留双方副本。
恢复后重验指纹并运行[文档回归](../../tests/unit/test_document_links.py)。
