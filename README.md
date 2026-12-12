<div align="center">

# 四六级试卷工作台

**面向英语四六级考生的本地真题学习与组卷导出工具**

<p><sub>在线答题 &nbsp;·&nbsp; 自由组卷导出 &nbsp;·&nbsp; 听力精听 &nbsp;·&nbsp; 口语跟读 &nbsp;·&nbsp; 原文解析 &nbsp;·&nbsp; 云端同步</sub></p>

<p>
  <a href="https://github.com/2270164571/etc4-load-system/stargazers"><img src="https://img.shields.io/github/stars/2270164571/etc4-load-system?style=flat&label=Stars&labelColor=334155&color=2563eb&logo=github" height="18" alt="GitHub Stars"></a>
  <a href="#-快速开始"><img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-475569?style=flat&labelColor=334155" height="18" alt="Windows | macOS"></a>
  <a href="#-技术栈与项目结构"><img src="https://img.shields.io/badge/Backend-FastAPI-0f766e?style=flat&labelColor=334155" height="18" alt="FastAPI"></a>
  <a href="#-技术栈与项目结构"><img src="https://img.shields.io/badge/Frontend-Vue%203-047857?style=flat&labelColor=334155" height="18" alt="Vue 3"></a>
</p>

<p><sub><a href="#-快速开始">快速开始</a> &nbsp;·&nbsp; <a href="#-核心功能">核心功能</a> &nbsp;·&nbsp; <a href="#-界面预览">界面预览</a> &nbsp;·&nbsp; <a href="#-常见问题">常见问题</a></sub></p>

<!-- 建议后续在这里放一张工作台主界面的清晰截图或 GIF 演示图 -->
<!-- ![工作台主界面](assets/screenshots/hero.png) -->

</div>

## 💡 为什么做四六级试卷工作台？

备考四六级时，常见几个让人头疼的问题：
- **真题资料零散杂乱**：网上找的 PDF 扫描模糊、排版不统一，答案和听力音频散落在不同文件夹里。
- **无法按题型专项刷题**：想集中刷 10 套阅读或翻译，却只能一整份 PDF 全部打印，既费纸又难整理。
- **缺少沉浸式自测与复盘体验**：对着 PDF 刷题要反复切页核对答案，写完作文/翻译也没人帮忙批改反馈。
- **错题勘误与新卷更新麻烦**：每次出新真题或发现错别字，都要重新到处找整包资源。

**四六级试卷工作台** 把历年四六级真题结构化沉淀到本地，提供「**在线刷题 + 自由组卷导出 + 听力精听 + 口语跟读 + 解析复盘 + 云端增量同步**」的一站式离线优先学习体验。

---

## ✨ 核心功能

### 📝 在线答题与沉浸式模考
- **灵活刷题模式**：支持整卷模考或按板块（写作 / 听力 / 选词填空 / 段落匹配 / 仔细阅读 / 翻译）专项练习，内置倒计时、暂停续作与全局答题卡。
- **题型专属交互**：选词填空支持词库快捷选取，听力板块内置倍速音频播放。
- **即时判分与复盘**：客观题交卷自动统计得分与正确率，支持按错题筛选复盘；写作与翻译支持接入 AI 进行主观题批改评估。

### 📄 按板块自由组卷 & 自定义排版导出
- **多维筛选与多选**：按四级 / 六级、年份自由筛选并批量勾选多套真题，支持一键查看原始 PDF 对照。
- **精细排版控制**：自由勾选需要的题型板块，自定义纸张、页边距、字体、字号、行距与智能分页（避免题干与选项被拆页）。
- **多格式输出**：支持导出 **PDF / Word (.docx) / TXT**，可按套独立打包为 ZIP 或合并为单个文档，并实时生成真实排版预览。

### 🎧 听力精听播放器
- 内置真题听力播放器，支持 **0.5x–2.0x 倍速**、前后跳转 10 秒、整段循环与 **A-B 片段复读**。
- 自动记忆每套试卷的收听进度与播放设置，支持键盘快捷键操作。

### 🎙️ SpeakLab 口语跟读实验室
- 支持逐句拆解原声跟读、可调重复次数与波形声学舞台可视化，边听边练语感。
- 内置本机录音与发音评测、点词释义弹窗、全文对照及历史练习记录，支持全键盘快捷键高效刷口语。

