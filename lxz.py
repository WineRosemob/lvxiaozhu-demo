import os
import json
import html
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
KB_PATH = BASE_DIR / "lvxiaozhu_kb.json"

with open(KB_PATH, "r", encoding="utf-8") as f:
    KB = json.load(f)

# =========================
# 混元 OpenAI 兼容接口配置
# =========================
HUNYUAN_API_KEY = os.getenv("HUNYUAN_API_KEY")
HUNYUAN_BASE_URL = os.getenv("HUNYUAN_BASE_URL", "https://api.hunyuan.cloud.tencent.com/v1")
HUNYUAN_MODEL = os.getenv("HUNYUAN_MODEL", "hunyuan-turbos-latest")

client = OpenAI(
    api_key=HUNYUAN_API_KEY,
    base_url=HUNYUAN_BASE_URL
)

# 场景匹配阈值：低于该值时，视为“未可靠匹配到场景”，直接走通用分析
SCENE_THRESHOLD = 4.0

# =========================
# 文本匹配
# =========================
def tokenize(text: str):
    text = text.lower()
    separators = "，。！？；：,.!?;:/\\()[]{}+-_=~`'\"“”‘’<>|@#%^&* \n\r\t"
    for ch in separators:
        text = text.replace(ch, " ")
    words = [w for w in text.split(" ") if w]

    chinese = "".join(ch for ch in text if "\u4e00" <= ch <= "\u9fff")
    grams = []
    for n in (2, 3, 4):
        if len(chinese) >= n:
            grams.extend([chinese[i:i+n] for i in range(len(chinese) - n + 1)])
    return set(words + grams)


def score_query(query: str, item: dict):
    q_tokens = tokenize(query)

    keyword_tokens = set()
    for kw in item.get("keywords", []):
        keyword_tokens |= tokenize(kw)

    title_tokens = tokenize(item.get("title", ""))
    category_tokens = tokenize(item.get("category", ""))
    scene_tokens = tokenize(item.get("scene_description", ""))

    rich_text = (
        item.get("scene_description", "")
        + "".join(item.get("analysis_focus", []))
        + "".join(item.get("basis_points", []))
        + "".join(item.get("advice_points", []))
        + "".join(item.get("evidence", []))
        + item.get("risk_warning", "")
    )
    rich_tokens = tokenize(rich_text)

    score = 0.0
    score += len(q_tokens & keyword_tokens) * 3.0
    score += len(q_tokens & title_tokens) * 2.5
    score += len(q_tokens & category_tokens) * 2.0
    score += len(q_tokens & scene_tokens) * 1.5
    score += len(q_tokens & rich_tokens) * 0.3

    for kw in item.get("keywords", []):
        if kw in query:
            score += 2.0

    if item.get("category", "") and item["category"] in query:
        score += 1.5
    if item.get("title", "") and item["title"] in query:
        score += 1.5

    return score


