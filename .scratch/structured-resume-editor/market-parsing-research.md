# 简历上传后自动填表：公开产品实现资料

研究日期：2026-10-30。仅核对厂商官方文档；不据此推断未公开的招聘平台内部架构。本次不修改产品代码或需求 spec。

## 可确认的产品能力

| 产品 | 官方公开能力 | 对本项目的含义 |
| --- | --- | --- |
| Textkernel Resume Parser | 返回联系人、求职目标、工作/教育经历、技能等结构化 JSON；对学校、学位、职位、技能、电话等进行归一化。 | “抽出文字”“字段归属”“映射标准选项”是不同工作。 |
| Textkernel LLM Parser | 在既有技术上增加可选 LLM 解析；异常时可回退普通解析，官方也明确承认可能生成错误内容。 | 并非所有成熟简历解析都必须使用 LLM；引入 LLM 仍需校验和回退。 |
| Affinda Extract | 字段包含 raw、parsed、原文页码/坐标、整体置信度、分类置信度和文字提取置信度；另有人工验证状态和验证界面。 | OCR 认对了文字，不等于分对了字段。需要可追溯的填充值与用户核对。 |
| Google Document AI | Custom Extractor 同时提供传统非生成式模型和基于基础模型的抽取；生成式路线可先定义字段 schema，再用零样本/少样本或微调。 | 可以围绕现有表单的数据结构抽取，不必依赖固定“姓名：”格式。 |
| 腾讯云通用文字识别 Agent | 区分全文识别、分类、总结及信息提取；信息提取支持自定义 schema、多层字段和返回坐标。 | OCR 与面向指定字段的信息抽取，在产品接口层面也明确区分。 |

以上表格来源分别为：[Textkernel 技术规格](https://developers.textkernel.nl/tx-platform/v10/resume-parser/overview/specs/)、[Textkernel LLM Parser](https://developers.textkernel.nl/tx-platform/v10/resume-parser/overview/llm-parser/)、[Affinda 元数据](https://docs.affinda.com/reference/metadata)、[Affinda 验证界面](https://docs.affinda.com/reference/embedded)、[Google Custom Extractor](https://docs.cloud.google.com/document-ai/docs/ce-with-genai?hl=en)、[腾讯云 RecognizeAgent](https://cloud.tencent.com/document/product/866/131191)。

## 可以从这些能力综合出的处理流程

以下是根据上述公开接口组合出的工程概括，不是对所有厂商内部实现的声明：

1. **读取文件与文字/版面**：对可直接提取的文档读取内容；图片或扫描页需要文字识别。保留阅读顺序、页码和坐标，有助于把日期、单位、职位归到正确经历条目。Textkernel 的文档转换和 OCR 能力见其 [Job Parser 概述中的 OCR 说明](https://developer.textkernel.com/tx-platform/v10/job-parser/overview/)，该来源说明的是同平台文档解析能力，不能直接用来保证某一简历配置默认启用了 OCR。
2. **结构化信息抽取**：识别姓名、联系方式、学校、专业以及每段经历的单位/职位/起止时间等，输出与目标表单一致的对象和列表。这里可能采用传统专用模型、规则、大模型或组合，公开产品并存多种路线。[Textkernel 字段与解析选项](https://developers.textkernel.nl/tx-platform/v10/resume-parser/api/)、[Google 模型路线](https://docs.cloud.google.com/document-ai/docs/ce-with-genai?hl=en)。
3. **归一化与选项映射**：将提取结果映射到系统标准学校/学位/岗位/技能等词表，同时保留原始值。字段“是什么”与系统“选哪一个选项”应分别处理。[Textkernel 技术规格](https://developers.textkernel.nl/tx-platform/v10/resume-parser/overview/specs/)、[Affinda raw/parsed 字段](https://docs.affinda.com/reference/metadata)。
4. **校验并展示给用户确认**：检查类型、格式和字段之间的关系，展示来源，区分 OCR 不确定和分类不确定。不能用模型自报概率冒充经过验证的置信度。人工确认是可直接核实的商业产品功能；“低于某阈值才人工审核”则应由应用自行设计，以上来源没有证明所有产品统一采用某个阈值。[Affinda 元数据](https://docs.affinda.com/reference/metadata)、[Affinda 验证界面流程](https://docs.affinda.com/reference/embedded)。

## 针对本项目的建议（工程判断，非外部事实）

- 保留现有 OCR，把 OCR 文字和必要的版面信息交给结构化抽取模块，再由确定性校验和词表映射生成表单值。
- 联系方式等明确格式可由规则识别和校验；经历分组、无标签姓名与自然描述更适合语义抽取。不要把“简历文本里出现某城市”直接等同“意向城市”。
- 大模型输出应受固定 schema 约束，每个填充值保留原文证据；缺失、不确定或冲突内容留待核对，不编造事实。
- 前端继续允许用户修改；求职期望按已约定的区块“完成”动作持久化，同步前不直接改写推荐条件。
- 若接专业简历解析服务，可直接适配其结构化返回；若复用已有本地模型，则需要自行补齐 schema、证据核对、字段归一化、失败回退和真实简历评测。

## 证据边界

- 没有证据表明所有同类功能都使用大模型；也不能把普通 OCR、传统信息抽取和生成式抽取混为一种能力。
- 本次未取得 BOSS 直聘、猎聘等具体招聘平台针对该功能的内部技术资料，不对其实现下结论。
- 厂商公布的能力不能直接证明在中文、双栏、扫描简历上的实际效果；本次不引用营销准确率、价格或未验证的性能比较。
- 上述厂商接口含义与功能来自公开文档；针对本仓库推荐的模块组合属于工程推断，尚未执行接入或更改运行服务。
