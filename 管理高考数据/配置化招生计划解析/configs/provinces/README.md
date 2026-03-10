# provinces 配置说明

## 文件原则
- 一省一文件。
- 文件名建议与 `province` 字段一致（便于检索）。
- 模板文件：`TEMPLATE.json`

## 当前配置
- `北京.json`
- `天津.json`
- `河北_历史.json`
- `河北_物理.json`
- `黑龙江_历史.json`
- `黑龙江_物理.json`
- `山西.json`

## 注意事项
- `json_to_csv.parser` 决定省份解析器：
  - `province_v1`：北京/天津/河北/黑龙江
  - `shanxi_zj_v1`：山西征集志愿
- `module_path` 可按环境调整为实际脚本路径。

## 更新记录
- `2026-03-10 14:58:14 +08:00`
  - 初始化省份配置文件与模板文件。
