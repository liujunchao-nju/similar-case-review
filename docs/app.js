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
let expanded = false;
function compareQuestions(limit) {
  const panel = el("pair");
  put("strong",panel,"只换问法，其他事实相同");
  for (const [i,card] of lab.cards.slice(0,2).entries()) {
    const ids = card.rows.slice(0,limit).map(r=>r[0]);
    const hits = ids.filter(id=>card.expected.includes(id));
    const line=put("div",panel);
    put("b",line,i===0?"原始提问":"换个说法");
    put("span",line,ids.join(" › ") || "无候选");
    put("span",line,"命中 "+hits.length+"/"+card.expected.length);
  }
  put("small",panel,"两题预设目标相同。排序只用相邻字对，预设目标只参与事后评分。");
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
  const original = rows.filter(r => r[2] === "直接").map(r => r[0]);
  const canOmit = auto && !unknown && original.length > 0;
  el("omitOption").hidden = !canOmit;
  if (!canOmit) el("omit").checked = false;
  const omit = canOmit && el("omit").checked;
  const direct = omit ? original.slice(1) : original;
  el("pair").replaceChildren();
  if (auto && !unknown && topics < 2) compareQuestions(limit);
  el("expandReasons").disabled = !rows.length;
  box.textContent = direct.length ? "直接对应的记录　" + direct.join("、") : lab.states[state];
  if (omit) {
    box.className = "warn";
    box.textContent = "模拟漏列 " + original[0] + " · 报告列入 " + (direct.join("、") || "无");
  }
  if (auto) {
    const missing = q.expected.filter(id => !rows.some(r => r[0] === id));
    put("small", box, unknown ? "柜门状态未知，暂不按原题预设目标评分。" :
      "已检出 " + rows.length + " 条，" + (missing.length
      ? "未进入候选的目标为 " + missing.join("、") : "全部预设目标已进入候选。"));
  }
  const scored = auto && !unknown;
  el("download").hidden = el("download").disabled = !scored;
  el("metrics").replaceChildren();
  if (scored) {
    const ranked = rows.map(row => row[0]);
    const hits = ranked.filter(id => q.expected.includes(id));
    const lost = hits.filter(id => !direct.includes(id));
    const rank = hits.length ? ranked.indexOf(hits[0]) + 1 : null;
    put("strong", el("metrics"), "目标召回 " + hits.length + "/" + q.expected.length
      + "　前 " + limit + " 位查准 " + hits.length + "/" + limit + "　首个目标 " + (rank ? "第 "+rank+" 名" : "未进入候选"));
    put("small", el("metrics"), "已检出，但复核后未列为直接对应的目标有 " + (lost.join("、") || "0 条")
      + "。只计算这道虚构题，空位按未命中计。");
    el("download").onclick = () => {
      const run = {question:q.id, k:limit, expected:q.expected, ranked, direct,
        simulatedOmission:omit ? original[0] : null,
        decisions:rows.map(([id,score,grade,reason],i)=>({
          rank:i+1, id, score, expected:q.expected.includes(id), grade, reason, included:direct.includes(id)
        }))};
      const blob = new Blob([JSON.stringify(run, null, 2)], {type:"application/json"});
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = q.id + "-top" + limit + (omit?"-omitted":"") + ".json";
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
    detail.open = expanded;
    const header = put("summary", detail);
    put("b", header, id);
    const line = put("span", header, record.text);
    const rank = rows.findIndex(row=>row[0]===id)+1;
    put("small", line, "第 "+rank+" 名 · "+score+" 个相同字对"
      + (scored ? (q.expected.includes(id) ? " · 预设目标" : " · 非目标") : "")
      + (omit && id===original[0] ? " · 模拟漏列" : ""));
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
el("omit").onchange=render;
el("expandReasons").onclick=()=>{
  expanded = !expanded;
  el("expandReasons").textContent=expanded?"收起全部复核依据":"展开全部复核依据";
  el("expandReasons").setAttribute("aria-expanded",String(expanded));
  for (const d of el("results").children) d.open=expanded;
};
function changeCase() {el("omit").checked=false;render();}
buttons("topics", ["原始提问", "换个说法", "门没锁上", "改争单价"], [0, 1, 2, 3], changeCase);
buttons("limit", [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6], changeCase);
buttons("cut", [1, 3, 8, 10, 20, 30, 60].map(k => "前 " + k), [1, 3, 8, 10, 20, 30, 60], plot);
for (const label of Object.keys(lab.stats["等权"])) put("option", el("kind"), label);
el("kind").value = "合计";
el("kind").onchange = plot;
el("run").onchange = el("unknown").onchange = render;
el("reset").onclick = () => {
  el("omit").checked=false;
  if (expanded) {expanded=false;el("expandReasons").textContent="展开全部复核依据";el("expandReasons").setAttribute("aria-expanded","false");}
  options.topics = defaults.topics;
  options.limit = defaults.limit;
  el("unknown").checked = false;
  el("run").value = "auto";
  render();
};
if (new URLSearchParams(location.search).get("demo")==="compare") {
  options.topics=1;
  options.limit=3;
}
render();
plot();
