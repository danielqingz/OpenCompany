<h1 align="center">
  <img src="assets/readme/mark.svg" alt="OpenCompany" width="40" valign="middle" /> OpenCompany
</h1>

<p align="center">
  <a href="https://github.com/danielqingz/OpenCompany"><img src="https://img.shields.io/github/stars/danielqingz/OpenCompany?style=flat&amp;label=%E2%98%85&amp;color=08C" alt="GitHub stars" /></a>
  <img src="https://img.shields.io/badge/license-MIT-08C?style=flat" alt="License: MIT" />
  <img src="https://img.shields.io/badge/python-3.10%2B-08C?style=flat" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/macOS%20%7C%20Windows%20%7C%20Linux-4493F8?style=flat-square" alt="macOS, Windows, Linux" />
</p>

<p align="center">
  <sub><a href="README.md">English</a> · 中文 · 由 <a href="https://github.com/danielqingz/OpenCompany">Jiaqing Zhang (@danielqingz)</a> 独立发起</sub>
</p>

<h2 align="center">你的 AI 公司，你当 CEO。</h2>

<p align="center">
  开源，在你自己的电脑上运行。接上你的模型，给团队一个目标和一笔预算。它们分工、起草、互相审核，需要你拍板时来敲门。
</p>

<h3 align="center"><a href="#安装"><ins>开始使用</ins></a> &nbsp;·&nbsp; <a href="CHANGELOG.md"><ins>更新日志 →</ins></a></h3>

<p align="center">
  <img src="assets/readme/night-office.svg" alt="像素办公室：五位成员各在工位上，两位头顶有气泡，等 CEO 批复" width="960" />
</p>

## 公司模板

新建时点 **公司模板**，试试下面的示例，或换成自己的目标。每支团队都带着分工和验收标准，选好后点 **使用团队 → 查看分工**，确认后开工。

| 试用团队 | 示例任务 | 审核人会检查什么 |
| --- | --- | --- |
| [独立产品首发组 · 5 人](opencompany/web/templates/launch.json) | 用英文 X 帖和中文私信招募 5 位体验者 | 有没有夸大功能，读者是否知道如何参与 |
| [论文预审组 · 6 人](opencompany/web/templates/research.json) | 找出一段摘要的论证漏洞，给出修改稿 | 有没有改动数字、虚构引用或过度推断 |
| [小应用工作室 · 5 人](opencompany/web/templates/studio.json) | 做一个能撤销和清零的离线双人计分板 | 空状态、连续点击和手机操作是否合理 |

