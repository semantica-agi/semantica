# 服务端自动落盘(断点 A 修复)实施计划

> **执行提示:** 按任务逐项实施,`- [ ]` 复选框跟踪进度。

**Goal:** 服务端 mutation 一律自动落盘(5s 防抖),消除「API 写入只存在内存、重启即蒸发」的持久化断点。

**Architecture:** 在既有 `install_mutation_bridge` 的 `on_mutation` 回调上追加防抖调度 — 全部 mutation 路径(实例 CRUD、规则 assert、导入)已被该 bridge 覆盖,一处挂载即全量生效。防抖到期后在事件循环内 `asyncio.to_thread` 调用既有的 `session.graph.save_to_file`(原子写),不阻塞 API。前端 8s 自动保存与手动保存保留为双保险。

**Tech Stack:** Python / FastAPI / 既有 ContextGraph.save_to_file(原子写已验证)。

**Spec:** 本次数据闭环审计结论(2026-11-26 对话)— 断点 A 实测:curl 直调 mutation 的数据只存服务内存,磁盘无痕、重启即失;根因是持久化仅由前端 8s 自动保存触发。

## Global Constraints

- 落盘必须走既有 `session.graph.save_to_file(path)`(原子:tempfile+replace+fsync),禁止新写序列化逻辑。
- 保存失败只记日志,不得抛出到 mutation 调用方、不得丢内存数据。
- 防抖窗口 5 秒;保存执行期间到达的新 mutation 必须在保存完成后补一次保存(dirty 标记)。
- 不改前端任何行为(8s 自动保存、手动保存保留)。
- 环境变量 `SEMANTICA_AUTOSAVE_SECONDS` 可覆盖延迟(默认 5.0);设为 `0` 关闭(供测试)。

## Review Focus

1. **并发竞态** — worker 线程的 on_mutation 与事件循环线程的保存回调并发:期望 = 保存期间的新变更触发补存,不丢、不死锁(测试:Task 2 步骤 4)。
2. **大图阻塞事件循环** — 序列化必须 `to_thread`,主线程不卡(测试:Task 2 步骤 4 计时)。
3. **静默失败** — save_to_file 抛异常(目标只读/磁盘满)必须留日志且内存数据完好(测试:Task 2 步骤 5)。
4. **无 source_path 的内存会话** — 跳过落盘,不报错(测试:Task 2 步骤 5)。

---

### Task 1: runtime.py 追加防抖自动落盘

**Files:**
- Modify: `semantica/explorer/runtime.py`(install_mutation_bridge 及其旁,约 +30 行)

**Interfaces:**
- Consumes: `session.graph.save_to_file(path)`(既有,原子)、`app.state.event_loop` / `app.state.ws_manager`(既有)、`on_mutation(event_type, entity_id, payload)`(既有回调签名)。
- Produces: mutation 后 5 秒自动调用 `session.graph.save_to_file(session.source_path)`;模块级 `_AUTOSAVE_DELAY_SECONDS = float(os.environ.get("SEMANTICA_AUTOSAVE_SECONDS", "5"))`。

- [ ] **Step 1: 实现(签名与挂载点固定,实现按下列要点)**

  在 `install_mutation_bridge` 内部、`session.graph.mutation_callback = on_mutation` 赋值前,定义防抖状态与两个函数(app/session 经闭包捕获):

  ```python
  autosave_state = {"handle": None, "saving": False, "dirty": False}

  def _schedule_autosave() -> None:
      if _AUTOSAVE_DELAY_SECONDS <= 0:
          return
      if autosave_state["saving"]:
          autosave_state["dirty"] = True
          return
      if loop is None or loop.is_closed():
          return
      if autosave_state["handle"] is not None:
          autosave_state["handle"].cancel()
      autosave_state["handle"] = loop.call_later(
          _AUTOSAVE_DELAY_SECONDS,
          lambda: asyncio.ensure_future(_run_autosave()),
      )

  async def _run_autosave() -> None:
      autosave_state["saving"] = True
      autosave_state["handle"] = None
      try:
          path = session.source_path
          if path:
              await asyncio.to_thread(session.graph.save_to_file, path)
              _logger.info("autosave: graph persisted to %s", path)
      except Exception:
          _logger.exception("autosave failed; in-memory graph intact, will retry on next mutation")
      finally:
          autosave_state["saving"] = False
          if autosave_state["dirty"]:
              autosave_state["dirty"] = False
              _schedule_autosave()
  ```

  在 `on_mutation` 末尾(既有 broadcast 逻辑之后,独立 try/except 包裹)调用 `_schedule_autosave()`。`_logger` 用模块内既有 logging getLogger 模式;`loop` 变量沿用 on_mutation 内既有的 `getattr(app.state, "event_loop", None)`(提到 install 函数顶部取一次即可,`ensure_future` 需在 loop 线程 — call_later 回调本就运行在 loop 线程,满足)。

- [ ] **Step 2: 验证 — mutation 自动落盘**

  重启后端后:

  ```bash
  curl -s -X POST http://127.0.0.1:8000/api/instances/node -H "Content-Type: application/json" \
    -d '{"id":"AUTOSAVE-PROBE","type":"Lot","content":"落盘探针"}'
  sleep 7
  python -c "import json; d=json.load(open('mes_investigation_graph.json',encoding='utf-8')); print('AUTOSAVE-PROBE' in [n['id'] for n in d['nodes']])"
  ```

  Expected: `True`(磁盘文件 6 秒内含探针节点)。

- [ ] **Step 3: 验证 — 无 required 字段的创建不再被历史状态拦截(回归)**

  ```bash
  curl -s -X POST http://127.0.0.1:8000/api/instances/node -H "Content-Type: application/json" \
    -d '{"id":"AUTOSAVE-PROBE-2","type":"Lot"}'
  ```

  Expected: HTTP 200(既有行为不受影响)。

- [ ] **Step 4: Commit**

  ```bash
  git add semantica/explorer/runtime.py
  git commit -m "feat(explorer): server-side debounced autosave on every mutation (断点A)"
  ```

### Task 2: 断点收尾与文档

**Files:**
- Modify: `docs/rules-design.md`(审计结论附记)

- [ ] **Step 1: 清理探针数据** — `DELETE /api/instances/node/AUTOSAVE-PROBE`、`AUTOSAVE-PROBE-2` → save → 磁盘 44/57。

- [ ] **Step 2: 审计结论落档** — 在 `docs/rules-design.md` 末尾追加「数据闭环审计(2026-11-26)」小节:断点 A(已修)、断点 B(长驻进程校验漂移,重启即愈,挂账)、逐步证据索引。

- [ ] **Step 3: Commit**

  ```bash
  git add docs/rules-design.md
  git commit -m "docs: 数据闭环审计结论与断点清单"
  ```

---

## 不做(YAGNI)

- 独立「查看态」表单、保存前 diff 确认、多副本落盘策略、写盘失败的退避重试(首版:失败记日志,下次 mutation 再触发即自然重试)。
