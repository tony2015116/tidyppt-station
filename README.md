# tidyppt-station：测定站一站式软件

把测定站日常要做的三件事放进一个 Windows 程序，**不需要安装 R 或 Python**：

| 页签 | 做什么 | 来自 |
| --- | --- | --- |
| 1. 系统关注 | 立即或每 N 分钟删除“维护 > 系统关注”里的警报，并统计历史 | [tidypptsdd-py](https://github.com/tony2015116/tidypptsdd-py) |
| 2. 数据下载 | 用 Chrome 或 Edge 逐台测定站、逐天下载 CSV，可每天定时 | [tidypptsdd-py](https://github.com/tony2015116/tidypptsdd-py) |
| 3. 数据监控 | 采食、体重、未识别等日常监控，生成中文报告和表格 | [tidypptsdm-py](https://github.com/tony2015116/tidypptsdm-py) |
| 4. 运行统计 | 下载和监控成功、失败多少天，哪天为什么失败，补下缺的数据 | |
| 5. 设置 | 站点与账号、数据文件夹、浏览器、定时任务 | |

![系统关注](docs/img/alerts.png)

**全场下载完就监控**：勾选数据下载页签的“全场下载完自动监控”后，一个场当天全部下载完才监控一次，报告写进这个场的“监控结果”文件夹：

- 每天定时下载：这个场的所有定时下载任务（一区、二区……，同一个站点的几个任务也分别算）当天都完成后才监控。
- 在窗口里点“开始下载”：这个场的所有站点当天都下载过（手动或定时）后才监控。
- 还差哪个，运行日志里会写明；数据监控页签显示每个站点今天是否已下载，也可以随时点“运行监控”。

## 文件夹

只需要在“设置”页签选一个**数据文件夹**，程序按“所属场”分开存放：

```
D:\测定站数据\                         ← 数据文件夹
└─ 一场\                                ← 所属场（默认就是站点名）
   ├─ 原始数据\
   │  ├─ NonEmptyCSVs\101\location101_2026-12-16data_2026-12-17download.csv
   │  ├─ EmptyCSVs\103\…
   │  └─ 一场-西区\NonEmptyCSVs\301\…    ← 同一个场的另一个站点网站
   └─ 监控结果\
      ├─ 2026-12-16\index.html、monitor.xlsx
      ├─ 离场猪名单
      └─ 换耳标登记
```

- 站点 = 设置页签保存的一个测定站网站（网址 + 账号）。在站点旁边的“所属场”填同一个场名，几个站点网站的数据就放在同一个场里，并一起监控。
- 同一个场的几个站点如果有相同的测定站编号，监控会提醒并先不放进这些测定站，免得把两台不同的测定站当成一台。

![数据下载](docs/img/download.png)
![数据监控](docs/img/monitor.png)
![运行统计](docs/img/stats.png)
![设置](docs/img/settings.png)

## 使用

1. 在 [Releases](https://github.com/tony2015116/tidyppt-station/releases) 下载 `tidyppt-station-setup.exe`，双击安装，不需要管理员权限。也可以下载 `tidyppt-station-windows.zip`，解压到固定的文件夹（如 `D:\tidyppt-station`），双击 `tidyppt-station.exe`。以后点窗口右上角的“检查更新”，一般只需下载约 1 MB。
2. **设置**：新建站点，填网址、账号和所属场并“保存站点”，选数据文件夹。第一次打开时先显示这一页。
3. **数据下载**：选站点，填测定站编号或分组、日期，点“开始下载”。表格里每台测定站每天一行，显示有数据、无数据或失败的原因。
4. **数据监控**：下载完自动打开，显示监控结果，“打开报告”看报告；也可以选场后点“运行监控”。各批次开始测定的时间不同时，在“开始测定日期”点“按批次设置…”，给每个批次填一个日期（批次就是定时下载任务的名称，如 batch1），之前的数据不监控。
5. **系统关注**：打开程序时显示的第一页，用数据下载页签选的站点。

### 定时任务

- 每天定时下载：数据下载页签“添加定时…”（站点要勾选“记住密码”）。勾选了“全场下载完自动监控”时，这个场的最后一个定时下载完成后接着监控。
- **按场定时**：一个场有几个站点网站时，点“添加定时…”，“范围”选“整个场”再点“下一步…”，在弹出的窗口里给每个站点填测定站编号或分组、用 ↑↓ 排好顺序。每天到点依次下载各站点，全部下完后监控一次；某个站点失败不影响后面的站点。在“所有定时任务…”里按站点分行修改。
- 定时删除系统关注：系统关注页签“开启定时”。
- **自动补下**：每天的定时下载同时补上最近 30 天里缺少或不完整的数据。有没下载成功的，1 小时后自动重试，当天最多 3 次，只下载还缺的。
- **暂停**：在“所有定时任务…”里选中任务点“暂停”，到点不运行，设置都保留；点“恢复”继续。恢复后的第一次下载会补最近 30 天缺的数据，更早的在数据下载页签选日期手动下载。全场下载完自动监控不等暂停的任务。

任务在 Windows 任务计划程序的 `tidyppt-station` 文件夹里，电脑需开机并登录。

### 设置

保存在 `%APPDATA%\tidyppt-station\`，与 tidypptsdd.exe、tidypptsdm.exe 互不影响：

- `config.json`：站点、密码（Windows 加密）、分组、定时任务
- `monitor.json`：数据监控的设置
- `station.json`：所属场、全场下载完自动监控、各批次的开始测定日期
- `下载记录\`：每个站点、每个定时任务最近一次下载完成的日期
- `运行记录.jsonl`：每次下载和监控的结果，“运行统计”从这里统计
- `系统关注历史.csv`、`logs\`（`logs\每天\` 按天保存，保留 100 天）

第一次打开时，会把 tidypptsdd 已保存的站点、密码、分组、系统关注历史和 tidypptsdm 的监控设置复制过来；它们原来的定时任务不会复制，仍由原来的程序运行。

### 命令行

```
tidyppt-station.exe run --profile 一场            下载昨天的数据；一场今天全部下载完后再监控
tidyppt-station.exe run --start 2024-02-18 --end 2024-02-19 --no-monitor
tidyppt-station.exe run --farm-task 一场全场         按场定时任务：依次下载各站点，再监控
tidyppt-station.exe alerts --profile 一场         删除系统关注
tidyppt-station.exe monitor --farm 一场           只运行数据监控
```

## 开发

```
pip install -e ".[test]"
pytest
pyinstaller --noconfirm packaging/tidyppt-station.spec
python packaging/make_app.py
```

`src/tidyppt_station/theme.py` 是界面的配色和控件样式（与 [yingzi-downloader](https://github.com/tony2015116/yingzi-downloader) 一致），`packaging/preview.py` 生成说明里的截图。

打包时库的版本固定在 `packaging/versions.txt`。只改程序代码时运行环境不变，用户可以用小更新包；改了这些版本，用户需要重新下载一次完整的程序。
