const token = document.querySelector("meta[name=dr1-token]").content;
let catalog;
let deltaData = null;
let events = [];

const $ = (id) => document.getElementById(id);

function el(tag, text, className) {
  const x = document.createElement(tag);
  if (text !== undefined && text !== null) x.textContent = text;
  if (className) x.className = className;
  return x;
}

function field(label, inputEl, className) {
  const l = el("label", label, className);
  l.append(inputEl);
  return l;
}

function input(type, value, change, attrs = {}) {
  const x = el("input");
  x.type = type;
  if (type === "checkbox") x.checked = Boolean(value);
  else x.value = value;
  for (const [k, v] of Object.entries(attrs)) x.setAttribute(k, v);
  x.onchange = () =>
    change(
      type === "checkbox"
        ? x.checked
        : type === "number"
          ? Number(x.value)
          : x.value,
    );
  return x;
}

function select(options, value, change) {
  const x = el("select");
  for (const [v, label] of options) {
    const o = el("option", label);
    o.value = v;
    x.append(o);
  }
  x.value = String(value);
  x.onchange = () => change(x.value);
  return x;
}

function groupedStageSelect(stageList, value, change) {
  const x = el("select");
  const groups = new Map();
  for (const s of stageList) {
    if (!groups.has(s.location)) groups.set(s.location, []);
    groups.get(s.location).push(s);
  }
  for (const [loc, items] of groups) {
    const g = el("optgroup");
    g.label = loc;
    for (const s of items) {
      const o = el("option", s.name);
      o.value = String(s.id);
      g.append(o);
    }
    x.append(g);
  }
  x.value = String(value);
  x.onchange = () => change(Number(x.value));
  return x;
}

function button(label, click, className) {
  const x = el("button", label, className);
  x.type = "button";
  x.onclick = click;
  return x;
}

async function api(path, body) {
  const r = await fetch(
    path,
    body !== undefined
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-DR1-Token": token },
          body: JSON.stringify(body),
        }
      : {},
  );
  const d = await r.json();
  if (!r.ok) throw Error(d.error || r.status);
  return d;
}

function report(msg) {
  $("message").textContent = msg && msg.message ? msg.message : String(msg || "");
}

function formatMs(ms) {
  if (!ms || ms <= 0) return "";
  const totalSec = Math.floor(ms / 1000);
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  const rem = ms % 1000;
  return `${mins}:${String(secs).padStart(2, "0")}.${String(rem).padStart(3, "0")}`;
}

function parseTimeInput(raw) {
  const text = String(raw || "").trim();
  if (!text || text === "0") return 0;
  if (/^\d+$/.test(text)) return Number(text);
  const m = /^(\d+):(\d{1,2})(?:\.(\d{1,3}))?$/.exec(text);
  if (!m) return null;
  const mins = Number(m[1]);
  const secs = Number(m[2]);
  const ms = Number((m[3] || "").padEnd(3, "0"));
  if (secs >= 60) return null;
  return (mins * 60 + secs) * 1000 + ms;
}

