# 办公室交互取舍

用户在审批时最关心三件事。谁需要我决定？这版具体改了哪里？成稿能否直接拿走？

| 参考 | OpenCompany 中的做法 |
| --- | --- |
| [Motion Primitives · Morphing Dialog](https://motion-primitives.com/docs/morphing-dialog) | 点击员工或待批事项，审批面板短暂淡入。沿用原生对话框的焦点与退出行为，避免轮询重播。 |
| [Cult UI · Expandable](https://www.cult-ui.com/docs/components/expandable) | 常规审核意见折叠。审核有分歧、保留意见或依据不足时默认展开，CEO 先看到问题。 |
| [Aceternity UI · Compare](https://ui.aceternity.com/components/compare) | 对比两版文稿，桌面左右并排，窄屏上下排列。可选中新稿批注，无须拖动滑块来回找字。 |
| [Animate UI · Copy Button](https://animate-ui.com/docs/primitives/animate-ui/copy-button) | 只复制当前文稿。剪贴板写入成功后才显示“已复制”。权限不足时尽可能选中全文，提示手动复制。 |
| [Libraries.dev](https://libraries.dev/) | 借鉴 Border Beam 的边缘提示。新申请到达时边框短暂亮起，已有申请保持静止。像素员工继续使用现有资产。 |
| [React Bits · Count Up](https://www.reactbits.dev/text-animations/count-up) | 留给将来的里程碑回顾，例如已完成任务数。审批金额、预留和实际薪资直接显示当前值。 |

## 实现范围

全部复用现有 HTML、CSS 和 JavaScript，无需 React、CDN 或额外构建步骤。系统开启减少动态效果时，新增过渡全部停用。审批按钮、金额和状态不依赖动画。

文稿对比优先取本轮刚退回的版本，否则取上轮验收稿。用公共前缀和后缀定位从首处到末处的变化，多处修改之间的相同文字也可能被标亮。精确保留仍由后端逐字符检查。应用源码继续使用原有文件对比和沙箱预览。

## 回归

- 收到另一项审批时，正在编辑的退回意见仍在，焦点不跳转。
- 新旧正文包含 HTML 或 emoji 时按纯文本展示。展开对比时只出现两版，折叠后显示当前稿。
- 对比打开时，批注和复制都针对当前版本。拒绝剪贴板权限不会误报成功。
- 在桌面和 390 像素宽度检查版本、长链接、折叠行为与底部审批按钮。
