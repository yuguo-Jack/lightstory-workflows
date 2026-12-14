---
name: game-production-workflows
description: 按用户的玩法和美术目标制作、续作或改进游戏，适用于 Web / Unreal 选路、可玩原型、手感与关卡迭代、跨工具资产接入、性能诊断及打包试玩。单个模型操作交对应执行技能。
metadata:
  version: "1.6.0"
  environment_checked: "2026-10-30"
  workflow_reviewed: "2026-12-14"
---

# Game Production Workflows

先读[统一路径与执行映射](../runtime-map.md)。以玩家能亲手完成什么来组织工作。保留用户确定的玩法、审美、平台和交付范围。授权制作后，持续实现、运行、修复和交付。大项目分片推进，保留完整范围与未完成项。

## 根据本次请求进入

| 请求 | 先做什么 | 本轮交付 |
|---|---|---|
| 分析、评审、选型 | 读现有说明、样例和构建证据，指出关键取舍 | 建议、依据与未验证假设。仅分析时不改工程、不装软件、不启动推理 |
| 新游戏或原型 | 从目标体验提取一段玩家可以实际操作的情境，确定[运行路线](references/runtime-selection.md) | 原型交可玩循环与运行方法。要求完整游戏时继续完成内容、打磨与目标端验收 |
| 续作、调手感、修故障 | 读项目状态、最近可用构建和未决问题，先复现。若无法运行，先排查阻塞并保留未测项 | 在原工程修正，提供同场景前后结果与受影响路径的回归记录 |
| 单项资产或局部操作 | 沿用既有规格，交对应执行层 | 按请求交资产或接入结果，无需重新立项 |

## 开始制作

