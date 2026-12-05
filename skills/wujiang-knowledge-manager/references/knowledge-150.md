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

路径参数由用户指定，调用前核实授权；feed 保留原件并复制，不覆盖，同时登记来源、位置、维护人；重跑按目标去重。无来源先放分区收件箱，已知来源存原始资料；脚本不自动读取理解文件，整理卡片前须实际阅读。record 使用：

```json
{"title":"补问采购意向","summary":"意向不明时先补问预算","source_type":"用户经验","source":"本次用户授权的对话记录位置","source_date":"待确认","scenario":"海外采购线索","facts":"用户明确说意向不清先补问","observed_result":"待验证","inference":"可能避免误判","limitations":"未验证实际转化效果","writer":"WorkBuddy"}
```

来源类型为外部资料、内部文件、用户经验、任务反馈；新记录证据状态默认待验证，可按实际依据设原文核对、交叉印证或实测生效。原文核对需 source 和 evidence；交叉印证另需 independence_basis；实测生效另需 scenario、decision_record 及 observed_result 或 result。旧待核实、有来源、已用过、已验证、存疑、已失效继续兼容，不自动映射；旧已用过及已失效仍需证据，旧已验证仍按原接口要求场景与至少两次记录，不等同实测生效。详细规则见 [知识编译与反馈](knowledge-cycle-1130.md)。单次观察不是普遍规律。写入方、原话、观察、推断、限制、适用条件须如实记录。团队总库维护人使用 `--owner`；用户明确指定公司通用区维护人时，初始化使用 `--common-owner`，和总库维护人分别登记，未知留待确认。团队经验维护人缺省继承分区知识地图，不猜测。已有同名分区只返回候选，不自动合并。

feed 输入如 `{"file":"用户授权的绝对文件路径","source":"原件来源位置"}`。重复内容按哈希校验；脚本不改源文件；复制期间检测到源文件变化或副本哈希不一致，不登记成功，保留失败暂存供核查。成功只表示已入档，不表示已理解或整理。经验卡使用内容标识去重，可重复执行，反馈追加不覆盖旧结论。反馈 JSON 例：`{"result":"真实结果","evidence":"可回查依据","date":"实际日期","state":"原文核对","apply_state":true}`；状态变更由用户及维护人授权。

mapping JSON 例：`{"agent":"线索筛选","nodes":[{"node":"判断服务范围","partitions":["00-公司通用","01-销售"],"documents":["00-公司通用/知识地图.md"],"missing":["客户画像"]}]}`。文档存在性和所属分区会核对，生成的是配资料清单，不是实际挂载，也不授予权限。promote 只生成回流提议；个人向公司回流需要授权和脱敏。

个人主题、已有库兼容及专家配资料操作见 [个人主题与专家配资料](personal-topic-and-experts.md)。

## 放在哪里

个人和公司分区共用按需创建的骨架：收件箱为待处理；原始资料保留原件或权威链接；知识卡片是来源可回查的提炼；经验规律记录可复用经验及限制；项目与案例记录具体事件和复盘；归档保留历史。权限不同的分区应由真实系统隔离。公司通用资料由权威分区维护，智能体按任务选择引用，不复制成多套权威版本。资料过期或冲突先标记、保留依据，不自动裁决。

用库先检索实际可访问资料并注明出处；验记录真实结果、缺失、冲突与权限测试；养由维护人定期检查，结果回到建和喂。技能不能自行监听所有会话，后台任务只有宿主实际配置并验证后才存在。ima 上传、文件夹创建、云端权限和挂载依赖宿主工具，未验证不声称完成。旧版 manager.py 和 library.py 仅用于兼容旧库，不用于初始化 1.5 库。反馈与回执列出实际执行、文件路径、状态、未完成事项。
