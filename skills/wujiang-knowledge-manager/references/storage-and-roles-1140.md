# 存储边界与资料角色（1.14.0）

## CREATE 执行契约与 CURATE

- C 定任务：本次是存业务文件、提炼知识、查项目、核实原文还是回流经验；明确实际目标与授权范围。
- R 备资料：先读现有库规则、layout 与实际获授权的来源；原件、工作主文件、项目产出不混淆。
- E 立标准：一份主文件、来源版本可追溯、角色与证据分开、无候选冒充正式、无模型自产出自证。
- A 排步骤：按需要执行定、建、喂、用、验、养；不要求每次重建库或重新询问已知信息。
- T 给样例：业务报告留项目；提炼卡片链接它和独立依据；项目反馈先成候选，真实结果支持后再判断适用范围。
- E 设兜底：缺来源、不可解析、权限或规则冲突时保留文件和未完成项；旧库按现状映射，不自动迁移。

## 两区与现有库

新库默认：

```text
库根/
  业务资料/<业务或部门>/<客户、课程或项目>/  原始材料、工作文档、方案及交付
  知识沉淀/<对应业务或部门>/知识卡片/       能独立回答问题的提炼
  知识沉淀/<对应业务或部门>/经验规律/       带结果证据与边界的经验复盘
  90-收件与待核实/                         未审核提炼与经验候选
  98-维护与验证/                          登记、检索验收、反馈回执
```

按用途落位，不按“人工/AI 制作”分开。业务区维护一份工作主文件，知识区存提炼及来源链接；不把整份报告再复制为知识卡。原件不被 AI 改写；人员编辑工作文档按实际权限进行；修订和归档按授权保留版本。

先读根目录已有工作规则（如 `00-知识库工作规则.md`），再用 `layout` 识别。两区名称可配置；不是必须逐字采用以上目录名。既有 schema=2 标记及旧输入继续使用；没有 storage 且没有两区的库保持 legacy。已有“业务资料＋知识沉淀”只读识别为 separated，不改标记、正文或索引配置。其他自定义旧布局由宿主明确映射到现有位置，不能猜测；需要持久配置时只在授权后给 `.无疆智库.json` 添加 storage，不覆盖其他字段。

```text
python scripts/knowledge150.py layout "库绝对路径"
python scripts/knowledge150.py init "新库绝对路径" --confirmed-root "新库绝对路径" --type personal --owner "本次明确的维护人"
python scripts/knowledge150.py init "新库绝对路径" --confirmed-root "新库绝对路径" --type personal --business-dir "业务工作" --knowledge-dir "可复用知识"
python scripts/knowledge150.py partition "库绝对路径" "客户服务"
```

init 默认分离；需要新建兼容测试库可显式 `--storage-layout legacy`。adopt 默认 legacy，不自动重组已有文件。自定义 storage 对象：`{"layout":"separated","business_dir":"业务工作","knowledge_dir":"可复用知识","inbox_dir":"90-收件与待核实"}`，三者须为库内互不重叠路径。配置不授予访问权限。

新主题会在两区建立对应入口，知识主题下只有知识卡片和经验规律；业务主题保留现有项目关系，具体项目目录按任务按需创建，不额外生成原始/项目四件套。`--partition "部门/主题"` 仍使用逻辑相对路径；旧布局沿用原路径。专家配资料仍须指定授权范围并核对实际存在与权限。

## 入档与一份主文件

feed 的资料角色 `document_role`：`original` 原始材料、`work_document` 工作文档、`project_output` 项目产出、`unclassified` 待分类。来源类型 source_type（外部资料/内部文件/用户经验/任务反馈/待确认）和证据状态不是资料角色。新布局未填来源类型保持待确认，不默认猜成用户经验或内部文件；旧输入保持历史默认。来源或时间未知保持待确认，不凭文件名补作者或日期。

业务区已有文件默认原位登记（storage_mode=reference），校验哈希，不创建第二份。库外已授权文件默认复制到指定业务分区并校验；本地脚本不支持任意库外原位引用，需由宿主另行做明确授权映射，不假称支持。每次复制不覆盖已有内容。

```json
{"file":"已授权的绝对源路径","source":"实际出处及定位","document_role":"original","content_origin":"external","source_date":"原件已确认时间或待确认"}
```

