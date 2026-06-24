# Reddit 工具网站选题研究器

这个项目用于从近期 Reddit 帖子中发现有共鸣度的用户痛点，并调用大模型直接生成选题研究报告。它不再把 Prompt 文件作为最终目标，而是输出可行动的工具网站选题、证据链接、需求强度判断、MVP 建议和验证动作。

## 工作流程

1. 使用 Reddit OAuth API 搜索近期帖子。
2. 按搜索词和 subreddit 批量采集需求、抱怨、自动化、软件寻找类帖子。
3. 过滤空正文和过旧内容。
4. 基于点赞、评论、近期性和痛点关键词进行启发式打分。
5. 聚合重复出现的话题，提取有规律的候选方向。
6. 调用 OpenAI 模型生成中文 Markdown 研究报告。
7. 同时保存证据 JSON，便于复查每个结论的数据来源。

## 安装

```bash
python -m pip install -r requirements.txt
```

## 必需配置

脚本需要真实 Reddit 数据和大模型分析，因此必须配置 Reddit OAuth 凭据和大模型 API Key。

### 获取 Reddit Client ID / Secret

1. 登录 Reddit。
2. 打开 `https://www.reddit.com/prefs/apps`。
3. 点击 `are you a developer? create an app...`。
4. 选择 `script` 类型；这个项目是在你自己的电脑上运行，适合脚本应用。
5. 填写名称和描述；`redirect uri` 如果必填，可填 `http://localhost:8080`。
6. 创建后，应用名称下方的一串短字符串是 `REDDIT_CLIENT_ID`。
7. 页面里的 `secret` 是 `REDDIT_CLIENT_SECRET`。

Reddit OAuth 文档说明，应用需要 application id 和 secret；`script` 类型运行在你控制的电脑或服务器上，可以保留 secret。应用无用户上下文访问时可使用 `client_credentials`，请求 token 时 client id 是 HTTP Basic Auth 的用户名，client secret 是密码。

### 配置环境变量

```powershell
$env:REDDIT_CLIENT_ID="your_reddit_client_id"
$env:REDDIT_CLIENT_SECRET="your_reddit_client_secret"
$env:LMUAI_API_KEY="your_lmuai_api_key"
$env:LLM_BASE_URL="https://api.lmuai.com/v1"
$env:LLM_MODEL="gpt-4o-mini"
```

也可以复制 `.env.example` 为 `.env` 后填写。`.env` 已被 `.gitignore` 忽略，不应提交到仓库。

灵眸 AI 文档说明，OpenAI 协议地址必须带 `/v1`，即 `https://api.lmuai.com/v1`；API Key 是后台生成的 `sk-` 开头密钥。

默认通过本地代理访问：

```text
http://127.0.0.1:7892
```

如果你的代理端口不同，运行时传入：

```bash
python reddit_spider.py --proxy http://127.0.0.1:7890
```

## 运行

生成最近 30 天的选题研究报告：

```bash
python reddit_spider.py
```

调整近期窗口和采集规模：

```bash
python reddit_spider.py --days 14 --per-query-limit 80 --max-topics 8
```

只采集和打分，不调用大模型：

```bash
python reddit_spider.py --skip-llm
```

自定义搜索词和 subreddit：

```bash
python reddit_spider.py --queries "\"looking for a tool\",\"wish there was a way\"" --subreddits "SaaS,smallbusiness,freelance"
```

## 输出文件

- `reddit_topic_research_report.md`：最终中文研究报告。
- `reddit_research_evidence.json`：原始证据、候选话题、帖子分数和链接。

报告中的结论必须能回溯到证据 JSON。点赞数、评论数和脚本分数只是优先级信号，不等于真实付费意愿。

## 验证

```bash
python -m py_compile reddit_spider.py
python -m pytest
```

单元测试是离线的，不依赖 Reddit 或 OpenAI。
