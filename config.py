"""PaperLook 配置：抓取范围、关键词、阈值、邮件推送。

所有可调参数集中在此，fetch_papers.py / brief.py / mailer.py 从这里读。
"""

import os

# ── arXiv API ────────────────────────────────────────────────
ARXIV_API_URL = "https://export.arxiv.org/api/query"
REQUEST_INTERVAL = 3.5  # arXiv 要求相邻请求间隔 >= 3 秒

# 分类白名单：论文至少命中其一才保留
# cs.CL 是 LLM 推理论文的主阵地之一，原先漏掉会丢掉纯 cs.CL 的 serving 工作
CATEGORIES = {
    "cs.DC",  # 分布式 / 并行 / 集群
    "cs.LG",  # 机器学习
    "cs.AI",  # 人工智能
    "cs.CL",  # 计算语言学
    "cs.PF",  # 性能
    "cs.AR",  # 硬件架构
    "cs.NE",  # 神经与进化计算
    "cs.SE",  # 软件工程（serving 系统）
}

# ── 检索查询组 ───────────────────────────────────────────────
# 每组一次独立查询，分组是为了避免单条 query 过长被 arXiv 截断。
# ti: 只搜标题，精准但召回窄。
SEARCH_GROUPS = [
    {
        "label": "推理服务系统",
        "query": "ti:(LLM AND (serving OR inference OR deployment)) OR ti:(model serving) OR ti:(inference system)",
    },
    {
        "label": "投机解码",
        "query": "ti:(speculative decoding) OR ti:(multi-token prediction) OR ti:(draft model)",
    },
    {
        "label": "KV Cache 优化",
        "query": "ti:(KV cache) OR ti:(key-value cache) OR ti:(attention cache) OR ti:(prefix caching)",
    },
    {
        "label": "量化与压缩",
        "query": "ti:(quantization AND (LLM OR model OR weight)) OR ti:(model compression) OR ti:(weight pruning) OR ti:(structured pruning)",
    },
    {
        "label": "高效注意力",
        "query": "ti:(efficient attention) OR ti:(linear attention) OR ti:(sparse attention) OR ti:(FlashAttention)",
    },
    {
        "label": "MoE 推理",
        "query": "ti:(mixture of experts AND inference) OR ti:(MoE AND (routing OR inference))",
    },
    {
        "label": "边缘与端侧部署",
        "query": "ti:(edge inference) OR ti:(on-device inference) OR ti:(mobile inference) OR ti:(tinyML)",
    },
    {
        "label": "推理框架与编译优化",
        "query": "ti:(vLLM) OR ti:(SGLang) OR ti:(TensorRT) OR ti:(ONNX runtime) OR ti:(kernel fusion) OR ti:(operator fusion)",
    },
    {
        "label": "长上下文与批处理",
        "query": "ti:(continuous batching) OR ti:(long context AND (LLM OR transformer)) OR ti:(paged attention)",
    },
    {
        "label": "蒸馏与小型化",
        "query": "ti:(knowledge distillation AND (LLM OR transformer)) OR ti:(model distillation) OR ti:(small language model)",
    },
]

# 分类全量补充抓取：ti: 查询漏掉「标题不含关键词但正文是推理系统」的论文。
# 只对低产分类做，因为单次 max_results 覆盖不了 cs.LG/cs.CL 那种日产几百篇的分类，
# 抓过去只是拿到随机一小片 + 大量噪声。
CATEGORY_SWEEP = ["cs.DC", "cs.AR", "cs.PF"]