AI 项目报告使用 `document_role=project_output, content_origin=model`；不能声明 original。角色事件复用 `.无疆入档台账.jsonl` 的 document-role-v1，不另建权威库；角色与当时 sha256 绑定。字节更新后旧登记只代表历史版本，必须重读再登记，不能静默沿用“原件”标签。feed 返回 original 字段仅为兼容旧调用的文件位置；新调用读取 document/document_role，不能据字段名断定原件。

## 提炼与反馈

分离布局 record 默认 publication_status=candidate，放总收件区对应主题，排除于正式知识检索；不是创建后自动生效。record_type=knowledge_card 或 experience。已有明确沉淀授权且已读来源时设 publication_status=formal，分别落知识卡片或经验规律；不因每个技术步骤重新申请授权。旧布局的旧输入保持原路径、原默认和幂等行为。

```json
{"title":"什么情况下先补问","summary":"已读来源支持的具体判断","source":"业务资料/实际来源.md#支持段落","source_type":"外部资料","facts":"原文实际支持的段落","work_relation":"与当前任务的关系","keywords":"实际关键词","record_type":"knowledge_card","publication_status":"formal","verification_state":"原文核对","evidence":"已核对的实际段落及支持范围","limitations":"适用边界与反例","content_origin":"source_based"}
```

content_origin=model 专指缺独立支持的模型自产出，先保留候选；不能仅改标签升级。有独立原文或实际结果时重读，生成带实际来源的新提炼并链接旧候选。feedback 只追加事实与建议，apply_state 必须在已有授权范围；正式/候选身份不随证据状态自动晋升。项目完成、用户认可或测试脚本通过均不能自动证明通用经验。

用 knowledge_flow progress 登记来源、派生页及哈希；用 impact 只读识别来源变化影响，继承历史依赖与原哈希。来源变化不自动改写、作废、删除或升级卡片。

## 按问题检索

```text
python scripts/curate_tools.py search "库绝对路径" "关键词" --intent knowledge
python scripts/curate_tools.py search "库绝对路径" "项目关键词" --intent project --scope "已授权业务路径"
python scripts/curate_tools.py search "库绝对路径" "条款关键词" --intent verify --scope "已授权路径"
```

knowledge 优先知识卡与经验，无命中才查业务资料；卡片不支持答案时显式 --include-originals 补查。project/verify 直接查业务资料，不能被同词卡片挡住。scope 为实际库内相对路径，不能自动扩大到对应区；只获知识区授权时，不跨区补查业务资料。

检索识别无编号“经验规律”及旧编号目录。未分类文件返回 source_candidate；项目产出返回 project_output；只有对应版本角色登记或文件声明的 original 返回原件候选。声明本身不证明真实性或独立性，仍须实际读正文与来源链。原始资料/projects/outputs 只是位置线索，不自动决定角色。正式知识与资料候选分开显示，回答逐项说明依据，模型产出不能成为自身答案的独立支撑。

本地 search 是连续关键词的字面匹配，不是语义搜索；长问句未命中时拆成实际用词，按需多次检索并读候选正文，不把一次零命中当作无资料。index 只刷新知识目录，业务区不新建空知识索引；已有业务文件不自动删除。record 字段采用 source_type、facts、observed_result、work_relation、related，未知留待确认；先核对输入再入档，避免以同义字段写出空元数据再改正文。

维护、历史、候选目录不混入正式知识检索。只检索指定范围可读 Markdown/TXT，单文件 5MiB；PDF、Word、OCR、转写由宿主真实解析，转写或抽取稿是衍生文本，保留与原件对应关系。未解析与读取失败分别报告；不将无命中解释为全库不存在。

## 改版验收

冻结旧版和同一合成资料；依次验证建库、资料入档/原位登记、知识提炼、方法/项目/原文三类回答、真实反馈作为候选、有依据的沉淀、来源更新影响与旧库回读。检查目录、正文、来源哈希、候选排除、经验检索及重复运行；保留失败轨迹和修订后复验。程序测试与 WorkBuddy 模型实际调用分别记录，不把合成结果声称为企业经营收益，也不据此声称云端权限、公开发布或 NAS 索引已验收。
