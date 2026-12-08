# 知识编译、反馈与来源变更（1.14.0，兼容 1.13 接口）

## 职责与处理阶段

模型负责阅读、提炼、逐项依据判断；程序负责文件边界、哈希、幂等回执与只读依赖检查；宿主负责真实权限、格式解析、外部连接、挂载和调度；实际维护人判断业务有效性与政策。脚本通过不等于知识正确。

复用已有 `.无疆入档台账.jsonl`，用 operation 区分旧入档和新编译事件，不另建权威库。串行写入，不承诺并发或后台运行。库根须已初始化或接管。

```text
python scripts/knowledge_flow.py progress "库绝对路径" "本轮清单.json"
python scripts/knowledge_flow.py progress "库绝对路径" "本轮清单.json" --apply
python scripts/knowledge_flow.py impact "库绝对路径"
```

合成输入（必须换成实际存在的库内路径）：

```json
{
  "task_id": "本轮已有任务标识",
  "stage": "compiled",
  "sources": ["业务资料/客户服务/政策.md"],
  "pages": ["知识沉淀/客户服务/知识卡片/退货条件.md"],
  "semantic_review": "pending",
  "remaining": ["核对附件和例外条件"]
}
```

- ingested：实际原件已有，只表示入档，完整性还须核对源文件和读取回执。
- compiled：有实际 Markdown 派生页面，必填 sources 与 pages，不能用原件冒充页面。
- checked：有页面与 review_notes，说明实际检查范围与未覆盖项；semantic_review=pending 或 reviewed，后者必须实际核对并说明依据。检查阶段不要求虚报语义复核已完成。
- 默认预览，--apply 才追加；同内容重跑不重复写。remaining 保存未完成项，某项成功不能代表整批完成。
- 同 task_id 来源版本变化拒绝登记，须保留旧回执，读取新版本并开启新轮次。页面字节变化须先核对差异；确认后给 acknowledged_changes 路径数组与 review_notes 再登记。新轮次不授予覆盖受保护页面的权限。

回执只记录哈希和调用方检查声明，不证明提炼正确、内容最新或真实业务审批通过。它不能代替来源定位和逐项语义核对。

## 补充回执与完整依赖

补充反馈或校正引用时，新 sources 可以只列本轮明确读取的新增来源。程序默认从各页面最新已登记回执继承其余来源，返回并记录 inherited_sources；继承项保持原来的哈希，不自动读取或接受来源新版本。仅补元数据也不能使原规则从依赖中消失。

若旧版本回执已经丢失依赖，程序不能凭历史猜回哪些依赖仍有效；须实际核对页面及原件后，明确列出完整来源重新登记，再进行补充。每轮回执仍由调用方负责确认真实依赖；自动继承只能防止登记时静默遗漏，不能发现未曾登记的来源。

只有实际确认页面不再依赖旧来源，才使用 replace_sources=true，并在 acknowledged_source_removals 路径数组逐项列出被移除来源，review_notes 说明实际核对和理由。未显式移除的来源默认保留。不得为减少提醒而清除依赖；这些声明不授予覆盖或越权读取权限。

多页面的同名继承来源存在不同历史版本时，分开登记，或实际重读并明确完整来源；不能静默挑一个版本。继承后来源与派生页重叠时也须拆分，不能形成自依赖。旧完整输入重放继续幂等；旧 operation、台账格式和历史记录不迁移。

## 只读来源影响检查

impact 对每个派生页采用最新已整理/已检查回执，比较来源和页面哈希；来源变化或丢失传播到直接和间接派生页，即使下游字节未变也列待复核。页面自身变化标 protected，哈希无法区分人工与其他外部修改，应先读差异。

不写知识页，不自动作废、删除、重跑或降权。仅覆盖已登记依赖，零影响不等于全库无影响。损坏台账时报错，不冒称检查通过。impact 读取整个指定库的已登记依赖；仅获部分分区授权时，不运行全库检查，由宿主在授权范围核对相应依赖。

## 四档证据与兼容

| verification_state / feedback state | 登记字段 | 仍需判断 |
| --- | --- | --- |
| 待验证 | 保留线索，正式结论仍须来源 | 缺什么、适用条件和候选身份 |
| 原文核对 | source、evidence | 原文是否支持逐项结论 |
| 交叉印证 | source、evidence、independence_basis | 是否独立，是否只是重复转载 |
| 实测生效 | source、evidence、scenario、decision_record、observed_result 或 result | 指标口径、反例、因果与适用范围 |

evidence 与 decision_record 应为可回查位置和说明，不能虚构审批或填空泛标签。程序只检查字段，不判断证据真假。反馈沿用卡片来源，按授权追加事件，保留旧结论。

旧待核实/有来源/已用过/已验证/存疑/已失效继续读取、检索及按原接口处理，不自动批改；旧已验证仍要求原接口的场景和至少两次记录，只为兼容，不等同实测生效。旧输入重复入档保持幂等。

knowledge_role（如任务产出、经验候选、正式知识）、usage_status、lifecycle 与证据等级分别记录，不强制给旧卡补字段。content_origin=model 的自产出只允许待验证或旧待核实；找到独立原件或实际结果后重读依据，生成有来源的新记录并保留候选关系，不能仅改字段绕过核验。

## 原件检索与附件范围

```text
python scripts/curate_tools.py search "库绝对路径" "关键词" --scope "授权分区"
python scripts/curate_tools.py search "库绝对路径" "关键词" --scope "授权分区" --include-originals
```

按问题选择 --intent knowledge/project/verify。knowledge 优先卡片和经验，无命中或 --include-originals 时补查授权业务资料；project/verify 直接查业务资料，不被同词卡片挡住。legacy 原目录仍可检索，但目录名称不再决定资料是否为原件。未分类返回 source_candidate，明确项目产出返回 project_output；original 需要对应当前哈希角色登记或文件角色声明，声明不等于语义真实性。旧 original 返回字段及新 document_role 的区别见[存储边界与资料角色](storage-and-roles-1140.md)。只覆盖授权范围 UTF-8 Markdown/TXT，单文件5MiB；未解析与读取错误分别列出。PDF/Word/图片由宿主实际解析，不用无结果断言全库不存在。

Markdown 图片、普通链接与 wiki 嵌入检查本地路径，支持尖括号包含空格的路径；不承诺完整 Markdown 语法、远程链接可用性或附件内容质量，仍须打开核对。

## 方法来源与取舍

根据已授权读取的文章及 ima 原文，用自有语言重述方法，未移植文章代码或完整提示词。采用按来源编译、依赖追踪、分项依据覆盖、反馈候选；不采用自动覆盖人工页、按日期裁决政策或答案自动晋升规则。

- [用户指定对比文章](https://mp.weixin.qq.com/s/VEKIUFPJRMGvkRjT-X1AmQ)：原件、知识与任务使用的闭环。
- [持续维护资料](https://mp.weixin.qq.com/s/6E8a92RogNaQBYtJPH2fkQ)：来源依赖、增量复核与外部修改保护。
- [规则覆盖资料](https://mp.weixin.qq.com/s/06WPEW62blTwfu7gbUWJiQ)：逐项回答，区分条件缺失和资料缺口。
- [知识组织资料](https://mp.weixin.qq.com/s/2vqKj01BlicEPTDuqIR5hA)：有意义关系与原文角色。
- [反馈回流资料](https://mp.weixin.qq.com/s/L-iKO33qqF3UUlCjWhV8Lg)：任务产出到候选，再验证的边界。
