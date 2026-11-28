window.SB_VIEWS = window.SB_VIEWS || {};
window.SB_VIEWS["zones-view"] = {
  template: `
  <div>
    <div class="panel">
      <h2>楼宇分区</h2>
      <p class="lead">分区约束风险等级与可发布屏幕范围。室外风险不得低于三级，低于则整笔拒写。</p>
      <div class="row-form">
        <input v-model="form.code" placeholder="编码" />
        <input v-model="form.title" placeholder="标题" />
        <select v-model="form.zone_type">
          <option value="lobby">大堂</option>
          <option value="elevator">电梯厅</option>
          <option value="corridor">走廊</option>
          <option value="meeting">会议室</option>
          <option value="outdoor">室外</option>
        </select>
        <input v-model.number="form.risk_level" type="number" min="1" max="5" placeholder="风险" />
        <button class="primary" @click="create">新建分区</button>
      </div>
      <p class="hint">室外分区风险须 ≥ 3；低于三级的提交会被整笔拒写（分区正式册零增）。</p>
      <p class="err" v-if="error">{{ error }}</p>
      <p v-if="msg" class="ok">{{ msg }}</p>
    </div>
    <div class="panel">
      <h3>分区合规灯</h3>
      <p class="lead">灯色取自后端 /api/compliance/zones，与分区创建口、发布闸共用同一「类型 × 风险」口径。</p>
      <table>
        <thead><tr><th>编码</th><th>标题</th><th>类型</th><th>风险</th><th>合规灯</th><th>说明</th><th>楼层</th></tr></thead>
        <tbody>
          <tr v-for="z in items" :key="z.id">
            <td>{{ z.code }}</td><td>{{ z.title }}</td><td>{{ z.zone_type_label }}</td>
            <td>{{ z.risk_label }}</td>
            <td><span class="badge" :class="z.compliant ? '' : 'bad'">{{ z.compliant ? "合规" : "阻断" }}</span></td>
            <td>{{ z.reason }}</td>
            <td>{{ z.floor_label || "—" }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
  data() { return { items: [], error: "", msg: "", form: { code: "", title: "", zone_type: "lobby", risk_level: 2 } }; },
  async mounted() { await this.reload(); },
  methods: {
    async reload() {
      const [zones, lamps] = await Promise.all([
        SB.api("/api/zones"),
        SB.api("/api/compliance/zones"),
      ]);
      const byId = {};
      lamps.items.forEach(l => { byId[l.zone_id] = l; });
      this.items = zones.items.map(z => Object.assign({}, z, byId[z.id] || { compliant: true, reason: "" }));
    },
    async create() {
      this.error = ""; this.msg = "";
      try {
        await SB.api("/api/zones", { method: "POST", body: JSON.stringify(this.form) });
        this.msg = "分区已创建";
        this.form.code = ""; this.form.title = "";
        await this.reload();
      } catch (e) {
        this.error = e.message;
      }
    }
  }
};
