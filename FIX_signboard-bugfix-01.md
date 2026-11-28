# 修复说明 · signboard-bugfix-01

**缺陷标题：室外分区创建跳过风险下限**
**案签：分区风险埋雷案**
**类目：应用开发 · 全栈开发**
**账号登录：保持（admin / writer / viewer 三账号与角色均未放宽，见 `backend/auth.py` 未改）**

---

## 一、正确性口径（择一，已封死，禁止混用）

本次缺陷只走 **甲路径**，不采用乙路径，不做折中双清：

> **甲路径**：分区类型为 `outdoor` 且风险等级低于三级时，创建请求**整笔拒写**；
> `zones` 正式分区册**零增**，`change_history` 不写、无「创建成功」审计。
> 抬到三级（含）以上方可创建。

乙路径（低风险室外只进影子分区草案、正式零改、待抬风险再升正）**未实现**，也不与该缺陷混用。

### 为什么选甲

- 缺陷本质是「创建口缺下限校验」，不是「发布路径选择」。分区是发布的上游主数据，
  脏分区一旦进正式册，下游发布闸只能被动读取，只能靠事后拦截。
- 甲路径在**写入口一刀封死**，正式册从源头零污染，跨表账实最干净；
  乙路径会把脏数据挪进「影子分区草案」，需要新增影子分区表/升正流程，扩大面且留下半成品态。
- 与完成定义完全一致：**室外风险 < 3 拒建；抬到 3 才可建；争用败方不得写正式。**

### 发布闸的读侧守卫（不与甲乙混用）

发布闸 `assert_zone_risk_for_outdoor` 在 `publish_svc._assert_screen_zone_risk` 中
按**库内分区快照**联检「分区类型 × 风险」，**不信任请求体自报字段**（`risk_level` / `compliant` / `zone_risk_ok` 一律忽略）。
对缺陷期遗留的低风险室外分区，甲/乙两条发布路径（`/api/publish/official`、
`/api/publish/shadow`、`/api/publish/shadow/{id}/promote`）**都拒绝上屏**，防止「已存在即合规」的假绿。
这是发布读侧的合规守卫，不是对发布路径甲乙的口径选择，二者不冲突、不混用。

---

## 二、埋雷点与修法

| 位置 | 埋雷 | 修复 |
|---|---|---|
| `backend/policies.py` | `assert_zone_risk_for_outdoor` 空跑（直接 `return`） | 室外且风险 < 3 → `HTTPException(400)`；导出 `OUTDOOR_RISK_FLOOR = 3` |
| `backend/zones_svc.py` | 创建口把 `assert_zone_risk_for_outdoor` 注释掉 | 恢复联检，并与落库放**同一事务**；失败整笔回滚 |
| `backend/publish_svc.py` | 发布闸不读分区风险 | `_load_refs` 内联检屏幕所属分区「类型 × 风险」 |
| `backend/locks.py` | `acquire` 先读后 upsert（TOCTOU），并发可双成 | 改为单条**条件 upsert 原子抢占**，抢不到 409 |
| `backend/audit_svc.py` | 审计/历史各自开连接提交，无法与分区落库同事务 | `write_audit` / `write_history` 支持传入 `conn`，参与调用方事务 |
| `backend/compliance_svc.py`（新增） | 缺陷侧「假灯」曾靠页角标糊弄 | **假灯另挂服务**：`/api/compliance/{zones,screens,summary}` 统一「类型 × 风险」判定，页面只消费 |

### 跨表账实（同事务）

创建成功时，在同一连接、同一事务内完成：

1. 分区类型 × 风险联检（失败即抛）；
2. `INSERT zones`；
3. `INSERT change_history`（`zone` / `create`）；
4. `INSERT audit_log`（`zone.create`）；
5. 一次 `commit`。

任一步失败 → `rollback`，正式分区册零增。

---

## 三、争用位「分区创建风险互斥」

- 互斥 key 常量：`ZONE_RISK_MUTEX = "分区创建风险互斥"`（`backend/zones_svc.py`）。
- 持有者按**单次创建请求**区分（`zone-create:<user>:<uuid>`），同账号、同会话并发也真争用。
- **争用**：抢不到互斥位 → 只留 `audit_log.action = zone.create_contended`，返回 409，**不写正式分区**。
- **取舍**：通过互斥但风险下限拒写 → 留 `audit_log.action = zone.create_rejected`（`reason=outdoor_risk_floor`），返回 400。
- 争用痕与取舍痕**分写**，互不冒充，也不伪造 `zone.create` 成功。