1. 读[设计与审美输入](references/design-and-art.md)，确定核心体验、视角与控制、单机/同屏/在线、内容量、设备、分发、画质/帧率和参考职责。只追问无法推断且会改变方案的决定，其他缺项记录假设继续。在线项目在灰盒前明确[状态归属与恢复](references/multiplayer.md)。
2. 优先用户选择和现有工程。浏览器分发或轻量验证可选 Web，复杂角色、物理和原生交付通常优先 UE。按目标设备、预算和实测风险选路，不能仅按视角或 2D/3D 决定。按[本机入口](references/local-environment.md)检查实际需要的工具，UE 可用 [probe_local.py](scripts/probe_local.py) 初查。历史安装、文件存在和当前连接分开核实。
3. 沿用用户目录，无指定时在 `${PROJECTS_ROOT}` 下检查重名后建项目。按[项目运行与收尾](references/project-operations.md)登记磁盘基线、缓存归属与保留用途。按需使用[创作简报](assets/project-brief.md)、[项目状态](assets/project-state.json)、[资产清单](assets/asset-register.csv)和[验收矩阵](assets/acceptance-matrix.md)，已有等价记录沿用。
4. 批量前按[资产分工](references/asset-production.md)区分共享源、目标派生、后处理与验收位置。素材和脚本归项目。ComfyUI 优先复用通用画布，确需改图按[定制规则](references/project-operations.md#comfyui-画布复用与项目定制)另存原生 `Projects/<项目ID>/<模型>/<功能>.json`，保留对应 API，勿覆盖通用库。

## 先验证玩法，再扩大制作

按[制作阶段](references/production-cycle.md)推进，局部工作只走受影响部分。

- **灰盒阶段**用[首轮试玩](references/production-cycle.md#首轮试玩与复测)查看玩家从哪里获得线索、怎样操作、如何知道结果、下一次能否改变做法。先定位玩法、引导、操作或表现中的实际问题，再决定改什么。
- **制作垂直切片时**，用真实镜头把一段完整操作、代表性美术、声音和 UI 接通。尽早做独立构建，在另一段内容复用制作方法，确认质量和成本再扩产。
- **扩展内容时**，按需求逐批接入关卡、规则与资产。以实机画面、操作片段或可玩构建评审关键取舍。客观缺陷直接修复并复测，待用户决定的核心玩法、审美或范围集中提出，独立工作继续。
- **交付前**从实际交付位置跑完整路径。按[性能闭环](references/quality-performance-release.md#性能闭环)核对目标机负载，逐帧数据可用 [frame_pacing.py](scripts/frame_pacing.py) 找出卡顿区间。更新时按依赖回归。

## 分工与按需阅读

推进到相应阶段时读取相关 `SKILL.md` 和参考并实际执行。总入口维护项目目标、依赖与整体验收，工具配方由执行层维护。按[子任务交接](references/project-operations.md#子任务执行与结果回接)传入同一项目的用户要求与版本，接回真实产物、检查、限制和保留依赖。游戏视频沿用游戏项目 ID 和目录。缺技能时查本地链接及当前插件目录，按已配置的可行路线继续并说明缺口，不递归立项。

| 当前工作 | 执行入口与参考 |
|---|---|
| Web/Unreal路线选择、Web接管和跨端资产边界 | [运行路线选择](references/runtime-selection.md)；Web使用 `game-studio:game-studio` |
| 工具职责、素材制作方法、共享源资产与目标版本 | [资产生产与分工](references/asset-production.md) |
| 核心循环、玩家决策、进度/难度、灰盒设计假设 | [Game Design Theory](../game-design-theory/SKILL.md)（`$game-design-theory`）；[设计与审美输入](references/design-and-art.md) |
| 控制响应、动作接触、事件反馈与手感打磨 | [操作手感与反馈](references/game-feel.md)，协调既定UE/Web、动画、相机、音画和UI；从灰盒到切片建立配方，再按影响回归 |
| 同屏/在线选路、权威与同步、加入/恢复及多端验证 | [联机选路与验收](references/multiplayer.md)；在线在早期进入，具体后端按项目选择，不默认安装Rivet或另一套总入口 |
| 美术方向、风格规范、视觉切片与批量一致性 | [Game Art Direction](../game-art-direction/SKILL.md)（`$game-art-direction`）；[设计与审美输入](references/design-and-art.md) |
| 全项目阶段、范围与可重复生产 | [制作阶段与推进规则](references/production-cycle.md) |
| 生图、参考/蒙版/结构控制、图片转3D、绑定、语音、音乐及单项视频 | [ComfyUI Local Workflows](../comfyui-local-workflows/SKILL.md)；按其相关模型参考查当前画布、用法和注意事项，再按[资产生产](references/asset-production.md)或[音频/演出](references/presentation.md)接入游戏 |
| 完整过场、片头片尾、预渲染动效、循环背景等视频素材 | 调用[Video Production Workflows](../video-production-workflows/SKILL.md)，按[游戏视频制作与回接](references/presentation.md#游戏视频与动效的制作和回接)交付并接回游戏；实时交互效果由运行端实现 |
| 网格、UV、材质、烘焙、优化、Blender 动画与导出 | `$blender-core`，多阶段资产按需读取 `blender-workflow-recipes`；[资产生产](references/asset-production.md) |
| 人物、服饰、绑定、动作与接触 | [角色与动画](references/character-animation.md)；按场景选Comfy/SkinTokens、Mixamo、Rigify；真人动作经`blender-core`路由到`blender-motion-capture`，再做接触与引擎适配 |
| 工程、玩家、镜头、输入、AI、存档、交互 | [Web 实现与接管](references/runtime-selection.md#web交给game-studio接管) 或 [UE 工程与运行时](references/unreal-implementation.md) |
| 场景、灯光、材质一致性、VFX、2D/2.5D | [关卡与视觉质量](references/levels-and-visuals.md) |
| HUD、菜单、屏幕/状态流、焦点与适配 | [Game UI Design](../game-ui-design/SKILL.md)（`$game-ui-design`）→ 已选UE/Web执行层；[界面接入](references/presentation.md) |
| 声音、配音、音乐、过场 | [音频、演出和界面](references/presentation.md) |
| 测试、性能与成品交付 | [质量、性能与发布](references/quality-performance-release.md) |
| 子任务交接、文件组织、续作、授权、资源调度、缓存清理 | [项目运行与收尾](references/project-operations.md) |
| 文档和经验来源、适用版本 | [来源与维护](references/sources.md) |

Web 由 **Game Studio** 选择 Phaser、Three.js 或 React Three Fiber 及对应资产、UI、试玩技能，沿用项目目标和本地素材约定。UE 使用 **Unreal Engine Skills for Codex** 的 `unreal-mcp`，先只读核实目标项目，未连接时按其 setup/operations 排查。不为方法论创建 UE 的 AgentSkill UAsset。

## 版本与空间

- 在项目状态中保留当前构建、改动、未通过项、证据和下一步。用户修订目标后更新决定和受影响记录，不依赖旧聊天中的未保存附件。
- 按[周期空间管理](references/project-operations.md#制作期间的定期空间管理)在每批生成、渲染、导入、烘焙、构建、阶段结束及暂停交接前检查项目和工具原生目录，连续工作至少每 2 小时一次。临时增长 30 GiB、累计超过 60 GiB 或可用不足 60 GiB 时提前盘点。按项目记录可调整的预警值，必要增长保留，空间足够时继续。仅清理确认无用的任务文件。Web 接管后同样执行。

## 完成标准

交付范围由用户决定。玩家应能独立启动完整游戏、理解操作并完成核心循环。按目标检查输入、镜头、碰撞、动画、存档与恢复、音画和 UI、目标硬件性能、打包版本与使用说明。不适用项可标 `not_applicable` 并说明依据，不能删掉难做的需求。

分别记录 `not_started / in_progress / blocked / failed / passed / needs_user_review / not_applicable`，按证据覆盖的范围给出结论。

- 模型/音视频生成成功，不等于资产达到游戏品质。
- Blender 检查或文件回读，不等于目标引擎/浏览器正确导入、材质和变形。
- 编辑器里看起来正常，不等于运行时交互正确。
- PIE 通过，不等于打包版本可用。
- Web开发服务器可玩，不等于正式构建的资源、输入、声音和存档都通过。
- 截图、合成测试或静态代码检查，不等于玩家体验和性能实测。

交付前按[验收与发布](references/quality-performance-release.md)检查当前构建，并按[收尾规则](references/project-operations.md)清理不再使用的临时文件。保留源工程、原始输入、合格资产、当前成品、必要证据和仍需返工缓存；明确剩余限制，不用“已生成”替代“已验收”。

## 调用示例

`$game-production-workflows 按我的规则做一个手机浏览器解谜游戏。用触屏跑完第一次解谜、走错和重试，再完成约定关卡并验证正式构建。`

`$game-production-workflows 接着这个 UE 工程修。切换场景后偶尔不能交互，先复现，再检查读档、跳过过场和输入恢复，保留现有镜头风格。`