function formatCountdown(endUnix, nowUnix) {
  const diff = endUnix - nowUnix;
  if (diff <= 0) return "Expired";
  const days = Math.floor(diff / 86400);
  const hours = Math.floor((diff % 86400) / 3600);
  const mins = Math.floor((diff % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h left`;
  if (hours > 0) return `${hours}h ${mins}m left`;
  return `${Math.max(1, mins)}m left`;
}

function pick(list) {
  return list[Math.floor(Math.random() * list.length)];
}

function shuffle(list) {
  const a = [...list];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

function tracks(e) {
  return catalog.stages.filter((s) => s.mode === e.mode);
}

function stage(e) {
  const s = tracks(e)[0];
  const c = s.conditions[0];
  return {
    track: s.id,
    time: c.time,
    weather: c.weather,
    service: true,
    target_ms: 0,
  };
}

function newEvent() {
  const e = {
    name: "Rally Event " + (events.length + 1),
    minutes: 1440,
    mode: 27,
    restriction_kind: "car",
    restriction_id: 490,
    owned: false,
    allow_restarts: true,
    stages: [],
  };
  e.stages.push(stage(e));
  return e;
}

function buildRandomRallyEvent(stageCount, locationOverride, indexLabel) {
  const rallyStages = catalog.stages.filter((s) => s.mode === 27);
  const byLoc = new Map();
  for (const s of rallyStages) {
    if (!byLoc.has(s.location)) byLoc.set(s.location, []);
    byLoc.get(s.location).push(s);
  }
  const locations = [...byLoc.keys()];
  const loc = locationOverride || pick(locations);
  const pool = shuffle(byLoc.get(loc));
  const rallyClasses = catalog.classes.filter((c) => c.modes.includes(27));
  const klass = pick(rallyClasses);
  const useSingleCar = Math.random() < 0.4;
  const classCars = catalog.cars.filter((c) => c.class_id === klass.id);
  const car = classCars.length ? pick(classCars) : null;
  const chosenStages = [];
  for (let i = 0; i < Math.min(stageCount, pool.length); i++) {
    const s = pool[i];
    const cond = pick(s.conditions);
    chosenStages.push({
      track: s.id,
      time: cond.time,
      weather: cond.weather,
      service: i % 2 === 0,
      target_ms: 0,
    });
  }
  return {
    name: `${loc} ${indexLabel || "Rally"}`,
    minutes: stageCount <= 3 ? 1440 : 4320,
    mode: 27,
    restriction_kind: useSingleCar && car ? "car" : "class",
    restriction_id: useSingleCar && car ? car.id : klass.id,
    owned: false,
    allow_restarts: true,
    stages: chosenStages,
  };
}

function choices(e) {
  const classes = catalog.classes.filter((c) => c.modes.includes(e.mode));
  return e.restriction_kind === "class"
    ? classes.map((c) => [c.id, c.name])
    : catalog.cars
        .filter((c) => classes.some((k) => k.id === c.class_id))
        .map((c) => [c.id, c.name]);
}

function conditionFields(e, s, t) {
  if (!e.experimental_conditions) {
    return field(
      "Conditions",
      select(
        t.conditions.map((c) => [c.time + ":" + c.weather, c.label]),
        s.time + ":" + s.weather,
        (v) => {
          [s.time, s.weather] = v.split(":").map(Number);
        },
      ),
    );
  }
  const box = el("div", null, "grid");
  box.append(
    field(
      "Lighting",
      select(
        catalog.times.map((c) => [c.id, c.label]),
        s.time,
        (v) => (s.time = Number(v)),
      ),
    ),
    field(
      "Weather",
      select(
        catalog.weather.map((c) => [c.id, c.label]),
        s.weather,
        (v) => (s.weather = Number(v)),
      ),
    ),
  );
  return box;
}

function render() {
  const root = $("events");
  root.replaceChildren();
  events.forEach((e, index) => {
    const card = el("article");
    const head = el("div", null, "section-head");
    head.append(
      el("h3", `Event ${index + 1} · ${e.stages.length} stage${e.stages.length === 1 ? "" : "s"}`),
      button(
        "Randomize event",
        () => {
          events[index] = buildRandomRallyEvent(
            Math.max(1, Math.min(6, e.stages.length || 3)),
            null,
            "Stage",
          );
          render();
        },
        "accent",
      ),
    );
    card.append(head);

    const g = el("div", null, "grid");
    g.append(
      field("Event name", input("text", e.name, (v) => (e.name = v), { maxlength: 63 })),
      field("Duration (minutes)", input("number", e.minutes, (v) => (e.minutes = v), { min: 5 })),
      field(
        "Discipline",
        select(
          [
            [27, "Rally"],
            [31, "Hillclimb"],
            [28, "Rallycross"],
          ],
          e.mode,
          (v) => {
            e.mode = Number(v);
            e.stages = [stage(e)];
            const k = catalog.classes.find((c) => c.modes.includes(e.mode));
            e.restriction_kind = "class";
            e.restriction_id = k.id;
            render();
          },
        ),
      ),
      field(
        "Restriction",
        select(
          [
            ["class", "Car class"],
            ["car", "Specific car"],
          ],
          e.restriction_kind,
          (v) => {
            e.restriction_kind = v;
            e.restriction_id = choices(e)[0][0];
            render();
          },
        ),
      ),
      field(
        "Allowed vehicle / class",
        select(choices(e), e.restriction_id, (v) => (e.restriction_id = Number(v))),
      ),
      field("Require owned car", input("checkbox", e.owned, (v) => (e.owned = v))),
      field("Allow restarts", input("checkbox", e.allow_restarts, (v) => (e.allow_restarts = v))),
      field(
        "Experimental weather",
        input("checkbox", e.experimental_conditions || false, (v) => {
          e.experimental_conditions = v;
          if (!v) {
            for (const s of e.stages) {
              const t = catalog.stages.find((st) => st.id === s.track);
              if (!t.conditions.some((c) => c.time === s.time && c.weather === s.weather)) {
                s.time = t.conditions[0].time;
                s.weather = t.conditions[0].weather;
              }
            }
          }
          render();
        }),
      ),
    );
    if (e.mode === 28) {
      for (const key of ["HeatLaps", "SemiLaps", "FinalLaps"]) {
        g.append(field(key, input("number", e[key] || 4, (v) => (e[key] = v), { min: 1, max: 20 })));
      }
    }
    card.append(g);

    e.stages.forEach((s, i) => {
      const row = el("div", null, "stage");
      const t = catalog.stages.find((st) => st.id === s.track);
      const targetInput = input(
        "text",
        s.target_ms ? formatMs(s.target_ms) : "",
        (v) => {
          const parsed = parseTimeInput(v);
          if (parsed === null) {
            report("Use mm:ss.mmm (e.g. 3:15.500) or raw ms for target time.");
            targetInput.value = s.target_ms ? formatMs(s.target_ms) : "";
            return;
          }
          s.target_ms = parsed;
          targetInput.value = parsed ? formatMs(parsed) : "";
        },
        { placeholder: "optional mm:ss" },
      );

      const actions = el("div", null, "stage-actions");
      actions.append(
        button(
          "↑",
          () => {
            if (i > 0) {
              [e.stages[i - 1], e.stages[i]] = [e.stages[i], e.stages[i - 1]];
              render();
            }
          },
          "icon-btn",
        ),
        button(
          "↓",
          () => {
            if (i < e.stages.length - 1) {
              [e.stages[i], e.stages[i + 1]] = [e.stages[i + 1], e.stages[i]];
              render();
            }
          },
          "icon-btn",
        ),
        button(
          "×",
          () => {
            if (e.stages.length <= 1) return report("Each event needs at least 1 stage.");
            e.stages.splice(i, 1);
            render();
          },
          "icon-btn",
        ),
      );

      row.append(
        field(
          "Stage " + (i + 1),
          groupedStageSelect(tracks(e), s.track, (newId) => {
            const nt = tracks(e).find((st) => st.id === newId);
            s.track = nt.id;
            s.time = nt.conditions[0].time;
            s.weather = nt.conditions[0].weather;
            render();
          }),
        ),
        conditionFields(e, s, t),
        field("Service", input("checkbox", s.service, (v) => (s.service = v))),
        field("Target", targetInput),
        actions,
      );
      card.append(row);
    });

    const footer = el("div", null, "row");
    footer.style.marginTop = "12px";
    footer.append(
      button("+ Add stage", () => {
        if (e.stages.length >= (e.mode === 27 ? 24 : 1)) {
          return report("Stage limit reached. Add another event for more stages.");
        }
        e.stages.push(stage(e));
        render();
      }),
      button("Duplicate event", () => {
        events.splice(index + 1, 0, structuredClone(e));
        render();
      }),
      button("Remove event", () => {
        if (events.length <= 1) return report("A season needs at least 1 event.");
        events.splice(index, 1);
        render();
      }),
    );
    card.append(footer);
    root.append(card);
  });
}

function renderEventCard(e, nowUnix, isUpcoming = false) {
  const card = el("div", null, "event-card");
  const head = el("div", null, "event-card-head");
  const tags = el("div", null, "tag-row");
  tags.append(el("span", e.slot_label || "Slot " + e.slot, "pill accent"));
  if (e.hardcore) tags.append(el("span", "Hardcore", "pill danger"));
  if (e.wager) tags.append(el("span", "Wager", "pill warn"));
  if (e.owned) tags.append(el("span", "Owned car", "pill warn"));
  if (e.completed) tags.append(el("span", "Completed", "pill ok"));
  head.append(tags, el("span", e.discipline || "Rally", "muted"));

  const meta = el("div", null, "event-meta");
  const locLine = el("div");
  locLine.append("Location: ", el("strong", (e.locations || []).join(", ") || "Mixed"));
  const carLine = el("div");
  carLine.append("Vehicle: ", el("strong", e.restriction || "Open"));
  const stgLine = el("div");
  stgLine.append("Stages: ", el("strong", String(e.stages)));
  meta.append(locLine, carLine, stgLine);

  card.append(head, el("div", e.name, "event-card-title"), meta);

  if (Array.isArray(e.stage_list) && e.stage_list.length > 0 && !isUpcoming) {
    const det = el("details", null, "event-stages-toggle");
    det.append(el("summary", `View ${e.stage_list.length} stage${e.stage_list.length === 1 ? "" : "s"}`));
    const ol = el("ol");
    for (const s of e.stage_list) {
      ol.append(el("li", `${s.location} · ${s.name}${s.service ? " (Service)" : ""}`));
    }
    det.append(ol);
    card.append(det);
  }

  const foot = el("div", null, "event-card-foot");
  const timer = isUpcoming
    ? `Starts ${new Date(e.start * 1000).toLocaleString()}`
    : formatCountdown(e.end, nowUnix);
  const right = isUpcoming ? "" : `Ends ${new Date(e.end * 1000).toLocaleString()}`;
  foot.append(el("span", timer), el("span", right));
  card.append(foot);
  return card;
}

function draft() {
  return { name: $("name").value, events };
}

async function refresh() {
  const s = await api("/api/state");
  $("queue").textContent = `${s.active.length} active · ${s.queued} queued successors · ${s.queue_error || "Queue ready"}`;
  $("pill-events").textContent = `${s.active.length} Online Events`;
  $("pill-events").className = "pill accent";

  if (s.delta && s.delta.enabled) {
    const sign = s.delta.wr_offset_percent >= 0 ? "+" : "";
    $("pill-delta").textContent = `Deltas: ${s.delta.stages} stages (WR ${sign}${s.delta.wr_offset_percent}%)`;
    $("pill-delta").className = "pill ok";
  } else {
    $("pill-delta").textContent = "Deltas: off";
    $("pill-delta").className = "pill";
  }

  if (s.settings) {
    $("new-player-toggle").checked = Boolean(s.settings.new_player_friendly);
  }

  $("active").replaceChildren(...s.active.map((e) => renderEventCard(e, s.now, false)));
  $("upcoming").replaceChildren(...(s.upcoming || []).map((e) => renderEventCard(e, s.now, true)));

  const leaguesWrap = $("leagues");
  if (!s.leagues.length) {
    leaguesWrap.replaceChildren(
      el("p", "No leagues published yet. Use the presets above to create your first season!", "muted"),
    );
  } else {
    leaguesWrap.replaceChildren(
      ...[...s.leagues].reverse().map((l) => {
        const row = el("div", null, "league-row");
        const left = el("div");
        left.append(
          el("strong", l.name),
          el(
            "div",
            `${l.event_count || l.event_files.length} event${(l.event_count || l.event_files.length) === 1 ? "" : "s"} · ends ${new Date(l.season.ends_at * 1000).toLocaleString()}`,
            "muted",
          ),
        );
        const badge = l.active
          ? el("span", "Active", "pill ok")
          : l.ended
            ? el("span", "Completed", "pill")
            : el("span", "Scheduled", "pill accent");
        row.append(left, badge);
        return row;
      }),
    );
  }
}

function renderDeltaTable() {
  const wrap = $("delta-table-wrap");
  if (!deltaData || !deltaData.enabled) {
    wrap.replaceChildren(el("p", "Single Event WR delta serving is disabled.", "muted"));
    return;
  }
  const disc = $("delta-discipline").value;
  const classId = $("delta-class").value;
  const q = $("delta-search").value.trim().toLowerCase();
  const rows = deltaData.stages.filter(
    (s) =>
      s.discipline === disc &&
      (!q ||
        s.name.toLowerCase().includes(q) ||
        (s.location || "").toLowerCase().includes(q) ||
        s.surface.toLowerCase().includes(q)),
  );
  const table = el("table");
  const head = el("tr");
  ["Location", "Stage", "Surface", "Length", "Dry/Day Target"].forEach((h) => head.append(el("th", h)));
  table.append(head);
  for (const s of rows) {
    const tr = el("tr");
    const ms = s.targets_ms[classId];
    tr.append(
      el("td", s.location || "—"),
      el("td", s.name),
      el("td", s.surface),
      el("td", `${(s.length_m / 1000).toFixed(2)} km`),
      el("td", ms ? formatMs(ms) : "—", "mono"),
    );
    table.append(tr);
  }
  wrap.replaceChildren(table);
}

function populateDeltaClasses() {
  if (!deltaData || !deltaData.enabled) return;
  const disc = $("delta-discipline").value;
  const sel = $("delta-class");
  const prev = sel.value;
  const filtered = deltaData.classes.filter((c) => c.discipline === disc);
  sel.replaceChildren();
  for (const c of filtered) {
    const o = el("option", c.name);
    o.value = String(c.id);
    sel.append(o);
  }
  if (filtered.some((c) => String(c.id) === prev)) sel.value = prev;
  else if (disc === "rally" && filtered.some((c) => c.id === 77)) sel.value = "77";
  else if (disc === "hillclimb" && filtered.some((c) => c.id === 91)) sel.value = "91";
}

function syncDeltaOffsetInputs(value) {
  const sign = value >= 0 ? "+" : "";
  $("delta-offset-readout").textContent = `${sign}${Number(value).toFixed(1)}%`;
  $("delta-slider").value = String(Math.max(-5, Math.min(20, value)));
  $("delta-number").value = String(value);
}

async function loadDeltas() {
  deltaData = await api("/api/deltas");
  $("delta-controls").style.display = deltaData.enabled ? "flex" : "none";
  if (deltaData.enabled) {
    syncDeltaOffsetInputs(deltaData.wr_offset_percent);
    populateDeltaClasses();
  }
  renderDeltaTable();
}

// Tabs
document.querySelectorAll(".tab").forEach((btn) => {
  btn.onclick = () => {
    const target = btn.dataset.tab;
    document.querySelectorAll(".tab").forEach((b) => {
      b.classList.toggle("active", b === btn);
      b.setAttribute("aria-selected", String(b === btn));
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === "tab-" + target);
    });
  };
});

// Online events controls
$("refresh").onclick = () => {
  report("");
  refresh().catch(report);
};
$("maintain").onclick = () =>
  api("/api/replenish", {})
    .then(refresh)
    .then(() => report("Queue reserve verified."))
    .catch(report);
$("reroll").onclick = async () => {
  if (!confirm("Generate a brand-new set of 6 active Online Events? (Previous finishes stay saved.)")) {
    return;
  }
  $("reroll").disabled = true;
  try {
    await api("/api/reroll", { new_player_friendly: $("new-player-toggle").checked });
    await refresh();
    report("Generated fresh 6-slot Online Event lineup! Reopen Online Events in-game to see them.");
  } catch (e) {
    report(e);
  } finally {
    $("reroll").disabled = false;
  }
};
$("new-player-toggle").onchange = () => {
  api("/api/settings", { new_player_friendly: $("new-player-toggle").checked })
    .then(() => report("Saved new-player friendly setting for future generated events."))
    .catch(report);
};

// League builder controls
$("preset-sprint").onclick = () => {
  $("name").value = "Quick Sprint Cup";
  events = [buildRandomRallyEvent(3, null, "Sprint")];
  render();
  report("Loaded random 3-stage sprint. Tweak if desired, then click Publish.");
};
$("preset-rally").onclick = () => {
  $("name").value = "Classic 6-Stage Rally";
  events = [buildRandomRallyEvent(6, null, "Rally")];
  render();
  report("Loaded random 6-stage rally. Tweak if desired, then click Publish.");
};
$("preset-season").onclick = () => {
  const rallyLocs = shuffle([...new Set(catalog.stages.filter((s) => s.mode === 27).map((s) => s.location))]);
  $("name").value = "3-Country Rally Season";
  events = rallyLocs.slice(0, 3).map((loc, idx) => buildRandomRallyEvent(4, loc, `Round ${idx + 1}`));
  render();
  report("Loaded random 3-country season (12 stages total).");
};
$("add").onclick = () => {
  events.push(newEvent());
  render();
};
$("export").onclick = () => {
  $("draft").value = JSON.stringify(draft(), null, 2);
};
$("import").onclick = () => {
  try {
    const d = JSON.parse($("draft").value);
    if (!Array.isArray(d.events) || !d.events.length) throw Error("Draft needs events");
    for (const e of d.events) {
      if (
        ![27, 28, 31].includes(e.mode) ||
        !Array.isArray(e.stages) ||
        e.stages.some((s) => !catalog.stages.some((t) => t.id === s.track && t.mode === e.mode))
      ) {
        throw Error("Draft contains unsupported stages");
      }
    }
    events = d.events;
    $("name").value = d.name || "";
    render();
    report("Imported draft.");
  } catch (e) {
    report(e);
  }
};
$("download").onclick = () => {
  const u = URL.createObjectURL(
    new Blob([JSON.stringify(draft(), null, 2)], { type: "application/json" }),
  );
  const a = el("a");
  a.href = u;
  a.download = "league-draft.json";
  a.click();
  URL.revokeObjectURL(u);
};
$("publish").onclick = async () => {
  const b = $("publish");
  b.disabled = true;
  try {
    const l = await api("/api/leagues", draft());
    report("Published " + l.name + ". Open or refresh Leagues in the game.");
    await refresh();
  } catch (e) {
    report(e);
  } finally {
    b.disabled = false;
  }
};

// Delta tab controls
$("delta-slider").oninput = () => syncDeltaOffsetInputs(Number($("delta-slider").value));
$("delta-number").oninput = () => {
  const v = Number($("delta-number").value);
  if (!Number.isNaN(v)) syncDeltaOffsetInputs(v);
};
$("delta-discipline").onchange = () => {
  populateDeltaClasses();
  renderDeltaTable();
};
$("delta-class").onchange = () => renderDeltaTable();
$("delta-search").oninput = () => renderDeltaTable();
$("delta-apply").onclick = async () => {
  const b = $("delta-apply");
  b.disabled = true;
  try {
    const val = Number($("delta-number").value);
    deltaData = await api("/api/delta-settings", { wr_offset_percent: val });
    syncDeltaOffsetInputs(deltaData.wr_offset_percent);
    renderDeltaTable();
    await refresh();
    const sign = deltaData.wr_offset_percent >= 0 ? "+" : "";
    report(`Updated Single Event Delta pace to WR ${sign}${deltaData.wr_offset_percent}% (active immediately).`);
  } catch (e) {
    report(e);
  } finally {
    b.disabled = false;
  }
};

(async () => {
  catalog = await api("/api/catalog");
  events.push(buildRandomRallyEvent(3, null, "Rally"));
  render();
  await Promise.all([refresh(), loadDeltas()]);
})().catch(report);
