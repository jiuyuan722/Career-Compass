# 公共就业平台岗位来源核查

核查日期：2026-11-17。采用不带登录凭据的普通 HTTP 请求，检查最终地址及岗位正文；未进行批量采集或数据入库。

## 结论

国家大学生就业服务平台适合优先验证全国校招和实习岗位，中原人才网适合补充郑州及河南岗位。两个网站的实测岗位详情均可在未登录时打开，登录限制主要涉及投递、收藏或联系方式。正式接入前应分别确认数据提供方式与使用范围。

| 来源 | 列表及详情访问结果 | 数据特点 | 建议 |
| --- | --- | --- | --- |
| 国家大学生就业服务平台 | HTTPS 列表与详情 HTTP 200，无登录跳转 | 全国高校就业岗位；有平台直发及外部高校汇聚数据 | 优先做正文完整性抽样 |
| 中原人才网 | HTTPS 列表与两条详情 HTTP 200，无登录跳转 | 河南省人才交流中心主办；有郑州岗位及部分全国岗位 | 适合本地岗位来源验证 |
| 中国公共招聘网 | HTTP 首页与列表可读；HTTPS 连接被拒绝 | 全国公共就业信息，列表存在动态加载 | 暂不作为直接采集首选 |

## 国家大学生就业服务平台

- [官网](https://www.ncss.cn/)与[职位列表](https://www.ncss.cn/student/jobs/index.html)公开可访问，页面页脚标注版权归教育部学生服务与素质发展中心。
- [客户运营真实详情](https://www.ncss.cn/student/jobs/Whw7FLcsHztpyWF7GLWhwB/detail.html)在未登录请求下展示中邮消费金融有限公司的完整岗位职责与任职资格：10k–15k、硕士及以上、广州市天河区、相关专业、更新时间、企业行业及规模。正文包括用户运营、数据统计、Office/Excel 等具体要求。
- 列表同时包含普通岗位和招聘公告，应按内容类型区分。官网列表脚本包含 `recruitType` 等字段，不能将所有列表记录直接视为独立岗位。[官网脚本](https://t2.chei.com.cn/ncss/student/js/jobindex-1.0.21.js)
- 官网脚本实际调用[列表请求](https://www.ncss.cn/student/jobs/jobslist/ajax/?offset=1&limit=3)。小样本请求返回 JSON，包含岗位 ID、名称、公司、学历、专业、地区、薪资上下限、发布日期、更新时间、来源机构等字段。该路径是站点前端内部请求，本次没有发现第三方开放 API 文档。
- 需要专门过滤正文过短的汇聚数据：实测[游戏程序开发工程师（Java/go）](https://www.ncss.cn/student/jobs/JiahVMdUY41LGzUXf6YLuo/detail.html)以及[java开发工程师](https://www.ncss.cn/student/jobs/VCV9ExBjUZJo9srow8Vefv/detail.html)可以公开打开，但 `.mainContent` 中仅有岗位名；[高中化学教师](https://www.ncss.cn/student/jobs/13ZMVEy2J4jXAEzhoD3q5q/detail.html)正文主要为附件链接。此类记录不能直接用于 JD 匹配。
- [robots.txt](https://www.ncss.cn/robots.txt)返回 HTTP 200，但正文为 404 页面，不是有效爬虫规则文件。

建议首先抽取少量不同来源机构、岗位方向与实习/全职类别，检查正文完整率，并优先采用有实际职责和要求正文的记录。

## 中原人才网

- [官网](https://www.zyrc.com.cn/)与[职位搜索](https://www.zyrc.com.cn/personjob/index)公开可访问，页脚明确主办单位为河南省人才交流中心。
- [电子/电气工程师](https://www.zyrc.com.cn/corp/pu/jobDetail/188835/1.html)：中铁铁工（北京）科技有限公司，应届毕业生、硕士研究生、1万元以上、北京市顺义区、2人；正文公开展示五条电气技术工作职责。联系方式显示“登录查看”，岗位正文不受此限制。
- [大客户销售经理](https://www.zyrc.com.cn/corp/pu/jobDetail/188841/1.html)：河南中谨诚知识产权服务有限公司，郑州市金水区，7000–9999元，本科、1–2年、3人；六条岗位职责公开可读，包含客户开发、项目签约、资料协调等内容。
- 列表直接输出岗位链接和分页地址，可使用 HTML 适配器解析，不依赖登录会话。详情包含薪资、经验、学历、招聘人数、地址、福利、公司行业、规模、更新时间、职位描述；专业及工作性质并非每条都明示，应按实际内容保存。
- [robots.txt](https://www.zyrc.com.cn/robots.txt)实测 HTTP 404；官网页脚公开技术支持电话 0371-86502017。未在本次检查页面中找到第三方开放 API 文档、批量导出或转载授权说明。[职位搜索及页脚](https://www.zyrc.com.cn/personjob/index)

## 中国公共招聘网

- [HTTP 官网](http://job.mohrss.gov.cn/)及[招聘岗位列表](http://job.mohrss.gov.cn/cjobs/jobinfolist/listJobinfolist?pageNo=1&orderType=score)返回 HTTP 200，列表提供地区、岗位、单位类型、行业、工作性质、学历、发布时间、月薪等筛选。
- 同一主机 HTTPS 443 连接被拒绝，本次没有确认到可读的独立岗位 JD，因此不列为详情免登录已验证的来源。
- [网站声明](http://job.mohrss.gov.cn/cjobs/jobfairinfo/wzsyzn)明确：其他单位提供的招聘信息和服务内容，转载需与提供单位或招聘单位直接联系获得合法授权；网站标有本平台来源、LOGO 或水印的内容也要求书面授权。声明还禁止商业性原版原式转载。
- [robots.txt](http://job.mohrss.gov.cn/robots.txt)返回 HTTP 200、空内容。

## 待确认事项与接入检查

1. NCSS、中原人才网是否提供合作数据接口或导出，以及允许保存 JD、生成向量、站内展示、保留历史快照的范围。
2. 对拟接入来源采用小样本验证：完整 JD、字段缺失、公告与单岗区分、发布日期与更新时间、职位失效、稳定来源 URL、跨来源重复。
3. 网站详情链接保持原来源；不能将现有郑大岗位批量替换为其他网站搜索页，或为没有对应记录的岗位编造新链接。
4. 河南公共就业候选域名 `https://hn.ggjy.cn/` 在本环境发生自签名证书校验失败；尚未核实其官方入口身份与详情可用性，不作为推荐来源。
