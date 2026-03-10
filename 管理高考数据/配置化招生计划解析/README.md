# 配置化招生计划解析

## 目标
用两套统一脚本处理所有省份：
1. `pdf_to_json.py`：PDF -> OCR JSON  
2. `json_to_csv.py`：JSON -> CSV（按省份配置切换解析器）

## 目录
- `pdf_to_json.py`：统一 OCR 脚本。
- `json_to_csv.py`：统一 CSV 生成脚本。
- `configs/`：配置目录（每省一个配置文件）。

## 执行方式
1. 先执行 PDF -> JSON
```bash
python pdf_to_json.py
```

2. 再执行 JSON -> CSV
```bash
python json_to_csv.py
```

3. 指定省份执行（可多次传）
```bash
python pdf_to_json.py --province 天津 --province 山西
python json_to_csv.py --province 天津 --province 山西
```

## 关键约定
- 每个省份一个配置文件：`configs/provinces/*.json`
- 省份差异通过配置 `json_to_csv.parser` 处理，不在命令层分叉脚本。
- OCR Token 默认从环境变量读取：`PADDLE_OCR_TOKEN`

## 更新记录
- `2026-03-10 14:58:14 +08:00`
  - 新建配置化解析目录与两套统一脚本。
  - 新增北京、天津、河北（历史/物理）、黑龙江（历史/物理）、山西配置。
