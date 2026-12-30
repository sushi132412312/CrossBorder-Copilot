# 开发定位指南

[README 中的架构图](README.md#architecture) 展示完整数据流，[API 说明](README.md#api) 列出请求格式。当前入口是 [app.py](app.py) 的 Python HTTP 服务，前端由 [index.html](index.html) 加载普通 JavaScript 和 CSS。

## 按问题找代码

| 业务入口 | 处理路径 | 首选回归测试 |
| --- | --- | --- |
| 询盘工作台 | `app.js` → `storage.chat` → `agent.py`、`copilot.py`、`business.py`。按会话 ID 保存结构化需求 | [基础询盘](tests/test_copilot.py)、[多轮与报价](tests/test_v2.py) |
| 采购任务 | `tasks.js` → `POST /api/tasks` → `sourcing.start`。解析、规划、查供货条件、比较方案和校验，以逐行 JSON 返回轨迹 | [合并报价](tests/test_v33.py)、[约束](tests/test_v34.py)、[规划](tests/test_v35.py) |
| 议价与版本 | `workflow.js` 和 `planning.js` → `negotiation.amend`、`sourcing.simulate`、`sourcing.confirm`、`workflow.py` | [版本与成交](tests/test_v35.py)、[改量、恢复与风险](tests/test_v36.py) |
| 物流与金额 | `terms.py` 识别条件，`limits.py` 执行限制，`logistics.py` 提供演示航线，`sourcing.joint_plans` 联合比较工厂和运输 | [物流与利润](tests/test_v31.py)、[到港时间](tests/test_v36.py) |
| 图文选品与文档 | `vision.py` 和 `visual_encoder.py` 做检索，`document_readers.py` 和 `documents.py` 处理预览、导入和审核，`knowledge.py` 检索带来源的资料 | [导入](tests/test_documents.py)、[OCR](tests/test_v34.py)、[图片回退](tests/test_v36.py) |
| 客户与报表 | `sales.js` → `crm.py`、`preferences.py`、`selling.py`、`insights.py`。客户偏好须主动选择，报表按模拟成交记录统计 | [销售](tests/test_sales.py)、[偏好和核价](tests/test_v36.py) |

## 修改时要保持的行为

- **模型与规则**　可选 Qwen 建议意图和排序。MiniLM、CLIP 分别用于文本和图文检索。无模型时保留规则、关键词与 OpenCV 路径。图片相似度无法验证材质或尺寸。
- **金额与交期**　按毛利率计算最低单价，使用 Decimal 将 `成本 / (1 - 毛利率)` 向上取整到美分。合并单分摊费用后逐行核对整单金额。生产最快和到港最快是两个目标。供应商、MOQ、运输限制和预算优先于排序。
- **确认与成交**　导入文档后仍须人工审核报价。试算不生成版本，恢复历史要求会重新核价。确认前重算，成交前复核来源、版本和有效期。旧快照和客户 PDF 保留原值。同一报价系列只可模拟成交一次。
- **数据隔离**　开发交接保存在 Markdown。采购助手的对话、偏好和报价在 SQLite。标准工作台使用 `.local/workspace.sqlite3`，`--test-db` 使用可复用的 `.local/integration.sqlite3`。该参数不会自动清空旧数据。需要初始目录时使用临时库测试。

## 常用验证

在仓库根目录使用 Python 3.12 虚拟环境。Windows 未激活环境时可将 `python` 换成 `.venv\Scripts\python.exe`。

```powershell
python scripts/check_handoff.py
python -m unittest discover -s tests -p test_v36.py
python -m unittest discover -s tests
python evaluate_v36.py --no-clip
```

接口联调用 `python app.py --test-db --port 0 --open`。模型验证另用 `python evaluate_v36.py --local`，先核对已安装的模型和报告中的实际使用情况。`--write` 会覆盖发布报告。前端改动还要对涉及的 JS 执行 `node --check`，在浏览器走一遍受影响流程。完整云端命令见 [工作流](.github/workflows/checks.yml)。
