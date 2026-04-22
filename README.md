# 律小助 Demo 配置与使用说明

本文档用于说明如何配置并运行基于**场景知识库 + 腾讯混元 OpenAI 兼容接口**的“律小助”法律咨询 Demo。

---

## 1. 项目文件说明

建议将以下两个文件放在同一目录下：

- `lxz.py`：主程序，启动本地网页服务
- `lvxiaozhu_kb.json`：法律场景知识库文件

如果目录结构如下，则可以直接运行：

```text
lxz/
├── lxz.py
└── lvxiaozhu_kb.json
```

---

## 2. 运行环境要求

建议环境：

- Python 3.10 及以上
- WSL / Linux / macOS / Windows 均可
- 已安装 `pip`

---

## 3. 安装依赖

在项目目录下执行：

```bash
pip install openai
```

如果你使用的是 Conda 环境，也可以先激活环境后再安装：

```bash
conda activate 你的环境名
pip install openai
```

---

## 4. 配置腾讯混元 OpenAI 兼容接口

本项目使用腾讯混元提供的 **OpenAI 兼容接口**，因此需要配置以下环境变量：

- `HUNYUAN_API_KEY`
- `HUNYUAN_BASE_URL`
- `HUNYUAN_MODEL`

### 4.1 Linux / WSL 临时配置方法

在终端中执行：

```bash
export HUNYUAN_API_KEY="你的混元APIKey"
export HUNYUAN_BASE_URL="https://api.hunyuan.cloud.tencent.com/v1"
export HUNYUAN_MODEL="hunyuan-turbos-latest"
```

### 4.2 检查环境变量是否配置成功

执行：

```bash
python - <<'PY'
import os
print("HUNYUAN_API_KEY exists:", bool(os.getenv("HUNYUAN_API_KEY")))
print("HUNYUAN_BASE_URL:", os.getenv("HUNYUAN_BASE_URL"))
print("HUNYUAN_MODEL:", os.getenv("HUNYUAN_MODEL"))
PY
```

如果输出中：

- `HUNYUAN_API_KEY exists: True`
- base_url 和 model 正常显示

说明配置成功。

### 4.3 写入 `~/.bashrc` 实现长期生效

如果希望以后每次打开 WSL 都自动生效，可执行：

```bash
echo 'export HUNYUAN_API_KEY="你的混元APIKey"' >> ~/.bashrc
echo 'export HUNYUAN_BASE_URL="https://api.hunyuan.cloud.tencent.com/v1"' >> ~/.bashrc
echo 'export HUNYUAN_MODEL="hunyuan-turbos-latest"' >> ~/.bashrc
source ~/.bashrc
```

---

## 5. 运行程序

在项目目录下执行：

```bash
python lxz.py
```

正常情况下，终端会显示：

```text
律小助 Demo 已启动：http://127.0.0.1:8000
按 Ctrl+C 可停止服务。
```

---

## 6. 如果 8000 端口被占用

如果运行时报错 `Address already in use`，说明 8000 端口已被占用。

### 方法一：换端口运行

```bash
PORT=8010 python lxz.py
```

### 方法二：查找并关闭占用进程

查看端口占用：

```bash
lsof -i :8000
```

或：

```bash
ss -ltnp | grep 8000
```

找到进程号后结束进程：

```bash
kill -9 进程号
```

---

## 7. 在 WSL 中打开浏览器

如果你在 WSL 中运行程序，可以直接调用 Windows 浏览器打开页面：

### 默认浏览器打开

```bash
explorer.exe http://127.0.0.1:8000
```

如果你换了端口，例如 8010：

```bash
explorer.exe http://127.0.0.1:8010
```

---

## 8. 页面使用方法

打开网页后，在输入框中输入你想咨询的问题，例如：

- 我退租后房东不退押金怎么办？
- 我兼职发传单干完不给钱合法么？
- 网购买到假货商家不退款怎么办？
- 公司让我先试岗一个月再签合同合理吗？
- 别人偷拍我视频发群里，我可以怎么办？

点击“开始分析”后，系统会完成以下流程：

1. 根据问题内容匹配最相关的法律场景  
2. 从知识库中提取分析重点、证据建议与风险提示  
3. 将用户问题与场景信息一起发送给腾讯混元兼容接口  
4. 返回结构化结果，包括：
   - 法律依据
   - 建议

---

## 9. 系统工作原理简介

本 Demo 采用“**场景知识库 + 大模型生成**”的工作方式，而不是单纯关键词匹配。

具体流程如下：

```text
用户输入问题
→ 场景知识库匹配
→ 提取场景规则与证据要点
→ 拼接 Prompt
→ 调用腾讯混元 OpenAI 兼容接口
→ 输出“法律依据”与“建议”
```

### 输出特点

系统强制要求模型输出以下两部分：

#### 一、法律依据
用于说明该问题一般涉及的法律关系、争议焦点、权利义务以及判断逻辑。

#### 二、建议
用于给出用户下一步可执行的措施，例如证据保留、沟通协商、投诉渠道和进一步求助方式。

---

## 10. 常见问题排查

### 10.1 页面能打开，但提交问题后没有结果

优先检查：

- `HUNYUAN_API_KEY` 是否配置成功
- `HUNYUAN_BASE_URL` 是否为 `https://api.hunyuan.cloud.tencent.com/v1`
- `HUNYUAN_MODEL` 是否正确
- 终端是否有报错信息

### 10.2 报 `未检测到 HUNYUAN_API_KEY 环境变量`

说明当前终端没有读取到 API Key。请重新执行：

```bash
export HUNYUAN_API_KEY="你的混元APIKey"
```

然后重新运行程序。

### 10.3 模型调用失败

可能原因包括：

- API Key 不正确
- 模型名写错
- 混元服务未开通
- 网络连接异常
- 账户额度或权限问题

建议先在终端中查看完整报错信息。

### 10.4 页面加载较慢

如果页面加载较慢，通常是模型接口响应较慢，而不是网页本身的问题。可优先：

- 使用较快模型
- 避免开启不必要的增强功能
- 保持 `enable_enhancement=false`

---

## 11. 录制 Demo 视频建议

建议录制 3—5 分钟的演示视频，结构如下：

### 第一部分：项目介绍
简单说明“律小助”是面向大学生与青年职场人的校园生活法律咨询智能体。

### 第二部分：页面演示
依次输入 2—3 个典型案例，例如：

- 房东不退押金
- 兼职不给钱
- 偷拍视频发群里

重点展示输出中的：

- 法律依据
- 建议

### 第三部分：总结
强调项目特点：

- 聚焦高频法律场景
- 采用场景知识库 + 大模型生成
- 输出结构清晰，适合普通用户理解
- 可继续扩展为正式法律 AI 应用

---

## 12. 停止服务

在运行终端中按：

```bash
Ctrl + C
```

即可关闭本地服务。

---

## 13. 备注

本系统用于比赛原型展示与法律信息辅助，不构成正式法律意见。实际个案中，如涉及重大财产损失、人身伤害、刑事风险或已进入诉讼仲裁程序，应及时咨询专业律师或相关机构。
