# 关键人线索工作台（KeyPersonLeadWorkflow）

本地 macOS 桌面软件：导入企业数据库 → 输入关键人姓名匹配电话与公司 → 按下载目录里的企业表格结构回填并导出。

## 功能

- **企业数据库（SQLite，本地）**
  - 天眼查导出包：`200万天眼查.tar.gz`（内含 `Elasticsearch.txt`，UTF-8 CSV）或直接解压后的 `Elasticsearch.txt`
  - 148万中国企业：`148万中国企业.csv`（GBK）
  - 顺丰快递 SQL：`顺丰.sql`（UTF-16LE 的 SQL Server INSERT 脚本）或 7z 压缩包（`.001`/`.7z`，需本机有 7z 工具；流式读取不占磁盘）
  - 微信开放社区数据：`微信开放社区 230w数据.txt`（无表头 CSV，提取昵称/备注 → wxid/微信号）
  - 每个数据源单独导入/更新：重复导入同一来源自动替换旧数据；可随时补充新库
- **姓名匹配**：输入关键人姓名 → 列出姓名、电话、公司名称、职位、数据来源
- **公司匹配**：输入公司名 → 列出法人、电话、状态等
- **表格回填**：选择 `公司名称 / 姓名 / 电话 / 职位 / 是否使用企业微信 / 重要级` 结构的 xlsx → 按公司名匹配本地库 → 回填 姓名/电话/职位 → 另存为 `*_已回填.xlsx`（不改原表）

## 使用

### 图形界面（推荐）

```bash
./build_app.sh              # macOS：生成 dist/关键人线索工作台.app
open "dist/关键人线索工作台.app"
# 或源码直接运行
python3 run_gui.py
```

Windows 版（PyInstaller 不能交叉编译，需在 Windows 上运行）：

```bat
build_win.bat
:: 产物 dist\KeyPersonLeadWorkflow\KeyPersonLeadWorkflow.exe
:: 和 dist\KeyPersonLeadWorkflow-Windows-x64.zip
```

没有 Windows 机器：把仓库推到 GitHub 后，`.github/workflows/build.yml` 会在
`windows-latest` + `macos-15` 上自动打包，Artifacts 里下载
`KeyPersonLeadWorkflow-Windows-x64.zip` / `KeyPersonLeadWorkflow-macOS-arm64.zip`。

三个标签页：**姓名匹配** / **数据库管理**（导入+统计）/ **表格回填**。

### 命令行

```bash
python3 -m src.cli stats                         # 数据库统计
python3 -m src.cli import <路径>                 # 自动识别数据源导入/更新
python3 -m src.cli import x.tar.gz --source tyc  # 指定天眼查
python3 -m src.cli import x.csv --source cn148   # 指定148万
python3 -m src.cli import 顺丰.sql --source sf     # 顺丰快递 SQL（或 .001）
python3 -m src.cli import 微信.txt --source wx     # 微信开放社区数据
python3 -m src.cli search 黄文喜                  # 按姓名查电话+公司
python3 -m src.cli search 闽发 --company         # 按公司查
python3 -m src.cli fill ~/Downloads/xxx.xlsx     # 回填表格（默认输出 *_已回填.xlsx）
python3 -m src.cli gui                           # 打开界面
```

## 数据与路径

- 源码运行：数据库 `data/leads.db`（可用环境变量 `KPLW_DB` 指定别的路径）
- 打包后的 .app：数据库 `~/Library/Application Support/KeyPersonLeadWorkflow/leads.db`（同样支持 `KPLW_DB`）
- 修改 `src/config.py` 可调整默认表格路径 `DEFAULT_XLSX`

## 测试

```bash
python3 -m pytest src/tests -q
```

## 目录

```
src/
  config.py    路径与默认值
  parsers.py   天眼查 / 148万 / 顺丰 SQL / 微信 TXT 解析器（流式）
  db.py        SQLite 表结构、检索
  importer.py  导入/更新（先入暂存表，成功后整体替换）
  matcher.py   表格回填
  cli.py       命令行
  gui.py       tkinter 界面
  tests/       单元测试
run_gui.py     界面入口（PyInstaller 用）
app.spec / build_app.sh  打包
```
