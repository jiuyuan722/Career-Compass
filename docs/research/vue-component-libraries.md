# 职途领航前端组件库选型

核实日期：2026-11-09。本轮仅调研，未安装依赖或修改页面。

## 当前项目与结论

项目使用 Vue 3、TypeScript、Vite；锁文件中的 Vue 为 3.5.44、Vite 为 8.3.5。当前 UI 由原生表单与项目 CSS 实现，没有接入组件库。`docs/technical-方案.md` 原已推荐 Element Plus。

建议首选 **Element Plus**，作为学生端和内部管理员端统一的基础组件库。Naive UI 和 PrimeVue 可在确定界面风格前进行对照，不建议同时引入多个完整 UI 库。该推荐是结合当前项目的判断，不是官方性能排名。

## 候选比较

| 候选 | 官方能力与来源 | 对本项目的用途 | 选型取舍 |
| --- | --- | --- | --- |
| [Element Plus](https://element-plus.org/zh-CN/) | Vue 3 组件库；[虚拟化选择器](https://element-plus.org/zh-CN/component/select-v2.html)、[表单](https://element-plus.org/zh-CN/component/form.html)、[表格](https://element-plus.org/zh-CN/component/table.html)、[主题定制](https://element-plus.org/zh-CN/guide/theming.html) | 搜索多选、简历表单、确认弹窗、分页、管理员审核表格 | 首选；中文资料与既有方案一致，仍需自行设计页面布局和移动适配 |
| [Naive UI](https://github.com/tusen-ai/naive-ui) | 官方仓库说明 Vue 3、TypeScript、主题定制与组件体系；组件细节以仓库及实际安装版本文档为准 | 表单、选择器、消息与弹窗，适合作为统一 UI 的备选 | 可与 Element Plus 对照风格和 API，正式选择后保持单一主库 |
| [PrimeVue](https://primevue.org/) | [MultiSelect](https://primevue.org/multiselect/) 提供筛选、选中标签与虚拟滚动；组件风格和可定制能力以[官方仓库](https://github.com/primefaces/primevue)及对应版本文档为准 | 需要更多界面定制时作为备选，适合复杂多选与列表 | 留意当前官网和安装主版本是否一致，模板、设计资源与附加产品需分别核查许可 |

## 维护与兼容核实

通过 GitHub 官方仓库 API 核实，Element Plus、Naive UI、PrimeVue 均未归档；仓库分别存在 2026 年的近期推送。这是维护活动信号，不代表已验证所有版本稳定性。

通过 npm 官方 registry 的 `latest` 元数据核实：

| 包 | 本次查询版本 | Vue peer dependency | registry license |
| --- | --- | --- | --- |
| `element-plus` | 2.14.8 | `^3.3.7` | MIT |
| `naive-ui` | 2.45.3 | `^3.0.0` | MIT |
| `primevue` | 5.0.4 | 本次 latest 元数据未返回该字段 | `SEE LICENSE IN LICENSE.md` |

Element Plus 和 Naive UI 的声明覆盖当前 Vue 3.5.44。PrimeVue 仍需在安装前读取发布包许可、依赖和迁移说明，不能只用仓库许可证替代发布包核查。

官方元数据来源：

- [Element Plus 仓库](https://api.github.com/repos/element-plus/element-plus) / [npm 元数据](https://registry.npmjs.org/element-plus/latest)
- [Naive UI 仓库](https://api.github.com/repos/tusen-ai/naive-ui) / [npm 元数据](https://registry.npmjs.org/naive-ui/latest)
- [PrimeVue 仓库](https://api.github.com/repos/primefaces/primevue) / [npm 元数据](https://registry.npmjs.org/primevue/latest)

## 建议接入顺序

1. 先统一按钮、输入框、消息、确认弹窗与分页的样式和交互。
2. 替换求职期望选择器，保留大类与岗位多选规则，使用搜索、标签与虚拟列表减少长列表渲染。
3. 将简历编辑区逐步接到表单校验，保留当前保存与历史版本流程。
4. 替换管理员审核表格、筛选和状态操作。
5. 模拟面试只替换基础控件，语音、摄像头、转写与面试状态继续由业务组件负责。

当前 `style.css` 存在全局 `button`、`input`、`select`、`label` 等选择器；接入时需限制其作用范围，避免覆盖组件库内部样式。按需引入并实测构建体积，不将虚拟滚动等同于后端检索优化。已有选择器测试依赖可访问名称和原生交互，替换后需同步验证键盘、中文输入、手机布局和业务流程。

## 验证边界

已读取项目 package、锁文件、样式与技术方案，核对官方 GitHub/npm 元数据。Element Plus 虚拟选择器、主题文档及 PrimeVue MultiSelect 文档访问返回 200。Naive UI 的旧组件深链返回 404，因此本文链接到官方仓库，不以失效深链证明特定组件能力。本轮未做运行时接入和性能测试；不宣称组件库会自动解决所有交互、布局或业务问题。