### 📖 答案精读与 AI 解析
- 左右分栏对照阅读（支持「专注看答案」模式），点击 **定位原文** 自动高亮题目依据。
- 涵盖选词填空逐题语法解析、段落匹配同义改写、阅读选项分析及写作/翻译范文与重点词汇；支持配置本地 Ollama 或兼容接口按需生成解析。

### ☁️ 云端题库增量同步 & 社区共创
- **增量同步中心**：一键检查云端题库与勘误更新，直观对比变更差异并按需拉取，无需重复下载整包。
- **本地修订与纠错反馈**：支持本地临时修订试卷内容，并可将发现的错漏或使用建议直接提交给社区维护者。

---

## 🖼️ 界面预览

> 截图持续补充中：将对应界面截图保存至 `assets/screenshots/` 目录并取消下方注释即可展示。

<table>
  <tr>
    <td align="center" width="50%">
      <!-- <img src="assets/screenshots/library.png" alt="题库浏览与选卷" width="100%" /> -->
      <sub><b>题库浏览与选卷</b> · 按四六级与年份多维筛选，直观查看各板块完整度</sub>
    </td>
    <td align="center" width="50%">
      <!-- <img src="assets/screenshots/export.png" alt="自由组卷与排版导出" width="100%" /> -->
      <sub><b>自由组卷与排版导出</b> · 按题型自由组合，自定义字号/页边距并实时预览 PDF</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <!-- <img src="assets/screenshots/practice.png" alt="在线答题与模考" width="100%" /> -->
      <sub><b>在线答题与模考</b> · 整卷/专项倒计时刷题，自动判分与 AI 主观题批改</sub>
    </td>
    <td align="center" width="50%">
      <!-- <img src="assets/screenshots/answers.png" alt="答案精读与原文定位" width="100%" /> -->
      <sub><b>答案精读与原文定位</b> · 左右分栏对照阅读，一键高亮原文依据</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <!-- <img src="assets/screenshots/speaklab.png" alt="SpeakLab 口语跟读实验室" width="100%" /> -->
      <sub><b>SpeakLab 口语跟读</b> · 逐句原声跟读、声学波形舞台与录音评测</sub>
    </td>
    <td align="center" width="50%">
      <!-- <img src="assets/screenshots/sync.png" alt="云端同步中心" width="100%" /> -->
      <sub><b>云端同步中心</b> · 增量检查题库与勘误变更，直观对比差异按需拉取</sub>
    </td>
  </tr>
</table>

---

## 🚀 快速开始

### 1. 下载安装包（零环境依赖，开箱即用）

