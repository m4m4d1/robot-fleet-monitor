// Live floor plan and alerts panel. Listens to the dashboard's events from app.js.
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  var STATES = {
    idle: ["Idle", "Menganggur"], moving: ["Moving", "Bergerak"], picking: ["Picking", "Mengambil"],
    charging: ["Charging", "Mengisi daya"], error: ["Error", "Galat"]
  };
  var KINDS = {
    low_battery: ["Low battery", "Baterai rendah"], error: ["Robot error", "Galat robot"],
    stuck: ["Robot stuck", "Robot macet"], backlog: ["Queue backlog", "Antrean menumpuk"]
  };
  var svg = document.getElementById("floor");
  var meta = null;
  var layer = null, targetLine = null;
  var nodes = {};
  var selected = null;

  function esc(s) { var d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; }
  function t(en, id) { return '<span class="t-en">' + esc(en) + '</span><span class="t-id">' + esc(id) + "</span>"; }
  function el(name, attrs, parent) {
    var e = document.createElementNS(NS, name);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(e);
    return e;
  }
  function label(x, y, text, parent, anchor) {
    var e = el("text", { x: x, y: y, class: "lbl", "text-anchor": anchor || "middle" }, parent);
    e.textContent = text;
  }

  function drawFloor() {
    svg.innerHTML = "";
    var f = meta.floor;
    el("rect", { x: 0, y: 0, width: f.width, height: f.height, fill: "none", stroke: "currentColor", "stroke-width": 0.15, opacity: 0.35 }, svg);
    meta.aisles_x.forEach(function (x) { el("line", { x1: x, y1: meta.cross_aisles_y[0], x2: x, y2: meta.cross_aisles_y[2], class: "aisle" }, svg); });
    meta.cross_aisles_y.forEach(function (y) { el("line", { x1: meta.highway_x, y1: y, x2: meta.aisles_x[meta.aisles_x.length - 1], y2: y, class: "aisle" }, svg); });
    el("line", { x1: meta.highway_x, y1: 1, x2: meta.highway_x, y2: f.height - 1, class: "aisle" }, svg);
    meta.racks.forEach(function (r) {
      el("rect", { x: r.x, y: r.y, width: r.w, height: r.h, rx: 0.2, class: "rack" }, svg);
      if (r.id.slice(-1) === "A") label(r.x + r.w / 2, r.y - 0.5, r.id.slice(0, 3), svg);
    });
    meta.stations.forEach(function (s) {
      el("rect", { x: 0.2, y: s.y - 1.2, width: 1.6, height: 2.4, rx: 0.3, class: "station" }, svg);
      label(1, s.y + 2.2, s.id, svg);
    });
    meta.docks.forEach(function (d) {
      el("rect", { x: d.x - 0.9, y: -0.6, width: 1.8, height: 1, rx: 0.2, class: "dock" }, svg);
      label(d.x, -1.1, d.id, svg);
    });
    targetLine = el("polyline", { class: "target", points: "" }, svg);
    layer = el("g", {}, svg);
    nodes = {};
    document.getElementById("legend").innerHTML = Object.keys(STATES).map(function (k) {
      return '<span class="status st-' + k + '">' + t(STATES[k][0], STATES[k][1]) + "</span>";
    }).join("") + '<span class="muted">' + t("dashed ring = needs attention", "cincin putus-putus = perlu perhatian") + "</span>";
  }

  function point(loc) {
    var s = meta.stations.find(function (x) { return x.id === loc; });
    if (s) return s.dock;
    var m = /^A(\d+)-(\d+)$/.exec(loc || "");
    return m ? [meta.aisles_x[Number(m[1]) - 1], Number(m[2])] : null;
  }

  function drawRobots(robots) {
    var seen = {};
    robots.forEach(function (r) {
      if (!r.latest) return;
      var key = Math.round(r.latest.x) + "," + Math.round(r.latest.y);
      seen[key] = (seen[key] || []).concat([r.id]);
    });
    robots.forEach(function (r) {
      if (!r.latest) return;
      var key = Math.round(r.latest.x) + "," + Math.round(r.latest.y);
      var group = seen[key], k = group.indexOf(r.id);
      var x = r.latest.x + (k - (group.length - 1) / 2) * 1.6, y = r.latest.y;
      var n = nodes[r.id];
      if (!n) {
        n = el("g", { class: "robot", tabindex: 0, "data-id": r.id }, layer);
        el("circle", { r: 1.05, class: "ring" }, n);
        n.dot = el("circle", { r: 0.75 }, n);
        el("text", {}, n).textContent = r.id.slice(-2);
        n.tip = el("title", {}, n);
        nodes[r.id] = n;
      }
      n.style.transform = "translate(" + x + "px," + y + "px)";
      n.dot.setAttribute("fill", getComputedStyle(document.documentElement).getPropertyValue("--" + r.state).trim());
      n.classList.toggle("flagged", r.flags.length > 0);
      n.classList.toggle("selected", r.id === selected);
      n.tip.textContent = r.id + " · " + STATES[r.state][0] + " · " + Math.round(r.latest.battery) + "%" +
        (r.flags.length ? " · " + r.flags.join(", ") : "");
    });
  }

  async function drawTarget(robot, api) {
    targetLine.setAttribute("points", "");
    if (!robot || !robot.latest || !robot.latest.task_id) return;
    var detail = await api("robots/" + robot.id);
    var dest = detail && detail.task ? point(detail.task.dest) : null;
    if (dest) targetLine.setAttribute("points", robot.latest.x + "," + robot.latest.y + " " + dest[0] + "," + dest[1]);
  }

  function when(s) { return new Date(s).toLocaleString(); }

  function drawAlerts(alerts) {
    var active = alerts.filter(function (a) { return a.active; }).length;
    document.getElementById("alert-count").innerHTML = active + t(" active · ", " aktif · ") + alerts.length + t(" total", " total");
    var list = document.getElementById("alerts");
    if (!alerts.length) {
      list.innerHTML = '<li class="empty">' + t("No alerts in the last 24 hours.", "Tidak ada peringatan dalam 24 jam terakhir.") + "</li>";
      return;
    }
    list.innerHTML = alerts.slice(0, 80).map(function (a) {
      var what = a.kind === "low_battery" ? t("Lowest ", "Terendah ") + Math.round(a.battery) + "%" :
        a.kind === "error" ? '<b class="mono">' + esc(a.code) + "</b> " + (a.label ? t(a.label.en, a.label.id) : "") :
        a.kind === "stuck" ? t("Not advancing for ", "Tidak bergerak maju selama ") + a.minutes + t(" min", " menit") :
        a.queued + t(" tasks waiting, oldest ", " tugas menunggu, terlama ") + a.wait_minutes + t(" min", " menit");
      var cls = a.kind === "backlog" ? "st-backlog" : a.kind === "low_battery" ? "st-charging" : "st-error";
      return "<li" + (a.robot_id ? ' data-id="' + esc(a.robot_id) + '"' : "") + (a.active ? "" : ' class="closed"') + ">" +
        '<span class="when">' + esc(when(a.start)) + (a.end ? " → " + esc(new Date(a.end).toLocaleTimeString()) : " · " + t("ongoing", "berlangsung")) + "</span>" +
        "<span>" + (a.robot_id ? '<b class="mono">' + esc(a.robot_id) + "</b> " : "") + '<span class="status ' + cls + '">' +
        t(KINDS[a.kind][0], KINDS[a.kind][1]) + "</span></span>" + '<span class="what">' + what + "</span></li>";
    }).join("");
  }

  svg.addEventListener("click", function (e) {
    var g = e.target.closest(".robot");
    if (g) document.dispatchEvent(new CustomEvent("rf:select", { detail: g.dataset.id }));
  });
  document.getElementById("alerts").addEventListener("click", function (e) {
    var li = e.target.closest("li[data-id]");
    if (li) document.dispatchEvent(new CustomEvent("rf:select", { detail: li.dataset.id }));
  });

  var api = null;
  document.addEventListener("rf:data", async function (e) {
    api = e.detail.api;
    if (!meta) {
      meta = await api("meta");
      if (!meta) return;
      drawFloor();
    }
    drawRobots(e.detail.robots);
    drawTarget(e.detail.robots.find(function (r) { return r.id === selected; }), api);
    drawAlerts(await api("alerts?hours=24") || []);
  });

  document.addEventListener("rf:selected", function (e) {
    selected = e.detail.id;
    Object.keys(nodes).forEach(function (id) { nodes[id].classList.toggle("selected", id === selected); });
    if (meta && api) drawTarget(e.detail, api);
  });
})();
