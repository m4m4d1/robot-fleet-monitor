// Warehouse Robot Fleet Monitor dashboard. Talks to the API; when there is no API
// (the GitHub Pages demo) it reads the same responses from data/demo.json.
(function () {
  "use strict";
  var root = document.documentElement;
  var demo = null;
  var selected = null;
  var chart = null, queueChart = null;
  var robotsCache = [];

  // ---- language ---------------------------------------------------------
  try {
    var saved = localStorage.getItem("lang") || ((navigator.language || "").slice(0, 2) === "id" ? "id" : "en");
    root.dataset.lang = saved;
  } catch (e) {}
  document.querySelector(".lang").addEventListener("click", function () {
    root.dataset.lang = root.dataset.lang === "en" ? "id" : "en";
    try { localStorage.setItem("lang", root.dataset.lang); } catch (e) {}
    refresh();  // chart labels follow the language
  });

  function esc(s) { var d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; }
  function t(en, id) { return '<span class="t-en">' + esc(en) + '</span><span class="t-id">' + esc(id) + "</span>"; }
  function fmt(v, digits) { return v == null ? "–" : Number(v).toFixed(digits == null ? 1 : digits); }
  function css(name) { return getComputedStyle(root).getPropertyValue(name).trim(); }
  function time(s) {
    return new Date(s).toLocaleTimeString(root.dataset.lang === "id" ? "id-ID" : "en-GB", { hour: "2-digit", minute: "2-digit" });
  }

  // ---- data -------------------------------------------------------------
  async function api(path) {
    if (!demo) {
      try {
        var res = await fetch("api/" + path);
        if (res.ok && (res.headers.get("content-type") || "").indexOf("json") !== -1) return res.json();
      } catch (e) {}
      var file = await fetch("data/demo.json");
      demo = await file.json();
      document.body.classList.add("is-demo");
    }
    return demo.api[path];
  }

  var STATES = {
    idle: ["Idle", "Menganggur"], moving: ["Moving", "Bergerak"], picking: ["Picking", "Mengambil"],
    charging: ["Charging", "Mengisi daya"], error: ["Error", "Galat"]
  };
  var FLAGS = {
    error: ["error", "galat"], low_battery: ["low battery", "baterai rendah"],
    critical_battery: ["battery critical", "baterai kritis"], stuck: ["stuck", "macet"], offline: ["offline", "tidak melapor"]
  };

  // ---- rendering --------------------------------------------------------
  function stateTag(state) {
    return state ? '<span class="status st-' + state + '">' + t(STATES[state][0], STATES[state][1]) + "</span>" : "–";
  }
  function battery(v) {
    if (v == null) return "–";
    var cls = v < 10 ? " critical" : v < 20 ? " low" : "";
    return '<span class="battery' + cls + '"><i style="--lvl:' + Math.max(0, Math.min(100, v)) + '%"></i>' + fmt(v, 0) + "%</span>";
  }
  function flagTags(flags) {
    return (flags || []).map(function (f) { return '<span class="flag">' + t(FLAGS[f][0], FLAGS[f][1]) + "</span>"; }).join("");
  }

  function renderKpis(s) {
    var items = [
      ["var(--moving)", s.working + "/" + s.robots, "Robots working", "Robot bekerja"],
      ["var(--charging)", s.state_counts.charging, "Charging", "Mengisi daya"],
      ["var(--error)", s.state_counts.error, "In error", "Galat"],
      ["var(--picking)", s.tasks_done_1h, "Tasks done (1 h)", "Tugas selesai (1 jam)"],
      [s.queued > 30 || s.oldest_wait_minutes > 10 ? "var(--charging)" : "var(--accent)",
        s.queued + " · " + fmt(s.oldest_wait_minutes, 0) + "′", "Queued · oldest wait", "Antre · tunggu terlama"],
      ["var(--muted)", fmt(s.utilisation_24h, 0) + "%", "Utilisation (24 h)", "Utilisasi (24 jam)"]
    ];
    document.getElementById("kpis").innerHTML = items.map(function (k) {
      return '<div class="kpi" style="--c:' + k[0] + '"><b>' + esc(k[1]) + "</b><span>" + t(k[2], k[3]) + "</span></div>";
    }).join("");
  }

  function renderTable(robots) {
    document.getElementById("robot-rows").innerHTML = robots.map(function (r) {
      var l = r.latest || {};
      return '<tr data-id="' + esc(r.id) + '"' + (r.id === selected ? ' class="selected"' : "") + ">" +
        '<td><b class="mono">' + esc(r.id) + '</b> <span class="muted small">' + esc(r.model) + "</span></td>" +
        "<td>" + stateTag(r.state) + flagTags(r.flags.filter(function (f) { return f !== "error"; })) + "</td>" +
        "<td>" + battery(l.battery) + '</td><td class="mono">' + esc(l.task_id || "–") + "</td>" +
        '<td class="num">' + r.tasks_done + '</td><td class="num">' + fmt(r.utilisation, 0) + "%</td></tr>";
    }).join("");
  }

  async function renderDetail(robot) {
    var l = robot.latest || {};
    document.getElementById("d-name").textContent = robot.id;
    document.getElementById("d-where").innerHTML = esc(robot.model) + " · " +
      t("position ", "posisi ") + "x " + fmt(l.x) + " m, y " + fmt(l.y) + " m";
    document.getElementById("d-status").innerHTML = stateTag(robot.state) + flagTags(robot.flags);
    document.getElementById("d-battery").textContent = l.battery == null ? "–" : fmt(l.battery, 0) + "%";
    document.getElementById("d-flags").innerHTML = robot.error ?
      '<div class="banner"><b class="mono">' + esc(robot.error.code) + "</b> " + t(robot.error.en, robot.error.id) + "</div>" :
      robot.stuck_minutes >= 3 ? '<div class="banner">' + t("Not advancing for ", "Tidak bergerak maju selama ") + fmt(robot.stuck_minutes) +
      t(" minutes", " menit") + "</div>" : "";

    var detail = await api("robots/" + robot.id) || robot;
    var task = detail.task;
    var params = [
      [t("Current task", "Tugas saat ini"), task ? esc(task.id) : "–", task ? esc(task.source + " → " + task.dest) : ""],
      [t("Tasks done", "Tugas selesai"), robot.tasks_done, t("last 24 h", "24 jam terakhir")],
      [t("Utilisation", "Utilisasi"), fmt(robot.utilisation, 0) + "%", t("moving or picking", "bergerak atau mengambil")],
      [t("Battery health", "Kesehatan baterai"), fmt(robot.battery_health * 100, 0) + "%", robot.battery_health < 1 ? t("worn", "aus") : ""],
      [t("Stuck for", "Macet selama"), fmt(robot.stuck_minutes) + " min", ""],
      [t("Last report", "Laporan terakhir"), l.timestamp ? esc(time(l.timestamp)) : "–", ""]
    ];
    document.getElementById("d-params").innerHTML = params.map(function (p) {
      return '<div class="param"><span>' + p[0] + "</span><b>" + p[1] + "</b> <small>" + p[2] + "</small></div>";
    }).join("");

    var history = await api("robots/" + robot.id + "/history?hours=24") || [];
    var colors = {};
    Object.keys(STATES).forEach(function (k) { colors[k] = css("--" + k); });
    var lang = root.dataset.lang;
    if (chart) chart.destroy();
    chart = new window.Chart(document.getElementById("d-chart"), {
      type: "line",
      data: {
        labels: history.map(function (h) { return time(h.timestamp); }),
        datasets: [{
          label: lang === "id" ? "Baterai % (warna = status)" : "Battery % (colour = state)",
          data: history.map(function (h) { return h.battery; }),
          borderWidth: 2, pointRadius: 0, tension: 0.2, borderColor: css("--muted"),
          segment: { borderColor: function (ctx) { var h = history[ctx.p0DataIndex]; return h ? colors[h.state] : undefined; } }
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { labels: { boxWidth: 12, color: css("--muted") } },
          tooltip: { callbacks: { afterLabel: function (ctx) { var s = history[ctx.dataIndex].state; return STATES[s][lang === "id" ? 1 : 0]; } } }
        },
        scales: {
          x: { ticks: { maxTicksLimit: 8, color: css("--muted") }, grid: { display: false } },
          y: { min: 0, max: 100, ticks: { color: css("--muted") }, grid: { color: css("--line") } }
        }
      }
    });
  }

  function renderTasks(tasks) {
    var queued = tasks.filter(function (x) { return x.status === "queued"; }).length;
    document.getElementById("queue-count").innerHTML = queued + t(" waiting · ", " menunggu · ") + (tasks.length - queued) + t(" in progress", " berjalan");
    document.getElementById("task-rows").innerHTML = tasks.slice(0, 80).map(function (x) {
      return '<tr data-id="' + esc(x.robot_id || "") + '"' + (x.status === "queued" ? ' class="queued"' : "") + '><td class="mono">' + esc(x.id) +
        "</td><td>" + t(x.kind_label.en, x.kind_label.id) + '</td><td class="mono">' + esc(x.source) + " → " + esc(x.dest) +
        '</td><td class="num' + (x.wait_minutes > 10 ? " bad" : "") + '">' + fmt(x.wait_minutes) + " min</td><td>" +
        (x.robot_id ? '<b class="mono">' + esc(x.robot_id) + "</b>" : '<span class="muted">' + t("waiting", "menunggu") + "</span>") + "</td></tr>";
    }).join("") || '<tr><td colspan="5" class="empty">' + t("The queue is empty.", "Antrean kosong.") + "</td></tr>";
  }

  function renderQueueChart(buckets) {
    var lang = root.dataset.lang;
    if (queueChart) queueChart.destroy();
    queueChart = new window.Chart(document.getElementById("q-chart"), {
      data: {
        labels: buckets.map(function (b) { return time(b.start); }),
        datasets: [
          { type: "bar", label: lang === "id" ? "Tugas selesai" : "Tasks done", data: buckets.map(function (b) { return b.completed; }),
            backgroundColor: css("--picking"), yAxisID: "y" },
          { type: "line", label: lang === "id" ? "Antrean (maks)" : "Queue (max)", data: buckets.map(function (b) { return b.queued_max; }),
            borderColor: css("--charging"), backgroundColor: css("--charging"), pointRadius: 0, borderWidth: 2, tension: 0.25, yAxisID: "y1" }
        ]
      },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { labels: { boxWidth: 12, color: css("--muted") } } },
        scales: {
          x: { ticks: { maxTicksLimit: 8, color: css("--muted") }, grid: { display: false } },
          y: { position: "left", beginAtZero: true, title: { display: true, text: lang === "id" ? "selesai / 15 mnt" : "done / 15 min" },
            ticks: { color: css("--muted") }, grid: { color: css("--line") } },
          y1: { position: "right", beginAtZero: true, title: { display: true, text: lang === "id" ? "antrean" : "queue" },
            ticks: { color: css("--muted") }, grid: { display: false } }
        }
      }
    });
  }

  // ---- wiring -----------------------------------------------------------
  function select(id) {
    var r = robotsCache.find(function (x) { return x.id === id; });
    if (!r) return;
    selected = id;
    document.querySelectorAll("#robot-rows tr").forEach(function (tr) { tr.classList.toggle("selected", tr.dataset.id === id); });
    renderDetail(r);
    document.dispatchEvent(new CustomEvent("rf:selected", { detail: r }));
  }

  document.getElementById("robot-rows").addEventListener("click", function (e) {
    var tr = e.target.closest("tr[data-id]");
    if (tr) select(tr.dataset.id);
  });
  document.getElementById("task-rows").addEventListener("click", function (e) {
    var tr = e.target.closest("tr[data-id]");
    if (tr && tr.dataset.id) select(tr.dataset.id);
  });
  document.addEventListener("rf:select", function (e) { select(e.detail); });

  async function refresh() {
    var results = await Promise.all([api("robots"), api("summary"), api("tasks"), api("queue/history?hours=24")]);
    robotsCache = results[0] || [];
    renderKpis(results[1]);
    renderTable(robotsCache);
    renderTasks(results[2] || []);
    renderQueueChart(results[3] || []);
    var latest = robotsCache.map(function (r) { return r.latest && r.latest.timestamp; }).filter(Boolean).sort().pop();
    document.getElementById("updated").textContent = latest ? new Date(latest).toLocaleString() : "–";
    if (!selected) {
      var flagged = robotsCache.find(function (r) { return r.flags.length; });
      selected = (flagged || robotsCache[0] || {}).id;
    }
    select(selected);
    document.dispatchEvent(new CustomEvent("rf:data", { detail: { robots: robotsCache, summary: results[1], api: api } }));
  }

  refresh();
  setInterval(function () { if (!demo) refresh(); }, 15000);
})();