前往本仓库的 [**GitHub Releases**](https://github.com/2270164571/etc4-load-system/releases) 页面，按系统下载最新版本的桌面安装包：

| 平台 | 安装包文件 | 安装与启动方式 |
| --- | --- | --- |
| **Windows (x64)** | `CET-Workbench-v*-Windows-x64.zip` | 解压到任意英文路径目录，双击 **`CET-Workbench.exe`** 启动，浏览器将自动打开工作台 |
| **macOS** | `CET-Workbench-v*-macOS-*.dmg` | 打开 `.dmg` 镜像，将 **`CET-Workbench.app`** 拖入 `Applications` 应用程序文件夹后双击启动 |

> **macOS 首次启动提示**：若系统提示“无法验证开发者”，可在访达中**右键点击应用 → 打开**，或在终端执行一次 `xattr -cr /Applications/CET-Workbench.app` 后再打开。

### 2. 点亮 Star 获取永久访问密钥

为了防止公共题库网关被滥用，云端题库同步与更新需要绑定免费访问密钥：
1. 在本页面右上角点击 **⭐ Star** 收藏本项目；
2. 打开工作台，进入 **「设置 → GitHub 点赞授权与访问密钥」**，点击授权验证；
3. 验证通过后即可自动签发**永久访问密钥**（绑定当前设备）。

### 3. 同步题库并开始学习

- 进入 **「同步中心」**，点击检查更新并一键拉取最新四六级真题库与勘误；
- 之后即可离线自由刷题、组卷导出、精听听力或进行口语跟读；
- 后续软件发布新版本时，可直接在 **「设置」** 中一键执行**增量热更新**，无需重新下载完整安装包。

---

## ❓ 常见问题

<details>
<summary><b>Q1：为什么同步题库需要点 Star 获取访问密钥？收费吗？</b></summary>

完全免费。访问密钥用于防止公共云端网关和存储流量被恶意脚本刷爆；只要给本仓库点亮 Star 并在工作台内完成一次授权，即可自动签发**永久有效**的设备专属密钥。
</details>

<details>
<summary><b>Q2：导出 PDF 需要额外安装软件吗？</b></summary>

导出 **TXT** 和 **Word (.docx)** 无需任何额外软件；如需将自定义排版直接渲染为 **PDF**，工作台会自动调用本机已安装的 **Microsoft Word** 或 **LibreOffice**（已加入系统 PATH）完成高质量转换。
</details>

<details>
<summary><b>Q3：题库、刷题记录和导出文件保存在哪里？安全吗？</b></summary>

所有题库数据、做题进度、听力记忆与导出文件均保存在**你的本地电脑**中，离线即可使用；除非你主动提交纠错或反馈，否则不会上传任何个人学习数据。导出结果可在工作台右上角「导出任务」中一键下载查看。
</details>

<details>
<summary><b>Q4：软件里的“大模型 / 本地模型”必须配置吗？什么情况下才需要配？</b></summary>

**完全不是必须的！** 不配置任何模型，即可直接使用**在线刷题（含客观题自动判分）、自由组卷导出、听力精听、查看已有同步解析、云端题库同步**等全部核心功能。

只有当你需要使用以下**进阶功能**时，才需要在「设置」中按需配置对应模型：

| 模型类别 | 是否必须 | 什么情况下才需要配置 | 支持方式 |
| --- | --- | --- | --- |
| **大语言模型（LLM）** | 可选 | 需要 **AI 批改写作 / 翻译主观题**，或按需 **AI 生成新试卷解析** 时 | 本机免费 **Ollama** 或任意兼容 OpenAI Chat Completions 的 API |
| **语音模型（SpeakLab）** | 可选 | 使用 **SpeakLab 口语跟读** 且需要**录音转写与发音评测**时 | 按设置页引导配置语音评测服务或本地环境 |
| **PDF 识别与版面模型** | 默认免配 | 软件默认内置轻量 **RapidOCR**（零显存、免配置），已满足常规局部纠错；**仅当需要自行做整卷高精度 PDF 版面解析**时才需切换 | 默认内置 RapidOCR / 可选本地模型（如 MinerU）或 API 接口 |

</details>

<details>
<summary><b>Q5：以后软件更新，每次都要重新下载完整安装包吗？</b></summary>

不需要。软件内置了**应用内增量热更新**机制，有新版本发布时，在工作台「设置」页点击检查更新即可快速完成升级。
</details>

---

## 🛠️ 技术栈与项目结构

- **前端**：Vue 3 · TypeScript · Vite
- **后端**：Python · FastAPI
- **桌面分发与更新**：PyInstaller（Windows 便携版 / macOS DMG）· 应用内增量热更新
- **云端网关**：Cloudflare Workers · R2 对象存储 · GitHub Star 授权验证

```text
etc4-load-system/
├── exam_workbench/       # Python / FastAPI 后端服务（题库、导出、答题、答案、同步与热更新）
├── web/                  # Vue 3 + TypeScript 前端界面
├── cloudflare_worker/    # 云端网关（授权验证、R2 媒体代理、社区收件箱中转）
├── config/               # 默认同步配置（本地覆盖 *.local.json 已被忽略）
├── scripts/              # Windows / macOS 打包与版本发布脚本
└── tests/                # 自动化测试用例
```

---

## 💬 反馈与免责声明

- **问题反馈与题目勘误**：可直接在工作台内通过「反馈 / 纠错」提交，或在 [GitHub Issues](https://github.com/2270164571/etc4-load-system/issues) 中留言。
- **免责声明**：本项目仅作为个人英语学习与开源技术交流工具，不自带任何受版权保护的考试原题文件；相关历年真题及音频版权归原权利人所有，请勿将本项目用于任何商业用途。

<div align="center">
  <br />
  <sub>如果这个项目对你的四六级备考有帮助，欢迎点一颗 ⭐ <b>Star</b> 支持一下！</sub>
</div>
