window.SB_VIEWS = window.SB_VIEWS || {};
window.SB_VIEWS["dashboard-view"] = {
  template: `
  <div>
    <div class="panel">
      <h2>总览</h2>
      <p class="lead">{{ meta.skeleton || "加载中…" }}</p>
      <div class="stats">
        <div class="stat" v-for="s in cards" :key="s.k" :class="{ bad: s.alert }"><b>{{ s.v }}</b><span>{{ s.l }}</span></div>
      </div>
    </div>
    <div class="panel" v-if="alerts.length">
      <h3>风险告警</h3>
      <p class="lead">来源后端 /api/compliance/*：低风险室外分区与受影响屏幕须抬风险后重新发布。</p>
      <table>
        <thead><tr><th>对象</th><th>分区</th><th>类型</th><th>风险</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="a in alerts" :key="a.key">
            <td>{{ a.name }}</td><td>{{ a.zone }}</td><td>{{ a.zone_type }}</td>
            <td>{{ a.risk_level }}</td>
            <td><span class="badge bad">{{ a.label }}</span></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
  data() { return { meta: {}, cards: [], alerts: [] }; },
  async mounted() {
    const [d, zones, screens] = await Promise.all([
      SB.api("/api/dashboard"),
      SB.api("/api/compliance/zones"),
      SB.api("/api/compliance/screens"),
    ]);
    this.meta = d;
    this.cards = [
      { k: "screens", l: "屏幕总数", v: d.screens },
      { k: "online", l: "在线屏幕", v: d.online_screens },
      { k: "assets", l: "可播素材", v: d.ready_assets },
      { k: "pubs", l: "正式发布", v: d.official_publications },
      { k: "shadows", l: "待升正影子", v: d.open_shadows },
      { k: "ov", l: "生效覆盖", v: d.active_overrides },
      { k: "risk_zones", l: "风险阻断分区", v: d.risk_blocked_zones, alert: d.risk_blocked_zones > 0 },
      { k: "gate_screens", l: "发布闸阻断屏幕", v: d.gate_blocked_screens, alert: d.gate_blocked_screens > 0 },
    ];
    const zAlerts = zones.items
      .filter(z => !z.compliant)
      .map(z => ({ key: "z" + z.zone_id, name: z.code + " " + z.title, zone: z.code, zone_type: z.zone_type_label || z.zone_type, risk_level: z.risk_level, label: "分区风险阻断" }));
    const sAlerts = screens.items
      .filter(s => !s.publishable && !s.compliant)
      .map(s => ({ key: "s" + s.screen_id, name: s.screen_code + " " + s.screen_title, zone: s.zone_code, zone_type: s.zone_type, risk_level: s.risk_level, label: "发布闸阻断" }));
    this.alerts = zAlerts.concat(sAlerts);
  }
};
