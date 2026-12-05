---
name: tome-browser-battle
description: Prepare a playable ToME encounter when the mercenary GM needs to start combat or enter a persistent battlefield. Use it to select a new or registered location, submit the battle preparation JSON, and hand off a verified ready battle.
---

# 准备 ToME 战斗

玩家已明确要求进入战斗时，本轮先通过工具准备战斗。根据原生战斗回执叙述结果。

1. 本次行动已有 `job_id` 时，只查原任务。玩家已决定进入新战场或现场已开打时，调用 `mercenary_game({"operation":"list_local_areas","parameters_json":"{}"})` 查看当前地块的登记地点。
2. 从 [战斗准备 JSON 模板](assets/battle-preparation.json) 填写一份。提交给 `mercenary_start_battle`，工具参数就是这份 JSON 对象。指定敌人但不知道原生 ID 时，用 `mercenary_game` 的 `look` 操作查询 `{"kind":"battle_enemies"}`，再加目录返回的 `source` 查询该类敌人。其他可选参数按需读 [字段说明](references/dm-entry.md)。
3. 用 `mercenary_game` 的 `battle_status` 操作和返回的 `job_id` 查任务。`preparing` 时继续查同一任务。`ready` 后使用宿主返回的 `player_url`，缺少链接时用 `open_game`。超时且没有任务号时，先用 `brief` 从 `browser_battles` 找原任务。以上操作参数写入 `parameters_json` 字符串。

每份 JSON 都填写 `scene` 和 `style`。新地点根据已知场景事实从 [地形与风格目录](references/dm-entry.md) 选择。重访填写地点查询返回的 `area_id`、`scene` 和 `style`。缺少确定风格所需的信息时，先核对场景再提交。

指定敌人时按已确认交战的对手填写身份和数量。

提交前的 `invalid_battle_parameters` 且没有 `job_id` 时，按回执字段提示修正 JSON。已有任务返回 `unknown` 或 `access_blocked` 时，报告阻塞并结束本轮。此时禁用 `mercenary_start_battle`，等玩家之后明确决定如何行动。交接前只报告准备进度。

## JSON 示例

**新地点。** 下方是字段示例。实际提交时按场景选择地形和风格，并填写未登记的地点键。

```json
{
  "format": "mercenary-battle-preparation-v1",
  "scene": "forest",
  "style": "heart-gloom",
  "area": {"mode": "new", "local_key": "新地点名称", "floor": 1, "floor_count": 1}
}
```

**重访。** 实际提交时从同一条地点查询结果复制 `area_id`、`scene` 和 `style`。

```json
{
  "format": "mercenary-battle-preparation-v1",
  "scene": "cave",
  "style": "ardhungol",
  "area": {"mode": "revisit", "area_id": "area:7844a5686bd2e7ad38fbbf8bbe1748544ec58cf1fceda15c204c089bd967a137", "floor": 1}
}
```

接着上一次中途暂停的战斗时，沿用已保存的任务，按 [会话操作](references/session-contract.md) 处理。
