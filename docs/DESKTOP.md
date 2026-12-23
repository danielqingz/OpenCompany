# OpenCompany 桌面版

## 使用

- macOS 解压后双击 OpenCompany.app。也可以保留同目录的 OpenCompany-browser.command，双击后在浏览器使用，按 Ctrl+C 退出。两个入口共用数据，请一次只开一个。
- Windows 构建包需完整解压，打开 OpenCompany 目录中的 OpenCompany.exe。需要系统提供 Edge WebView2。
- 桌面包包含 Python。选已安装的 Ollama 模型或输入自己的平台密钥。桌面窗口关闭后本地服务退出。已有 API Key 不会写入数据库。
- macOS 数据目录为 ~/Library/Application Support/OpenCompany，Windows 为 %LOCALAPPDATA%\OpenCompany。用 uvx、pipx 或 pip 安装的 `opencompany` 命令使用同一个目录，请一次只开一个。桌面版不会自动读取源码目录里的数据库。迁移前退出两个版本，备份原数据，仅在目标没有项目时将完整的 company.sqlite3 复制到数据目录。
- 本地构建的 Mac 包只做临时签名，没有 Apple 开发者签名或公证。Windows 包也未做发布签名。公开分发前应在干净的目标系统验证启动、模型连接、文稿下载和重启恢复。

## 构建

在项目根目录使用 Python 3.11。打包工具只在构建环境中安装。源码运行仍只需 Python 标准库。

macOS

```sh
python3 -m venv .venv-desktop
.venv-desktop/bin/python -m pip install -r desktop/requirements.txt
.venv-desktop/bin/python desktop/build.py
dist/OpenCompany.app/Contents/MacOS/OpenCompany --ui-test
```

Windows PowerShell

```powershell
py -3.11 -m venv .venv-desktop
.venv-desktop\Scripts\python.exe -m pip install -r desktop/requirements.txt
.venv-desktop\Scripts\python.exe desktop/build.py
Start-Process -Wait -PassThru dist\OpenCompany\OpenCompany.exe -ArgumentList '--ui-test'
```

构建脚本会替换 dist 下同名的构建产物。默认用临时数据库运行 --smoke，验证应用内的网页和 API。--ui-test 另需图形桌面，打开临时窗口检查模型菜单加载后关闭，不创建付费项目。

GitHub Actions 的 Desktop builds 可手动触发，或由 v 开头的标签触发，分别生成两个平台的 ZIP 构建产物。工作流不发布 Release。
