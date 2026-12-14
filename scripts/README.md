# 个人主页每日自动更新脚本说明

本工具位于 `scripts/daily_update/`，配合 GitHub Actions（`.github/workflows/daily-update.yml`）每天自动汇总以下 4 类数据源，并**仅在检测到实际变更时自动发起 Pull Request** 供你审核合并：

1. **Google Scholar 学术数据**：自动更新 Citations、h-index、i10-index、Papers 总数、单篇高引论文引用数（如 `A Survey on LLM-as-a-Judge`），以及新发表的顶会/期刊论文（内置 SerpApi → Google Scholar 直连 → Semantic Scholar 三级容错）。
2. **飞书邮箱（飞书开放平台 API）**：扫描收件箱中的论文录用通知邮件（OpenReview / CMT / EasyChair / 顶会期刊通知），结合大模型精准抽取论文标题、会议/期刊名、Oral/Findings 标签、录用时间与链接。
3. **论文信息补全与开源项目数据**：自动通过 arXiv API 与 Semantic Scholar 补全作者列表、摘要与 PDF 链接；通过 GitHub API 同步 `DataArcTech/DataArc-SynData-Toolkit` 等开源项目的 Star 数。
4. **个人与「数创弧光 (DataArc)」最新新闻**：通过 Google News RSS / Bing News RSS（及可选 Tavily Search）+ `DataArcTech` GitHub 动态抓取「徐铖晋 / Chengjin Xu / 数创弧光 / DataArc」相关新闻，由大模型严格去重并筛选高价值动态，按主页英文学术风格写入 News 板块。

---

## 一、GitHub Repository Secrets 配置指南

进入仓库 `Settings` → `Secrets and variables` → `Actions` → `New repository secret`，添加以下密钥：

### 1. 飞书开放平台（必填，用于读取飞书邮箱）
在 [飞书开放平台](https://open.feishu.cn/) 创建「企业自建应用」，在 **权限管理** 中开通邮件读取权限（`mail:user_mailbox.message:readonly` / 获取邮件），并发布应用版本后，填入：
- `FEISHU_APP_ID`：应用凭证 `App ID`（如 `cli_xxxx`）
- `FEISHU_APP_SECRET`：应用凭证 `App Secret`
- `FEISHU_USER_MAILBOX_ID`：要监控的飞书邮箱地址（如 `xuchengjin@dataarctech.com`）
- `FEISHU_BASE_URL`（可选）：国内飞书默认 `https://open.feishu.cn`，海外 Lark 填 `https://open.larksuite.com`

### 2. 大模型 API（强烈推荐，二选一即可）
- **方案 A（OpenAI 兼容接口：OpenAI / DeepSeek / 通义千问 / SiliconFlow 等）**：
  - `LLM_API_KEY`：API Key
  - `LLM_BASE_URL`：如 `https://api.deepseek.com/v1` 或 `https://api.openai.com/v1`
  - `LLM_MODEL`：如 `deepseek-chat` 或 `gpt-4o-mini`
- **方案 B（Google Gemini 原生接口）**：
  - `GEMINI_API_KEY`：Gemini API Key
  - `GEMINI_MODEL`（可选）：默认 `gemini-2.5-flash`

### 3. 可选增强接口（按需配置）
- `SERPAPI_KEY`：Google Scholar 在云端 IP 偶发限流时，配置 SerpApi 可保证 100% 稳定读取 Google Scholar 全量数据。
- `TAVILY_API_KEY`：增强个人及「数创弧光」中文/英文新闻检索覆盖率。
- `SEMANTIC_SCHOLAR_API_KEY`：提升 Semantic Scholar API 限额。

> 另外，请确认仓库 `Settings` → `Actions` → `General` → **Workflow permissions** 中已勾选 **Allow GitHub Actions to create and approve pull requests**。

---

## 二、本地测试运行

```bash
cd chengjin_xu
python3 -m venv .venv
source .venv/bin/activate
pip install -r scripts/requirements.txt

cp .env.example .env
# 编辑 .env 填入你的密钥

# 仅预览变更（不修改任何文件）
python -m scripts.daily_update.main --dry-run

# 正式运行并更新 index.html
python -m scripts.daily_update.main

# 运行单元测试
python -m unittest discover -s scripts/tests -v
```
