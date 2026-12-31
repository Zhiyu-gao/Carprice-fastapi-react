# RAG 评测集与脚本

## 目标

把 RAG 的“感觉还行”变成可比较的固定指标：每次改切块、embedding、检索参数或提示词后跑同一套题库，比较前后变化。

- 检索层： Hit@K、Recall@K、MRR@K、nDCG@K
- 答案层（可选）：关键词是否答全、禁止词是否出现、资料无答案时是否正确拒答
- 报告：每次在 `eval/reports/` 生成一份 JSON 和 Markdown

## 评测集格式（JSONL，每行一条）

```json
{
  "id": "warranty_001",
  "category": "numeric",
  "question": "星云 X1 的整车质保期是多少年或多少公里？",
  "relevant": [
    {"source": "星云X1用户手册", "contains": ["9年", "18万公里"]}
  ],
  "reference_answer": "整车质保期为 9 年或 18 万公里。",
  "must_include": ["9", "18"],
  "must_not_include": []
}
```

字段说明：

- `id`：唯一编号。
- `question`：用户会怎么问。
- `relevant`：什么算“检索到了正确资料”。
  - `source`：期望命中的文件名包含的文字，可以是字符串或字符串数组。
  - `contains`：命中的片段正文里必须**同时**出现的关键词。
  - 多个 `relevant` 表示需要多条证据；`Recall@K` 按覆盖了几条证据计算。
- `must_include`：答案必须包含的关键词（用于答案层校验）。
- `must_not_include`：答案里不应出现的内容。
- `unanswerable: true`：资料里没有答案，答案应明确说“资料中未找到/未提及”；此时 `relevant` 可以为空。

建议初版收集 **30～50 条**真实问题，覆盖：明确问题、换个说法、数字题、多个证据、资料中没有答案的问题。题库要跟着文档版本一起提交，不要只留在某个人电脑里。

## 运行方式

### 方式一：容器内直接检索（推荐，读取线上同一份 SQLite + Qdrant）

R7000 上部署目录为 `/data/projects/carprice`：

```bash
cd /data/projects/carprice
docker exec vehicle_ai_service uv run python scripts/rag_eval.py \
  --dataset eval/rag_golden.jsonl \
  --cutoffs 1,3,5 --gate-k 5 \
  --min-hit 0.8 --min-recall 0.7 --min-mrr 0.7
```

### 方式二：走线上接口，同时评估答案

在能访问 Nginx 入口的机器上（例如 R7000 本机）：

```bash
cd /data/projects/carprice
docker exec vehicle_ai_service uv run python scripts/rag_eval.py \
  --dataset eval/rag_golden.jsonl \
  --http-base http://nginx \
  --with-answer \
  --username admin@nrydawang.shop --password '你的密码' \
  --min-hit 0.8 --min-answer-pass 0.8
```

或者先登录拿 token：

```bash
docker exec vehicle_ai_service uv run python scripts/rag_eval.py \
  --dataset eval/rag_golden.jsonl \
  --http-base http://nginx --token '<JWT>' --with-answer
```

> 注意：`--with-answer` 会真实调用大模型，耗时和费用都比纯检索高；建议平时跑纯检索回归，发版或改提示词时再跑 `--with-answer`。

## 指标含义

- **Hit@K**：Top-K 结果中只要有一条满足任一 `relevant` 规则就算命中。
- **Recall@K**：`relevant` 中有多少条证据被 Top-K 覆盖到。
- **MRR@K**：第一条命中排在第 1 位得 1 分，第 2 位得 0.5 分，以此类推，最后取平均，越接近 1 越好。
- **nDCG@K**：同时考虑命中与排序位置，排得越靠前分越高。
- `unanswerable` 用例不参与检索指标计算，只在 `--with-answer` 时检查拒答。

## 门禁

传了 `--min-hit` / `--min-recall` / `--min-mrr` / `--min-answer-pass` 时，低于阈值脚本退出码为 1，可直接接入 CI 或发布前手动检查。
