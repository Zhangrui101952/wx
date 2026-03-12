# 研招网专业目录监控（skill_ky）

## 项目说明
该脚本用于监控中国研究生招生信息网（`https://yz.chsi.com.cn/zsml/`）的硕士专业目录变化，按专业代码生成快照并检测新增专业：

- `zy`：专业型硕士
- `xs`：学术型硕士

当检测到新增专业时，可通过 PushPlus 自动发送微信通知。

## 安装依赖
```bash
pip install DrissionPage requests pandas
```

说明：
- 按要求保留 `DrissionPage`、`requests` 依赖；
- 脚本中 CSV 初始化使用 `pandas.read_csv(dtype=str, encoding='utf-8-sig')`。

## 使用步骤
1. 初始化快照（推荐首次先执行，避免把存量专业全部识别为“新增”）：
```bash
python monitor_major_codes.py --init-csv result_dedup_with_id_补充v1_packed_v2.csv
```

2. 常规监控（已有 `snapshot.json`）：
```bash
python monitor_major_codes.py
```

3. 若快照不存在，运行监控时先用 CSV 初始化：
```bash
python monitor_major_codes.py --baseline-csv result_dedup_with_id_补充v1_packed_v2.csv
```

4. 配置 PushPlus（Windows PowerShell）：
```powershell
$env:PUSHPLUS_TOKEN="你的PushPlusToken"
python monitor_major_codes.py
```

## 文件说明
- `monitor_major_codes.py`：主监控脚本（抓取、初始化、对比、推送）
- `snapshot.json`：本地快照文件（自动生成，已在 `.gitignore` 忽略）
- `.gitignore`：忽略快照、日志、缓存、环境变量文件
