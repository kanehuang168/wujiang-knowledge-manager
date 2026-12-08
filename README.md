# 无疆典藏 · Wujiang Diancang


[English](README.en.md) · [无疆技能系列总入口](https://github.com/kanehuang168/deepseen-commerce-skills)

无疆典藏（旧称无疆智库）用于知识库建设、资料入档、检索回答和反馈回流。英文标识保持 `wujiang-knowledge-manager`，当前公开版本 **1.14.0**。以 CURATE 组织原件、知识卡片、来源链、养护和交接；保留已有库的历史记录。

## 安装

```sh
npx skills add kanehuang168/wujiang-knowledge-manager --skill wujiang-knowledge-manager
```

也可将 [skills/wujiang-knowledge-manager](skills/wujiang-knowledge-manager) 加载到支持 Agent Skills 的宿主。运行脚本需要 Python 3.10+；先读取 SKILL.md，操作真实知识库前确认目标目录。宿主模型、联网和访问权限由宿主提供，安装本技能不会自动获得 ima 或企业库权限。

## 1.14.0

新库分业务工作区和知识沉淀区，已有主文件原位登记；资料角色、证据与候选身份分开，按问题检索，反馈先形成候选。保留 CREATE 六方面、CURATE 流程与旧库历史；已有库不自动迁移。

## 使用

例如：“用无疆典藏整理这些合成资料，保留原件，给出可追溯的检索回答；把纠错反馈回流到知识库。”

资料原件与整理内容分别保存；回答关联来源，缺失依据时明确说明；重复入档、外部依赖变化和反馈回流有状态记录。`demo/` 是合成演示，不能当作客户事实。

## 验证范围

此前已在实际 WorkBuddy 界面完成合成建库、入档、五条有来源的检索回答和反馈回流，并验证依赖继承与历史兼容；本次版本完成 36 项回归及完整 WorkBuddy 合成任务验收。详见 [VALIDATION.md](VALIDATION.md)。这不等于所有宿主、模型、真实资料或 ima 连接都已验证。

```sh
python -B -X utf8 tests/test_diancang.py -q
python -B -X utf8 tests/test_storage_roles.py -q
```

公开包包含自写方法说明与合成样本，未发布课程截图、私有知识库和实际对话记录。