---

## 四、三红（先见红，后改）

| 顺序 | 测试文件 | 见红内容（修复前） |
|---|---|---|
| 甲 | `tests/bug_zone_risk_red.py` | 室外风险 2 / 缺省 2 / 风险 1 均返回 200 且正式册 +1 |
| 乙 | `tests/bug_zone_gate_mirage.py` | 低风险室外屏 official / shadow / promote / 自报字段四条路径均放行（假绿） |
| 争用 | `tests/bug_zone_race.py` | 败方未留争用痕、拒写后互斥位不释放 |

三份测试在**未改任何 `backend/` 代码**时逐一见红后，才动服务。

---

## 五、锁压脚本

`scripts/duel_zone_risk_pack.py`（`duel_zone_risk_pack`）：
并发双会话抢「分区创建风险互斥」，穿插低风险室外拒写，校验
`double_success / ledger_mismatch / missing_contention_trace / low_risk_leaks / mismatched_ok` 全为 0。

```bash
PYTHONPATH=backend python3 scripts/duel_zone_risk_pack.py --rounds 100 --workers 4
python3 -m pytest tests/test_duel_zone_risk_pack.py
```

> 注：默认使用 `/tmp` 下隔离临时库；不要指向种子 `data/app.db`（容器内为只读属主）。

---

## 六、页面（逐页核对）

| 页面 | 改动 |
|---|---|
| 总览页 `dashboard_view.js` | 新增「风险阻断分区 / 发布闸阻断屏幕」统计与风险告警，均取 `/api/compliance/*` |
| 分区页 `zones_view.js` | 「分区合规灯」表，灯色取 `/api/compliance/zones`；拒写显示后端 400 文案 |
| 屏幕页 `screens_view.js` | 新增「发布闸灯」列 |
| 发布上屏页 `publish_view.js` | 「发布闸灯」面板，随选中屏幕刷新 |
| 变更历史页 `history_view.js` | 无需改动，创建/拒写痕迹经同事务 history/audit 可追溯 |

**禁止空改色**：灯色全部由后端合规服务驱动，前端不做本地判定。

---

## 七、完成定义自检

- [x] 室外风险低于三级拒建（400，正式册零增）
- [x] 抬到三级后才可建（200，三表同事务各 +1）
- [x] 争用败方不得写正式（只留争用痕）
- [x] 失败测甲 / 失败测乙 / 争用失败测三红先见红
- [x] 账号登录保持
- [x] 假灯另挂服务（`compliance_svc`），未单点删行救齐

---

## 八、重建防回退（生成器同步）

仓库的 `scripts/_build_signboard_*.py` 是这些文件的**生成源头**。若只改 `backend/` 而不改生成器，
一次 `python scripts/_run_build_signboard.py` 就会把修复冲掉（风险闸会回来，但互斥/同事务/发布读侧闸/合规服务全丢）。

已把以下常量同步为修复后的实际源码，并在临时副本中重建验证「生成产物 == 修复源码」：

- `_build_signboard_svc.py`：`POLICIES` / `LOCKS` / `AUDIT` / 新增 `COMPLIANCE`
- `_build_signboard_biz.py`：`ZONES` / `DASHBOARD`
- `_build_signboard_write.py`：`PUBLISH` / `APP`
- `_build_signboard_front.py`：`dashboard_view.js` / `zones_view.js` / `screens_view.js` / `publish_view.js`
- `_run_build_signboard.py`：写出 `backend/compliance_svc.py`

验证：`cp -r` 到临时目录重建后，上述后端文件与视图文件与 `backend/`、`frontend/js/views/` 逐字一致（忽略 CRLF）；
补入新测试后重建树 `36 passed`。

> 注：`frontend/index.html` 与 `frontend/css/app.css` 相对生成器早有手工漂移（字体、vue 本地化、缓存版本），
> 该漂移与本案无关，未强行回灌生成器，避免牵连无关改动。
