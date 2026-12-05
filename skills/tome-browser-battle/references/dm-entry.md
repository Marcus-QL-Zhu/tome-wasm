# 战斗准备 JSON 字段

场地确认后，将该 JSON 对象直接作为 `mercenary_start_battle` 的参数。宿主从当前跑团存档取得小队成员、地块、等级映射和种子。字段以工具公布的 JSON schema 为准。省略用不到的可选字段。

## 地点和楼层

| 字段 | 怎么填 |
| --- | --- |
| `format` | 必填，固定为 `mercenary-battle-preparation-v1`。 |
| `area.mode` | 必填。新地点填 `new`，返回登记过的同一地点填 `revisit`。先看发生地点，再选择地形。 |
| `area.local_key` | 新地点必填。为当前地块内的具体位置写一个稳定、未登记的名称。不同战场使用不同地点键。 |
| `area.area_id` | 重访必填。原样复制 `mercenary_game` 的 `list_local_areas` 操作返回的对应 ID。 |
| `area.floor` | 必填，起始或目标楼层，使用 1 至 20 的整数。单层地面填 1。 |
| `area.floor_count` | 只在新地点填写。省略为 1。范围 1 至 20，且不小于 `floor`。 |

宿主会拒绝用 `new` 重用已登记的键。若已明确知道是同一地点，才改用 `revisit`。切换地形不会改变地点身份。

## 地形和风格

`scene` 和 `style` 均必填。新地点根据场景事实选择。重访复制地点查询返回的两个值。

| `scene` | 用途 | `style` 可选值 |
| --- | --- | --- |
| `forest` | 林地 | `old-forest`、`norgos-lair`、`heart-gloom` |
| `wild` | 聚落外的山地或旷野 | `daikara`、`eruan` |
| `cave` | 洞窟 | `scintillating-caves`、`ardhungol`、`ritch-tunnels` |
| `dungeon` | 地牢 | `ruins-kor-pul`、`dreadfell`、`ancient-elven-ruins`、`maze` |
| `camp` | 据点 | `rhaloren-camp` |
| `town` | 聚落内的室外地形 | `streets` |
| `indoor` | 室内单间 | `room` |

`daikara` 是山地风格，`eruan` 是荒漠风格。地图尺寸由地形和风格决定。只有地点查询返回 `legacy` 时，重访才填写 `legacy`，表示载入既有旧格式地图。

## 指定对手

`difficulty` 可选，填 `easy`、`normal` 或 `hard`，默认 `normal`。`specified_enemies` 可省略或填空数组。需要出现具体剧情对手时，在同一份 JSON 里列出他们，数量合计最多 5 名。

- `enemy_id` 用 `mercenary_game` 的 `look` 操作查询 `{"kind":"battle_enemies"}` 查看来源，加 `source` 查看该来源的 ID。
- `person_id` 用世界查询已确认的角色 ID。已有原生绑定时填写该角色 ID。首次生成该角色的原生单位时，同时提供合法 `enemy_id`。同一角色在一份请求中出现一次，`count` 为 1。
- `count` 默认 1。`difficulty` 可在单个对手条目中覆盖整场难度。
- `same_room` 默认 `true`。填 `false` 表示放在其他房间；无房间时代表与全小队每名在场成员距离都超过 10 格。无房间时 `true` 代表与操控角色距离不超过 10 格。

## 临时随机首领

只在明确需要生成随机首领时填写 `random_boss`。使用 `new`，从第 1 层进入，首领安排在最深层。`random_boss.enemy_id` 填原生敌人基础类型。需要首领掉落特定剧情遗物时，可附 `reward`，其中 `prototype` 填已核实的原生物件原型，`name` 填物件名。
