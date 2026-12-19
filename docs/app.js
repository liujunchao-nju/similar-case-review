"use strict";
const el = id => document.getElementById(id);
const put = (tag, parent, text = "") => {
  const item = document.createElement(tag);
  item.textContent = text;
  parent.append(item);
  return item;
};
const defaults = {topics: 0, limit: 4, cut: 8};
const options = {...defaults};
function buttons(group, labels, values, update) {
  labels.forEach((label, i) => {
    const b = put("button", el(group), label);
    b.onclick = () => {
      options[group] = values[i];
      if (group === "topics") {
        el("unknown").checked = false;
        el("run").value = "auto";
      }
      update();
    };
    b.dataset.value = values[i];
  });
}
function mark(group) {
  for (const b of el(group).children)
    b.setAttribute("aria-pressed", String(+b.dataset.value === options[group]));
}
function render() {
  mark("topics");
  mark("limit");
  const {topics, limit} = options;
  const q = lab.cards[topics];
  const unknown = el("unknown").checked;
  const scenario = el("run").value;
  const auto = scenario === "auto";
  const rows = auto ? (unknown ? q.unknown : q.rows).slice(0, limit) : [];
  const state = auto ? q.states[+unknown][limit - 1] : scenario;
  el("question").textContent = q.text;
  el("tags").textContent = [q.relation, q.issue, unknown ? "状态待核" : q.fact].join(" · ");
  el("door").style.opacity = unknown ? ".25" : "1";
  el("door").querySelector("path").setAttribute("d", q.fact === "未锁"
    ? "M114 67v-6a5 5 0 0 1 10 0" : "M114 67v-4a4.5 4.5 0 0 1 9 0v4");
  const box = el("summary");
  box.className = state === "direct" ? "" : "warn";
  const direct = rows.filter(r => r[2] === "直接").map(r => r[0]);
  box.textContent = direct.length ? "直接对应的记录　" + direct.join("、") : lab.states[state];
  if (auto) {
    const missing = q.expected.filter(id => !rows.some(r => r[0] === id));
    put("small", box, unknown ? "柜门状态未知，暂不按原题预设目标评分。" :
      "已检出 " + rows.length + " 条，" + (missing.length
      ? "未进入候选的目标为 " + missing.join("、") : "全部预设目标已进入候选。"));
  }
  const scored = auto && !unknown;
  el("download").hidden = !scored;
  el("metrics").replaceChildren();
  if (scored) {
    const ranked = rows.map(row => row[0]);
    const hits = ranked.filter(id => q.expected.includes(id));
    const lost = hits.filter(id => !direct.includes(id));
    const rr = hits.length ? 1 / (ranked.indexOf(hits[0]) + 1) : 0;
    put("strong", el("metrics"), "目标召回 " + hits.length + "/" + q.expected.length
      + "　前 " + limit + " 位查准 " + hits.length + "/" + limit + "　首个目标排名倒数 " + rr.toFixed(3));
    put("small", el("metrics"), "已检出，但复核后未列为直接对应的目标有 " + (lost.join("、") || "0 条")
      + "。只计算这道虚构题，空位按未命中计。");
    el("download").onclick = () => {
      const run = {question:q.id, k:limit, expected:q.expected, ranked, direct};
      const blob = new Blob([JSON.stringify(run, null, 2)], {type:"application/json"});
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = q.id + "-top" + limit + ".json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    };
  } else {
    el("download").onclick = null;
    el("metrics").textContent = "模拟状态或事实不足时暂停评分和导出。";
  }
  el("results").replaceChildren();
  for (const [id, score, grade, reason] of rows) {
    const record = lab.cases[id];
    const detail = put("details", el("results"));
    const header = put("summary", detail);
    put("b", header, id);
    const line = put("span", header, record.text);
    put("small", line, score + " 个相同字对");
    put("em", header, grade).dataset.grade = grade;
    put("p", detail, [record.relation, record.issue, record.fact].join(" · ") + "。"
      + reason + (grade === "直接" ? "" : "。参考要点：" + record.point));
  }
}
function plot() {
  mark("cut");
  const kind = el("kind").value;
  el("bars").replaceChildren();
  const counts = Object.entries(lab.stats).map(([name, groups]) => {
    const stats = groups[kind];
    const n = stats.hits[options.cut];
    const bar = put("div", el("bars"));
    bar.className = "bar";
    put("span", bar, name);
    put("i", put("div", bar)).style.width = (100 * n / stats.n) + "%";
    put("b", bar, n + "/" + stats.n);
    return n;
  });
  const delta = counts[1] - counts[0];
  el("analysis").textContent = "每类看前 " + options.cut + " 条时，" +
    (delta ? "分字段加权比等权" + (delta > 0 ? "多" : "少") + "命中 " + Math.abs(delta) + " 题。" :
    "两种排序命中题数相同，具体名次仍可能不同。");
}
buttons("topics", ["原始提问", "换个说法", "门没锁上", "改争单价"], [0, 1, 2, 3], render);
buttons("limit", [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6], render);
buttons("cut", [1, 3, 8, 10, 20, 30, 60].map(k => "前 " + k), [1, 3, 8, 10, 20, 30, 60], plot);
for (const label of Object.keys(lab.stats["等权"])) put("option", el("kind"), label);
el("kind").value = "合计";
el("kind").onchange = plot;
el("run").onchange = el("unknown").onchange = render;
el("reset").onclick = () => {
  options.topics = defaults.topics;
  options.limit = defaults.limit;
  el("unknown").checked = false;
  el("run").value = "auto";
  render();
};
render();
plot();