def retrieve(query: str, topk: int = 3):
    scored = []
    for item in KB:
        s = score_query(query, item)
        scored.append((s, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:topk]

# =========================
# Prompt 构造
# =========================
def build_prompt(user_query: str, scene_item: dict):
    analysis_focus = "\n".join(f"- {x}" for x in scene_item.get("analysis_focus", []))
    basis_points = "\n".join(f"- {x}" for x in scene_item.get("basis_points", []))
    advice_points = "\n".join(f"- {x}" for x in scene_item.get("advice_points", []))
    evidence_points = "\n".join(f"- {x}" for x in scene_item.get("evidence", []))
    model_rules = "\n".join(f"- {x}" for x in scene_item.get("model_rules", []))

    prompt = f"""
你是一名“法律信息辅助智能体”，不是执业律师。
请基于用户问题和场景知识，输出谨慎、通俗、结构清晰的分析。

必须严格遵守以下要求：
1. 只能输出两个一级部分：
一、法律依据
二、建议

2. “法律依据”部分：
- 说明该事件一般涉及的法律关系、争议焦点、权利义务和判断逻辑
- 不要编造具体法条编号
- 不要使用“100%胜诉”“一定违法”“绝对可以”等绝对化表述

3. “建议”部分：
- 给出务实可执行的步骤
- 优先强调证据保留、沟通协商、平台投诉、必要时寻求专业帮助
- 尽量结合用户事件具体情况
- 语言通俗，适合普通大学生或青年职场人理解

4. 最后一句请附加：
“本回答仅供法律信息参考，不构成正式法律意见。”

【用户问题】
{user_query}

【匹配场景】
标题：{scene_item.get("title", "")}
类别：{scene_item.get("category", "")}
场景说明：{scene_item.get("scene_description", "")}

【分析重点】
{analysis_focus}

【可参考的判断要点】
{basis_points}

【建议方向】
{advice_points}

【建议保留的证据】
{evidence_points}

【风险提醒】
{scene_item.get("risk_warning", "")}

【生成规则】
{model_rules}
""".strip()

    return prompt


def build_general_prompt(user_query: str):
    prompt = f"""
你是一名“法律信息辅助智能体”，不是执业律师。
当前系统未能在本地场景知识库中准确匹配到用户问题所属场景，因此请直接基于用户输入进行一般性法律信息分析。

必须严格遵守以下要求：
1. 只能输出两个一级部分：
一、法律依据
二、建议

2. “法律依据”部分：
- 根据用户描述，分析该事件可能涉及的一般法律关系、争议焦点、权利义务和风险点
- 不要编造具体法条编号
- 不要使用“100%胜诉”“一定违法”“绝对可以”等绝对化表述
- 如果用户提供的信息不足，请明确说明哪些事实还需要补充

3. “建议”部分：
- 给出务实可执行的步骤
- 优先强调证据保留、沟通协商、平台投诉、行政投诉、必要时寻求专业帮助
- 若案件复杂、争议较大或存在诈骗、人身伤害、刑事风险等情形，应明确建议尽快咨询专业律师或相关部门

4. 最后一句请附加：
“本回答仅供法律信息参考，不构成正式法律意见。”

【用户问题】
{user_query}
""".strip()

    return prompt

# =========================
# 调用混元 OpenAI 兼容接口
# =========================
def call_hunyuan(prompt: str):
    if not HUNYUAN_API_KEY:
        return None, "未检测到 HUNYUAN_API_KEY 环境变量。"

    try:
        response = client.chat.completions.create(
            model=HUNYUAN_MODEL,
            messages=[
                {"role": "system", "content": "你是谨慎、专业、通俗的法律信息辅助智能体。"},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            top_p=1.0,
            stream=False,
            extra_body={
                "enable_enhancement": False
            }
        )

        text = response.choices[0].message.content.strip()
        return text, None

    except Exception as e:
        return None, str(e)

# =========================
# 输出拆分
# =========================
def split_answer(text: str):
    legal_basis = ""
    advice = ""

    if "一、法律依据" in text and "二、建议" in text:
        left, right = text.split("二、建议", 1)
        legal_basis = left.replace("一、法律依据", "").strip()
        advice = right.strip()
    else:
        legal_basis = text.strip()
        advice = "请结合具体证据情况进一步判断，并在必要时咨询专业律师。本回答仅供法律信息参考，不构成正式法律意见。"

    return legal_basis, advice

# =========================
# 主逻辑
# =========================
def answer_query(query: str):
    hits = retrieve(query, topk=3)

    # 情况1：知识库没有返回任何候选，直接走通用分析
    if not hits:
        prompt = build_general_prompt(query)
        model_text, error = call_hunyuan(prompt)

        if error:
            return {
                "matched_title": "未明确匹配（通用分析失败）",
                "matched_category": "其他",
                "legal_basis": "暂时未能在本地场景知识库中识别你的问题类型，且通用模型分析调用失败。",
                "advice": "建议你补充更具体的事实，例如时间、金额、是否签约、是否有聊天记录等；若问题涉及诈骗、人身伤害、重大财产损失或刑事风险，请尽快咨询专业律师或相关部门。"
                          f"\\n\\n【混元兼容接口调用失败】{error}",
                "related": [],
            }

        legal_basis, advice = split_answer(model_text)
        return {
            "matched_title": "未明确匹配（通用分析）",
            "matched_category": "其他",
            "legal_basis": legal_basis,
            "advice": advice,
            "related": [],
        }

    best_score, best_item = hits[0]

    # 情况2：存在候选，但匹配分过低，视为弱匹配，走通用分析
    if best_score < SCENE_THRESHOLD:
        prompt = build_general_prompt(query)
        model_text, error = call_hunyuan(prompt)

        if error:
            return {
                "matched_title": "未明确匹配（通用分析失败）",
                "matched_category": "其他",
                "legal_basis": "暂时未能在本地场景知识库中准确识别你的问题类型，且通用模型分析调用失败。",
                "advice": "建议你补充更具体的事实，例如时间、金额、是否签约、是否有聊天记录等；若问题涉及诈骗、人身伤害、重大财产损失或刑事风险，请尽快咨询专业律师或相关部门。"
                          f"\\n\\n【混元兼容接口调用失败】{error}",
                "related": [item.get("title", "") for s, item in hits[1:] if s > 0],
            }

        legal_basis, advice = split_answer(model_text)
        return {
            "matched_title": "未明确匹配（通用分析）",
            "matched_category": "其他",
            "legal_basis": legal_basis,
            "advice": advice,
            "related": [item.get("title", "") for s, item in hits[1:] if s > 0],
        }

    # 情况3：场景匹配成功，走场景增强分析
    prompt = build_prompt(query, best_item)
    model_text, error = call_hunyuan(prompt)

    if error:
        fallback_basis = (
            f"系统已将你的问题匹配为“{best_item.get('title', '未知场景')}”场景。"
            f"该类问题通常涉及：{best_item.get('scene_description', '相关法律关系判断')}"
        )
        fallback_advice = "；".join(best_item.get("advice_points", []))
        if fallback_advice:
            fallback_advice += "。"
        fallback_advice += f" {best_item.get('risk_warning', '')} 本回答仅供法律信息参考，不构成正式法律意见。"

        return {
            "matched_title": best_item.get("title", "未知场景"),
            "matched_category": best_item.get("category", "其他"),
            "legal_basis": fallback_basis,
            "advice": fallback_advice + f"\\n\\n【混元兼容接口调用失败】{error}",
            "related": [item.get("title", "") for s, item in hits[1:] if s > 0],
        }

    legal_basis, advice = split_answer(model_text)

    return {
        "matched_title": best_item.get("title", "未知场景"),
        "matched_category": best_item.get("category", "其他"),
        "legal_basis": legal_basis,
        "advice": advice,
        "related": [item.get("title", "") for s, item in hits[1:] if s > 0],
    }

HTML_TEMPLATE = """
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>律小助 Demo（知识库 + 混元兼容接口）</title>
<style>
body {{
  font-family: "Microsoft YaHei", "PingFang SC", Arial, sans-serif;
  background: #f0f2f5;
  margin: 0;
  padding: 0;
  color: #333;
  line-height: 1.6;
}}
.header {{
  background: linear-gradient(135deg, #4a90e2, #50b0f7);
  color: white;
  padding: 40px 30px;
  text-align: center;
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.1);
}}
.header h1 {{
  margin: 0 0 10px 0;
  font-size: 38px;
  font-weight: 600;
}}
.header p {{
  margin: 0;
  font-size: 18px;
  opacity: 0.9;
}}
.container {{
  max-width: 1000px;
  margin: 30px auto;
  padding: 0 25px;
}}
.card {{
  background: white;
  border-radius: 18px;
  padding: 30px;
  box-shadow: 0 8px 30px rgba(0, 0, 0, 0.08);
  margin-bottom: 25px;
  transition: transform 0.3s ease, box-shadow 0.3s ease;
}}
.card:hover {{
  transform: translateY(-3px);
  box-shadow: 0 12px 35px rgba(0, 0, 0, 0.12);
}}
.input-section .block-title {{
  font-size: 24px;
  margin-bottom: 20px;
  color: #333;
  font-weight: 600;
}}
textarea {{
  width: 100%;
  min-height: 150px;
  font-size: 17px;
  padding: 18px;
  border-radius: 12px;
  border: 1px solid #dcdfe6;
  box-sizing: border-box;
  resize: vertical;
  transition: border-color 0.3s ease, box-shadow 0.3s ease;
}}
textarea:focus {{
  border-color: #4a90e2;
  box-shadow: 0 0 0 3px rgba(74, 144, 226, 0.2);
  outline: none;
}}
button {{
  margin-top: 20px;
  background: #4a90e2;
  color: white;
  border: none;
  border-radius: 10px;
  padding: 14px 25px;
  font-size: 18px;
  cursor: pointer;
  transition: background 0.3s ease, transform 0.2s ease;
  width: auto;
  display: block;
  margin-left: auto;
  margin-right: auto;
}}
button:hover {{
  background: #357ABD;
  transform: translateY(-1px);
}}
button:active {{
  transform: translateY(1px);
}}
.example {{
  background: #f7fafd;
  border: 1px dashed #dbe3eb;
  padding: 15px 20px;
  border-radius: 12px;
  margin-top: 25px;
  font-size: 15px;
  color: #606266;
  line-height: 1.8;
}}
.example strong {{
  color: #4a90e2;
}}
.example ul {{
  list-style: none;
  padding: 0;
  margin: 10px 0 0 0;
}}
.example li {{
  margin-bottom: 8px;
  cursor: pointer;
  transition: color 0.2s ease;
}}
.example li:hover {{
  color: #357ABD;
}}
.result-block .block-title {{
  font-size: 24px;
  margin-bottom: 20px;
  color: #333;
  font-weight: 600;
  border-bottom: 2px solid #eef0f3;
  padding-bottom: 15px;
}}
.section-title {{
  margin-top: 30px;
  margin-bottom: 12px;
  font-size: 20px;
  font-weight: 700;
  color: #4a90e2;
  position: relative;
  padding-left: 15px;
}}
.section-title::before {{
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 6px;
  height: 6px;
  background: #4a90e2;
  border-radius: 50%;
}}
pre {{
  white-space: pre-wrap;
  word-wrap: break-word;
  font-family: inherit;
  line-height: 1.8;
  background: #f9fafb;
  padding: 15px;
  border-radius: 10px;
  border: 1px solid #eee;
  font-size: 16px;
  color: #555;
}}
.tag {{
  display: inline-block;
  background: #e6f7ff;
  color: #1890ff;
  padding: 7px 14px;
  border-radius: 20px;
  margin: 8px 8px 0 0;
  font-size: 15px;
  border: 1px solid #91d5ff;
}}
.tag.no-related {{
  background: #f0f0f0;
  color: #888;
  border: 1px solid #ccc;
}}
.footer {{
  font-size: 14px;
  color: #888;
  text-align: center;
  padding: 20px;
  background: #eef0f3;
  border-radius: 18px;
  box-shadow: none;
}}
@media (max-width: 768px) {{
  .header {{
    padding: 30px 20px;
  }}
  .header h1 {{
    font-size: 32px;
  }}
  .header p {{
    font-size: 16px;
  }}
  .container {{
    margin: 20px auto;
    padding: 0 15px;
  }}
  .card {{
    padding: 20px;
  }}
  .input-section .block-title, .result-block .block-title {{
    font-size: 20px;
  }}
  .section-title {{
    font-size: 18px;
  }}
  textarea, button {{
    font-size: 15px;
  }}
  .example {{
    font-size: 14px;
  }}
}}
</style>
</head>
<body>
<div class="header">
  <h1>律小助 Demo</h1>
  <p>面向大学生与青年职场群体的校园生活法律咨询智能体</p>
  <p>（场景知识库 + 混元 OpenAI 兼容接口）</p>
</div>

<div class="container">
  <div class="card input-section">
    <div class="block-title">输入你的问题</div>
    <form method="post" action="/">
      <textarea id="query-textarea" name="query" placeholder="例如：我退租以后房东说卫生没打扫干净，不退押金，怎么办？">{query}</textarea>
      <br>
      <button type="submit">开始分析</button>
    </form>
    <div class="example">
      <strong>推荐演示问题（点击可直接输入）：</strong>
      <ul id="example-questions">
        <li>我退租后房东不退押金怎么办？</li>
        <li>我兼职发传单干完不给钱合法么？</li>
        <li>网购买到假货商家不退款怎么办？</li>
        <li>公司让我先试岗一个月再签合同合理吗？</li>
        <li>别人偷拍我视频发群里，我可以怎么办？</li>
      </ul>
    </div>
  </div>

  {result_block}

  <div class="card footer">
    提示：本 Demo 采用“场景知识库 + 混元 OpenAI 兼容接口”的方式生成结果，仅供比赛原型演示和法律信息参考，不构成正式法律意见。
  </div>
</div>

<script>
document.addEventListener('DOMContentLoaded', function() {{
    const exampleQuestions = document.getElementById('example-questions');
    const queryTextarea = document.getElementById('query-textarea');

    if (exampleQuestions && queryTextarea) {{
        exampleQuestions.addEventListener('click', function(event) {{
            if (event.target.tagName === 'LI') {{
                queryTextarea.value = event.target.textContent;
            }}
        }});
    }}
}});
</script>
</body>
</html>
"""

def render_result(data):
    if not data:
        return ""

    related_html_list = []
    if data.get("related"):
        for x in data["related"]:
            if x:
                related_html_list.append(f'<span class="tag">{html.escape(x)}</span>')
    related_html = "".join(related_html_list)

    return f"""
    <div class="card result-block">
      <div class="block-title">分析结果</div>

      <div class="section-title">匹配场景</div>
      <div>{html.escape(data.get('matched_title', '未知'))} / {html.escape(data.get('matched_category', '未知'))}</div>

      <div class="section-title">法律依据</div>
      <pre>{html.escape(data.get('legal_basis', ''))}</pre>

      <div class="section-title">建议</div>
      <pre>{html.escape(data.get('advice', ''))}</pre>

      <div class="section-title">相关场景参考</div>
      <div>{related_html if related_html else '<span class="tag no-related">无</span>'}</div>
    </div>
    """

class DemoHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.respond_page(query="", result=None)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode("utf-8")
            params = parse_qs(body)
            query = params.get("query", [""])[0].strip()

            print("收到用户问题：", query)

            result = answer_query(query) if query else None
            self.respond_page(query=query, result=result)

        except Exception as e:
            import traceback
            traceback.print_exc()

            error_result = {
                "matched_title": "服务端异常",
                "matched_category": "错误",
                "legal_basis": "服务端在处理请求时发生异常。",
                "advice": f"请回到终端查看 traceback。错误信息：{e}",
                "related": [],
            }
            self.respond_page(query="", result=error_result)

    def respond_page(self, query="", result=None):
        html_page = HTML_TEMPLATE.format(
            query=html.escape(query),
            result_block=render_result(result)
        )
        data = html_page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

if __name__ == "__main__":
    host = "127.0.0.1"
    port = int(os.getenv("PORT", "8000"))
    server = HTTPServer((host, port), DemoHandler)
    print(f"律小助 Demo 已启动：http://{host}:{port}")
    print("按 Ctrl+C 可停止服务。")
    server.serve_forever()