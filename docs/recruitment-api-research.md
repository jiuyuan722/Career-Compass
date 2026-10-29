# 招聘岗位 API 官方来源核查

核查日期：2026-10-27。目的：确认职途领航能否通过公开、官方支持的接口获得岗位 JD。本次未申请商务授权、未调用登录后的接口，也未实现接入。

## 结论

国内主流招聘平台中，本次未核实到 BOSS直聘、智联招聘、前程无忧、猎聘向普通第三方开发者提供可自助申请的通用岗位检索/详情 API。此结论是公开资料核查结果，不是证明平台不存在内部或商务合作接口；官网没有开发者入口，也不足以证明不存在 API。

已核实 Greenhouse 与 Lever 有官方公开岗位接口，但按企业招聘站提供已发布岗位，不是国内招聘平台的全站岗位库。技术上可读取，不代表取得任意商业再分发授权；正式导入前仍需核对使用条款、企业授权和展示范围。

## 国内平台

| 平台 | 官方来源 | 本次能够确认的范围 |
| --- | --- | --- |
| BOSS直聘 | [官网](https://www.zhipin.com/)；[职位入口](https://www.zhipin.com/zhaopin/) | 有面向用户的招聘网页；未核实到公开通用岗位 API 文档与自助申请流程。 |
| 智联招聘 | [官网](https://www.zhaopin.com/)；[职位入口](https://www.zhaopin.com/jobs/)；[校园招聘](https://xiaoyuan.zhaopin.com/) | 有职位搜索与校招服务；未核实到面向第三方的通用岗位检索 API。 |
| 前程无忧 | [官网](https://www.51job.com/)；[职位搜索](https://we.51job.com/pc/search)；[企业服务](https://ehire.51job.com/) | 有招聘搜索与企业招聘管理服务；未核实到公开通用岗位 API。搜索页面页脚写明“未经51Job同意，不得转载本网站之所有招聘信息及作品”。 |
| 猎聘 | [官网](https://www.liepin.com/)；[职位入口示例](https://www.liepin.com/city-bj/) | 有公开职位网页与企业招聘服务；未核实到公开通用岗位 API 文档与申请流程。 |

企业职位发布、简历同步、申请流转等 ATS 对接能力，不能据此认定可以查询平台全站职位。商务接洽时应要求官方确认接口范围，而不是仅确认“有 API”。

## 已核实的公开岗位接口

### Greenhouse Job Board API

- [官方文档](https://developers.greenhouse.io/job-board.html)的 Authentication 节明确说明：Job Board 数据公开，GET 端点无需认证；申请提交另有认证要求。
- 岗位列表：`GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true`。文档说明 `content=true` 可包含岗位描述。
- 岗位详情：`GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs/{job_id}`。
- 范围：指定企业 board 的已发布岗位，需要先知道对应的 `board_token`；不是跨平台、全市场搜索。

### Lever Postings API

- [官方仓库文档](https://github.com/lever/postings-api)；本次实际读取的[官方原文](https://raw.githubusercontent.com/lever/postings-api/master/README.md)。
- 文档说明 `published` 状态岗位可公开查看，其他状态不会通过该岗位 API 暴露。
- 岗位列表：`GET https://api.lever.co/v0/postings/{site}?mode=json`。
- 范围：按企业 `site` 获取岗位，可读取公开职位信息与描述；不是统一的国内招聘平台数据源。申请提交的 POST API 与公开岗位 GET 不同，文档要求 API key。

## 补充：企业招聘官网聚合服务

同日继续核查了岗位聚合服务。它们与单个企业的 ATS 接口不同，会整合多个来源，但本次没有验证任何供应商能够覆盖“大部分中国公司”。

- **TheirStack：已核实官方产品说明。** [Job Postings API](https://theirstack.com/en/job-posting-api) 明确说明来源包括企业招聘页、招聘网站和 ATS，并提供岗位查询 API。[API 文档入口](https://theirstack.com/en/docs/api-reference/jobs/search_jobs_v1)、[数据来源说明](https://theirstack.com/en/docs/data/job/sources)、[国家覆盖目录](https://theirstack.com/en/job-postings-data)。产品页宣传的全球覆盖、时效与去重能力属于供应商声明，本次未通过付费 API 样本验证，不能推导中国校招/实习岗位覆盖率。
- **LinkUp：已核实官方数据产品说明。** [官方数据页](https://www.linkup.com/data)说明直接索引雇主官网岗位，并提供来源 URL、岗位描述、检查/更新/移除时间；商业数据 feed 可通过销售演示洽谈。未核实自助 API 开通方式，也未证明中国岗位覆盖充足。[使用条款](https://www.linkup.com/terms-of-use)不应替代具体数据展示许可。
- **Coresignal：已核实官方岗位文档。** [Jobs data overview](https://docs.coresignal.com/jobs-data/overview)说明整合招聘网站、企业招聘页与 ATS，并提供 API 和文件交付；[API 文档](https://docs.coresignal.com/jobs-data/api)。本次未核实其中国职位覆盖率与本项目的公开展示权限。
- **接入前验收：** 给候选供应商相同的目标企业、城市、校招/实习岗位样本，比较命中、JD完整性、原始申请链接、重复、过期岗位及更新时间。要求说明数据来源和同步机制。
- **权限与费用：** 向供应商确认将完整 JD 展示给终端用户、保存、模型处理及推荐排序的权限；核实额度、费用和下线处理。[TheirStack 条款](https://theirstack.com/en/docs/legal/terms-and-conditions)明确列出职位重发、再分发和公开展示用途，也限制竞争服务和近完整数据集再分发等行为；需结合套餐及项目用途确认，不能理解为无限使用授权。
- **产品建议：** 如果样本覆盖和授权满足要求，可采用“聚合服务 API → 本地岗位库 → 去重与有效性管理 → 简历匹配排序”。这可以减少自建采集器，也不需要每个学生逐条粘贴岗位。

## 对职途领航的建议（实施）

1. 邀请制试用优先支持用户粘贴 JD，并记录来源平台、来源链接和导入时间。来源链接用于返回招聘原页，不承诺自动抓取。共享展示或建立岗位库需要另行明确授权范围。
2. 国内岗位库优先对接学校就业中心、合作企业的授权数据，支持表格导入。
3. 有合作企业使用 Greenhouse 或 Lever 时，可评估官方岗位接口，保留来源与更新时间，并处理岗位下线。
4. 如需国内平台同步，先取得官方接口文档与授权：确认准入、费用、调用配额、可读取岗位范围、展示/缓存权限、保存期限及删除要求。
5. 不将非官方售卖的“BOSS API”“招聘数据 API”视为平台授权；需独立核验数据来源和授权链。

## 验证边界

- Greenhouse 与 Lever 的接口能力来自本次成功读取的官方文档，未进行生产接入或批量数据导入。
- 国内平台结论来自官方公开网页及公开资料定位；未向商务人员取得书面回复，因此不能排除定向合作接口。
- 部分其他服务的文档访问遇到 403 或域名解析失败，未据此认定其没有 API，也未将其列为已验证可用。
- 本次为文档调研，无产品代码改动；不将此前项目测试结果作为接口可用性证据。