# ── 关键词 ───────────────────────────────────────────────────
# 用途已降级：只用来算 prefilter_score 做排序/兜底，不再决定收录。
# 权威相关性判断由 agent 在第 2 步给出（见 .claude/commands/paper-brief.md）。
RELEVANT_KEYWORDS = [
    "inference", "serving", "deployment", "decoding", "throughput",
    "latency", "acceleration", "optimization", "speedup", "efficiency",
    "kv cache", "key-value cache", "attention", "prefill", "paged attention",
    "prefix caching", "kv reuse", "sparse attention", "flashattention",
    "quantization", "quantize", "quantized", "pruning", "sparsity",
    "compression", "low-bit", "int4", "int8", "fp4", "fp8",
    "speculative decoding", "speculative", "draft model", "multi-token",
    "mixture of experts", "moe ", "expert routing", "expert selection",
    "edge ", "on-device", "mobile ", "embedded", "tinyml", "low-power",
    "kernel ", "operator ", "compiler", "fusion", "tensorrt", "sglang",
    "vllm", "onnx", "npu", "accelerator",
    "long context", "long-context", "continuous batching",
    "distillation", "distill", "small language model", "slm",
    "energy ", "power ", "watt",
]

# 负面词：命中则扣分，压低排序位次。注意不做硬性剔除——
# 实测「命中排除词且零相关词」的论文占比为 0，硬剔除等于没有收益却有误杀风险
# （如 protein / graph neural 也可能是正经的模型服务工作）。
EXCLUDE_KEYWORDS = [
    "cybersecurity", "security detection", "threat model", "backdoor",
    "privacy backdoor", "adversarial attack", "jailbreak", "content moderation",
    "clinical risk", "patient", "hospital", "ecg", "eeg", "mri", "ct scan",
    "colonoscopy", "pathology", "drug discovery", "protein", "molecular",
    "cancer", "tumor", "disease", "diagnosis", "surgery", "pharmac",
    "quantum computing", "quantum error", "qubit", "qpu", "superconducting",
    "chemical", "molecule", "weather", "climate", "atmospheric",
    "combinatorial optimization", "constraint solver", "graph neural",
    "causal inference", "fairness", "bias mitigation", "subgroup fairness",
    "time series forecasting", "trajectory prediction", "demand sensing",
    "islamic", "sharia", "gender bias", "demographic bias", "prompt auditing",
    "system prompt audit",
    "stock prediction", "retail demand", "advertising bid",
    "mountain prominence", "sewer network", "pipe severity",
    "avian bone", "zooarchaeology", "radiomics", "tumour",
]

# ── 打分与收录 ───────────────────────────────────────────────
# 送给 agent 打分的上限：按 prefilter_score 排序取前 N，其余进「待审」表格不丢弃。
# 实测 prefilter_score < 5 的论文里没有一篇被 agent 判为高相关，所以按此排序截断是安全的。
MAX_PAPERS_TO_SCORE = 150

# agent 打分 >= 该值才完整展示；2..阈值-1 简要列出；0-1 进待审表
SCORE_THRESHOLD = 6

# seen.json 只保留最近这么多天的 id，避免无限膨胀
SEEN_RETENTION_DAYS = 90

# 日报分类：agent 必须从中选一个填 category
BRIEF_CATEGORIES = [
    "推理服务与调度",
    "投机解码",
    "KV Cache 优化",
    "量化与压缩",
    "高效注意力",
    "MoE 推理",
    "边缘部署",
    "编译与算子优化",
    "长上下文",
    "蒸馏与小型化",
    "其他",
]

# ── 邮件推送（可选，全部走环境变量，密码不落仓库）────────────
# PAPERLOOK_MAIL_TO    收件人，多个用逗号分隔
# PAPERLOOK_SMTP_USER  发件邮箱（Gmail 地址）
# PAPERLOOK_SMTP_PASS  Gmail「应用专用密码」，非账号密码
# 三者缺任一则跳过发信，只生成本地日报。
MAIL_TO = [
    a.strip() for a in os.environ.get("PAPERLOOK_MAIL_TO", "").split(",") if a.strip()
]
SMTP_HOST = os.environ.get("PAPERLOOK_SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("PAPERLOOK_SMTP_PORT", "465"))
SMTP_USER = os.environ.get("PAPERLOOK_SMTP_USER", "")
SMTP_PASS = os.environ.get("PAPERLOOK_SMTP_PASS", "")