**分享自己的公司**　在办公室或模板预览里点 **导出模板**，核对公开内容后下载 JSON。朋友从 **公司模板 → 导入 JSON 文件** 打开，按需调整岗位，使用自己的模型和预算。[向社区分享模板](CONTRIBUTING.md#share-a-company-template)。

## 功能

<table>
<tr>
<td width="50%" valign="top">

### 像素办公室

每位成员一个工位。有事找你时头顶冒出气泡，点开看方案再拍板。你考虑的时候，其他人照常干活。

</td>
<td width="50%" valign="top">

### 你定目标，团队分工

写下目标和预算。负责人提出岗位、任务和每个人用的模型，你确认后开工，不满意就让它重排。

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 自带模型，混着用

一家公司最多接 8 个模型。开工前可以给开发、审核等岗位换模型，直接看预算变化。

</td>
<td width="50%" valign="top">

### 让原团队接着改

验收后点 **基于这版继续**，说一句“加个连胜统计”。原作者拿到上版源码，原审核人复核。你可以对比两版，试玩后再验收。

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 接手已有的产品

粘贴笔记，拖入文件夹或 zip，或者贴一个 GitHub 公开仓库地址。团队先读一遍，写一页入职简报，你改完再开工。

</td>
<td width="50%" valign="top">

### 财务、人事、法务

常规的事它们自己办：算薪资、批增员、查隐私与合规。只有例外才来问你。

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 审核与返工

每份成果都有人审。返工用完还谈不拢，带着审核人的保留意见交给你定。

</td>
<td width="50%" valign="top">

### 联网与沙箱

打开开关后，成员可以联网查资料，在模型平台的沙箱里跑代码验证。默认关闭。

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 交付能试玩的应用

开发类目标交付的是 HTML、CSS 和 JavaScript 源码。验收前先在隔离的预览里玩一局，不满意就带着原代码退回，满意再下载 ZIP。

</td>
<td width="50%" valign="top">

### 轻重自动安排

一句标语不会被当成大项目。人数和工作强度默认自动，也可以手动选 Instant、Medium、High。

</td>
</tr>
</table>

<p align="center">
  <img src="assets/readme/launch.png" alt="新建页：写下目标或选一个模板，选模型，生成分工" width="49%" />
  <img src="assets/readme/rules.png" alt="公司制度：一份公司章程和五份可编辑的流程" width="49%" />
</p>

**还有这些：**

- **公司制度**：一份章程、五份流程，都是纯文本，在「高级」里随时改。
- **模型额度**：在「高级」里设置每项任务的最大总 tokens 和最大输出，支持无上限；输出被截断时自动提高额度重试。
- **薪资账本**按版本展示估算费用，展开查看前期工作、交付、审核和法务的明细。待确认金额单列，核对账单后可以自己释放。
- **运行中调整**：加成员、换模型、追加资料，不用重来。
- **单独重试审核**会保留原稿。限流或平台过载时自动重试，最多两次。超时且费用未知的请求，等你确认后再试。
- **项目记录** 保存各里程碑的文稿和各版应用源码，不要的记录可以删除。
- **中英文界面**：默认跟随浏览器语言，随时可在顶栏切换。新项目用开工时的界面语言分工和写作，目标里另有要求时以目标为准。
- **零依赖**：只用 Python 标准库，数据存在本机的 SQLite 里。

---

## 支持的模型

<p>
  <kbd>OpenAI</kbd> &nbsp;
  <kbd>Anthropic</kbd> &nbsp;
  <kbd>Google Gemini</kbd> &nbsp;
  <kbd>DeepSeek</kbd> &nbsp;
  <kbd>xAI Grok</kbd> &nbsp;
  <kbd>Mistral</kbd> &nbsp;
  <kbd>Qwen</kbd> &nbsp;
  <kbd>Z.ai</kbd> &nbsp;
  <kbd>Groq</kbd> &nbsp;
  <kbd>OpenRouter</kbd> &nbsp;
  <kbd>Ollama</kbd> &nbsp;
  <kbd>+ 任何 OpenAI 兼容接口</kbd>
</p>

OpenAI 可选 GPT-5.4 mini、5.4、5.5、6 Luna、6.1 Terra、6.2 Sol 和 6.3 Astra。Anthropic 可选 Claude Haiku 5.5、Sonnet 5.6、Opus 5.5、Opus 5.6 和 Fable 5.2。列表里没有的新模型，选 **其他模型…** 填写模型 ID 和价格。第一行负责分工，同一平台的后续行可以留空复用密钥。具体可用模型取决于 API 账号。

各平台的默认模型和价格见[运行层说明](docs/RUNTIME.md#模型平台与价格)。

---

## 安装

**桌面预览版**　[macOS 和 Windows 构建说明](docs/DESKTOP.md)。桌面包内置 Python，项目保存在用户数据目录。尚未发布签名安装包。

需要 Python 3.10 或更高版本，以及一个模型平台的 API Key。用本机的 Ollama 不需要 Key。

### 安装命令

用 [uv](https://docs.astral.sh/uv/) 或 [pipx](https://pipx.pypa.io/)：

```sh
uvx --from git+https://github.com/danielqingz/OpenCompany opencompany --open
pipx install git+https://github.com/danielqingz/OpenCompany   # 之后运行 opencompany --open
```

安装版的项目保存在用户数据目录，和桌面版共用，请一次只开一个。

### 从源码运行

```sh
git clone https://github.com/danielqingz/OpenCompany.git
cd OpenCompany
python3 -m opencompany --open
```

- **Windows**：最后一行换成 `py -3 -m opencompany --open`
- **macOS**：也可以双击 [OpenCompany.command](OpenCompany.command)
- 浏览器没有自动打开时，访问 [127.0.0.1:8741](http://127.0.0.1:8741/)。按 Ctrl+C 停止。
- **端口被占用**：加上 `--port 8742`。同时开第二个时还要用 `COMPANY_DB=/path/to/other.sqlite3` 指定另一个数据库。
- **从环境变量读密钥**：启动服务时如果已设置 `OPENAI_API_KEY`、`ANTHROPIC_API_KEY` 等平台常用变量，密钥栏可以留空。

### 试玩再验收

点 **做应用**，或输入「开发一个离线石头剪刀布 App，支持计分和清零」。确认分工时检查是否显示 **交付离线 Web 应用和源码**。需要手动指定时，展开 **公司与团队设置**，选择 **交付类型**。

收到验收申请后，点 **运行应用**，试一局，再验收或退回修改。用 **下载项目 ZIP** 保存源码，解压后打开 index.html。下载的源码离开了预览沙箱，运行前请检查。当前支持纯前端 HTML、CSS 和 JavaScript。

[查看石头剪刀布样例](examples/rock-paper-scissors/)

### 第一次试用

接一个模型，人数和工作强度保留 **自动**，联网与沙箱保持关闭。

| 填写项 | 示例 |
| --- | --- |
| 公司名称 | 夜读书社 |
| 长期目标 | 让第一次参加社区读书会的人愿意开口交流。 |
| 第一个里程碑 | 写一份 150 字以内的招募文案和一份 60 分钟的主持流程。 |

在首页写目标或选一个模板，再选模型。检测到本机 Ollama 时可直接切换。公司名称和首个里程碑可在 **公司与团队设置** 填写。

点 **生成分工** 查看岗位和预计后续费用，满意后 **确认开工**。有申请时，点击工位气泡或「待你决策」。先看受影响的岗位和预留费用，处理完一条会打开下一条。

验收文稿时，选中文字后点 **批注选区**。验收应用时，在预览里点 **批注元素** 再点要修改的按钮。补上修改要求后点 **退回修改**，原作者会拿到版本和引用的位置。

退回文稿后，验收页会列出新旧开头、篇幅变化和每条意见的落实情况。要求「只改首句」时，首句之后连空格都逐字符核对。是否更吸引人，由你决定。

上面的例子有两份交付物，团队会分工协作。换成「给读书会写一句招募标语」，通常只需负责人分工、一人起草、一人核对，法务待命。想增加调研或审核，可以在开工前退回分工，写下要求。

---

## 现状

Alpha 版。

- 已用真实模型生成过分工并完成部分任务。完整项目走到验收、应用交付、其他平台、联网与沙箱都还没有用真实调用验证。
- 交付文稿和纯前端 Web 应用。不运行后端代码，不打包原生应用。批准发布或花钱只留下决定，不会真的发帖或付款。
- 不支持 PDF 和私有仓库。

要做的事在 [TODO](TODO.md) 里。

---

## 费用与隐私

- **预算不是账单上限。** 薪资按配置的价格估算，以平台账单为准。打开联网与沙箱后，单项任务可能超出预留。
- **只在本机用。** 服务只监听本机，没有登录，不要开放到公网。
- **密钥不落盘。** API Key 只在内存里，重启就没了，从环境变量读取的除外。
- **资料会发给模型平台。** 项目、资料原文和决定明文存在本机。上传前先去掉敏感内容。

---

## 参与开发

欢迎用中文或英文[报告问题、提出流程建议或展示你的公司](https://github.com/danielqingz/OpenCompany/issues/new/choose)。提交代码前可以先看[贡献指南](CONTRIBUTING.md)。

```sh
./check.sh
```

需要 Python 和 Node.js 22。测试用替身模型，不调用任何平台。

[运行层说明](docs/RUNTIME.md) · [更新日志](CHANGELOG.md) · [路线图](TODO.md)

## 关于这个项目

[danielqingz/OpenCompany](https://github.com/danielqingz/OpenCompany) 是 Jiaqing Zhang 于 [2026 年 12 月](https://github.com/danielqingz/OpenCompany/commit/0b56dfacabecd47916291570eb49690b1d83cba8) 发起的个人开源项目，想探索如何在像素办公室里管理一支 AI 团队。本项目与其他同名产品或组织无关联。列出模型服务商仅为说明兼容性，不代表双方有合作关系或获得了厂商背书。

分享使用体验、截图或录屏时，欢迎附上 [danielqingz/OpenCompany](https://github.com/danielqingz/OpenCompany) 的链接，方便读者找到你演示的项目。

## 许可证

OpenCompany 以 [MIT 许可证](LICENSE) 开源。软件的所有副本或实质性部分均须保留版权声明和许可声明。附上仓库链接完全自愿。
