# 无疆典藏操作指引（兼容 1.5 接口）

CURATE：定（Clarify）、建（Unify）、喂（Record）、用（Answer）、验（Test）、养（Evolve）。先做一个真实任务需要的最小库。

## 对话和位置

首次问个人还是团队，每轮最多问两个未回答的问题。个人问称呼、工作、关注、常用任务、隐私与风格；团队问首个场景、使用者、维护人、资料位置和权限。未知标待确认。确认用户选择的绝对路径和写入范围；非空目录先运行 inspect 只读盘点；用户明确授权后可运行 adopt 添加管理文件，冲突则停止并人工映射，不移动或覆盖原文件。

## 本地操作（Python 3.10+）

```
python scripts/knowledge150.py inspect "目标绝对路径"
python scripts/knowledge150.py init "目标绝对路径" --confirmed-root "目标绝对路径" --type team --owner "维护人"
python scripts/knowledge150.py adopt "已有绝对路径" --confirmed-root "已有绝对路径" --type team --owner "维护人"
python scripts/knowledge150.py init "目标绝对路径" --confirmed-root "目标绝对路径" --type personal --profile "档案.json"
python scripts/knowledge150.py partition "总库路径" "01-销售" --owner "维护人"
python scripts/knowledge150.py partition-batch "总库路径" "客户服务" "内容创作"
python scripts/knowledge150.py partition-batch "总库路径" "客户服务" "内容创作" --apply
python scripts/knowledge150.py feed "总库路径" "文件入档.json" --partition "01-销售"
python scripts/knowledge150.py record "总库路径" "经验.json" --partition "01-销售"
python scripts/knowledge150.py feedback "总库路径" "相对库根的卡片路径" "反馈.json"
python scripts/knowledge150.py promote "总库路径" "相对库根的卡片路径" "00-公司通用" --reason "理由"
python scripts/knowledge150.py mapping "总库路径" "节点清单.json"
python scripts/audit.py "总库路径" --format markdown
```

partition-batch 的多个名称是位置参数，不是 JSON 输入文件；先预览，按已有授权加 --apply 创建。不要把 record/feed 的 JSON 接口套到分区创建。

路径与范围按用户授权。1.14 新库默认业务区＋知识区；旧库先 layout 并读当前规则，不迁移。feed 在分离布局把库外文件保存到业务区，已有业务主文件原位登记；资料角色单独填 document_role，不能因为有 source 就叫原件。record 默认候选收件，正式提炼在已授权且有来源时显式 publication_status=formal；record_type=knowledge_card/experience。legacy 输入保留旧行为。详见[存储边界与资料角色](storage-and-roles-1140.md)。record 示例：

```json
{"title":"补问采购意向","summary":"意向不明时先补问预算","source_type":"用户经验","source":"本次用户授权的对话记录位置","source_date":"待确认","scenario":"海外采购线索","facts":"用户明确说意向不清先补问","observed_result":"待验证","inference":"可能避免误判","limitations":"未验证实际转化效果","writer":"WorkBuddy"}
```

来源类型为外部资料、内部文件、用户经验、任务反馈或待确认；新布局缺省来源类型保持待确认，旧输入保持历史默认。新记录证据状态默认待验证，可按实际依据设原文核对、交叉印证或实测生效。原文核对需 source 和 evidence；交叉印证另需 independence_basis；实测生效另需 scenario、decision_record 及 observed_result 或 result。旧待核实、有来源、已用过、已验证、存疑、已失效继续兼容，不自动映射；旧已用过及已失效仍需证据，旧已验证仍按原接口要求场景与至少两次记录，不等同实测生效。详细规则见 [知识编译与反馈](knowledge-cycle-1130.md)。单次观察不是普遍规律。写入方、原话、观察、推断、限制、适用条件须如实记录。团队总库维护人使用 `--owner`；用户明确指定公司通用区维护人时，初始化使用 `--common-owner`，和总库维护人分别登记，未知留待确认。团队经验维护人缺省继承分区知识地图，不猜测。已有同名分区只返回候选，不自动合并。

feed 输入如 `{"file":"用户授权的绝对文件路径","source":"实际来源位置","document_role":"original","content_origin":"external"}`。重复内容按哈希校验；脚本不改源文件；复制期间检测到源文件变化或副本哈希不一致，不登记成功，保留失败暂存供核查。成功只表示已入档，不表示已理解或整理。经验卡使用内容标识去重，可重复执行，反馈追加不覆盖旧结论。反馈 JSON 例：`{"result":"真实结果","evidence":"可回查依据","date":"实际日期","state":"原文核对","apply_state":true}`；状态变更由用户及维护人授权。

新分离布局 mapping JSON 例：`{"agent":"线索筛选","nodes":[{"node":"判断服务范围","partitions":["00-公司通用","01-销售"],"documents":["知识沉淀/00-公司通用/知识地图.md"],"missing":["客户画像"]}]}`。documents 须填实际相对库根路径；旧布局沿用旧路径。文档存在性和所属分区会核对，生成的是配资料清单，不是实际挂载，也不授予权限。promote 只生成回流提议；个人向公司回流需要授权和脱敏。

个人主题、已有库兼容及专家配资料操作见 [个人主题与专家配资料](personal-topic-and-experts.md)。

## 放在哪里

新库的业务区按实际公司、客户、课程与项目组织来源、工作文档和交付，维护一份主文件；知识区存可复用卡片与经验及来源链接；候选进收件区，历史保留。既有库沿用现有规则，不套四类目录。权限须真实系统隔离，资料过期或冲突保留依据，不自动裁决。公司通用权威资料保持一份，按需引用。

用库先检索实际可访问资料并注明出处；验记录真实结果、缺失、冲突与权限测试；养由维护人定期检查，结果回到建和喂。技能不能自行监听所有会话，后台任务只有宿主实际配置并验证后才存在。ima 上传、文件夹创建、云端权限和挂载依赖宿主工具，未验证不声称完成。旧版 manager.py 和 library.py 仅用于兼容旧库，不用于初始化 1.5 库。反馈与回执列出实际执行、文件路径、状态、未完成事项。
