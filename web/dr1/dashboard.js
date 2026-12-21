const token = document.querySelector("meta[name=dr1-token]").content;
let catalog;
let events = [];
const $ = (id) => document.getElementById(id);
function el(tag, text) {
  const x = document.createElement(tag);
  if (text !== undefined) x.textContent = text;
  return x;
}
function field(label, input) {
  const l = el("label", label);
  l.append(input);
  return l;
}
function input(type, value, change) {
  const x = el("input");
  x.type = type;
  if (type === "checkbox") x.checked = value;
  else x.value = value;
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
  x.value = value;
  x.onchange = () => change(x.value);
  return x;
}
function button(label, click) {
  const x = el("button", label);
  x.onclick = click;
  return x;
}
async function api(path, body) {
  const r = await fetch(
    path,
    body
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
function report(err) {
  $("message").textContent = err.message || String(err);
}
function tracks(e) {
  return catalog.stages.filter((s) => s.mode === e.mode);
}
function stage(e) {
  const s = tracks(e)[0],
    c = s.conditions[0];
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
function render() {
  const root = $("events");
  root.replaceChildren();
  events.forEach((e, index) => {
    const card = el("article");
    card.append(el("h3", "Event " + (index + 1)));
    const g = el("div");
    g.className = "grid";
    g.append(
      field(
        "Event name",
        input("text", e.name, (v) => (e.name = v)),
      ),
      field(
        "Available minutes",
        input("number", e.minutes, (v) => (e.minutes = v)),
      ),
      field(
        "Discipline",
        select(
          [
            [27, "Rally"],
            [31, "Hillclimb (experimental league)"],
            [28, "Rallycross (experimental league)"],
          ],
          e.mode,
          (v) => {
            e.mode = Number(v);
            e.stages = [stage(e)];
            const k = catalog.classes.find((k) => k.modes.includes(e.mode));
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
            ["car", "One car"],
            ["class", "Car class"],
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
        "Allowed vehicle/class",
        select(
          choices(e),
          e.restriction_id,
          (v) => (e.restriction_id = Number(v)),
        ),
      ),
      field(
        "Require owned car",
        input("checkbox", e.owned, (v) => (e.owned = v)),
      ),
      field(
        "Allow restarts (experimental)",
        input("checkbox", e.allow_restarts, (v) => (e.allow_restarts = v)),
      ),
    );
    g.append(
      field(
        "Experimental weather / lighting",
        input("checkbox", e.experimental_conditions || false, (v) => {
          e.experimental_conditions = v;
          if (!v) {
            for (const s of e.stages) {
              const t = catalog.stages.find((t) => t.id === s.track);
              if (
                !t.conditions.some(
                  (c) => c.time === s.time && c.weather === s.weather,
                )
              ) {
                s.time = t.conditions[0].time;
                s.weather = t.conditions[0].weather;
              }
            }
          }
          render();
        }),
      ),
    );
    card.append(g);
    if (e.experimental_conditions)
      card.append(
        el(
          "p",
          "Any known weather can be combined with any lighting preset. Labels or visuals may be missing or fall back. Disabling this resets unsupported combinations.",
        ),
      );
    if (e.mode === 28) {
      for (const key of ["HeatLaps", "SemiLaps", "FinalLaps"])
        g.append(
          field(
            key,
            input("number", e[key] || 4, (v) => (e[key] = v)),
          ),
        );
    }
    e.stages.forEach((s, i) => {
      const row = el("div");
      row.className = "stage";
      const t = catalog.stages.find((t) => t.id === s.track);
      row.append(
        field(
          "Stage " + (i + 1),
          select(
            tracks(e).map((t) => [t.id, t.location + " · " + t.name]),
            s.track,
            (v) => {
              const t = tracks(e).find((t) => t.id === Number(v));
              s.track = t.id;
              s.time = t.conditions[0].time;
              s.weather = t.conditions[0].weather;
              render();
            },
          ),
        ),
        conditionFields(e, s, t),
        field(
          "Service",
          input("checkbox", s.service, (v) => (s.service = v)),
        ),
        field(
          "Target (ms)",
          input("number", s.target_ms || 0, (v) => (s.target_ms = v)),
        ),
        button("×", () => {
          e.stages.splice(i, 1);
          render();
        }),
      );
      card.append(row);
    });
    const row = el("div");
    row.className = "row";
    row.append(
      button("+ Stage", () => {
        if (e.stages.length >= (e.mode === 27 ? 24 : 1))
          return report("Stage limit reached. Add another event.");
        e.stages.push(stage(e));
        render();
      }),
      button("Duplicate event", () => {
        events.splice(index + 1, 0, structuredClone(e));
        render();
      }),
      button("Remove event", () => {
        events.splice(index, 1);
        render();
      }),
    );
    card.append(row);
    root.append(card);
  });
}
function conditionFields(e, s, t) {
  if (!e.experimental_conditions)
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
  const box = el("div");
  box.className = "grid";
  box.append(
    field(
      "Time / lighting preset",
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
function choices(e) {
  const classes = catalog.classes.filter((c) => c.modes.includes(e.mode));
  return e.restriction_kind === "class"
    ? classes.map((c) => [c.id, c.name])
    : catalog.cars
        .filter((c) => classes.some((k) => k.id === c.class_id))
        .map((c) => [c.id, c.name]);
}
function draft() {
  return { name: $("name").value, events };
}
async function refresh() {
  const s = await api("/api/state");
  $("queue").textContent =
    s.queued + " queued successors · " + (s.queue_error || "Queue ready");
  const table = el("table");
  const head = el("tr");
  ["Slot", "Event", "Stages", "Expires"].forEach((v) =>
    head.append(el("th", v)),
  );
  table.append(head);
  for (const e of s.active) {
    const row = el("tr");
    [e.slot, e.name, e.stages, new Date(e.end * 1000).toLocaleString()].forEach(
      (v) => row.append(el("td", v)),
    );
    table.append(row);
  }
  $("active").replaceChildren(table);
  $("leagues").replaceChildren(
    ...s.leagues.map((l) =>
      el(
        "p",
        l.name +
          " · " +
          l.event_files.length +
          " events · ends " +
          new Date(l.season.ends_at * 1000).toLocaleString(),
      ),
    ),
  );
}
$("add").onclick = () => {
  events.push(newEvent());
  render();
};
$("refresh").onclick = () => refresh().catch(report);
$("maintain").onclick = () =>
  api("/api/replenish", {}).then(refresh).catch(report);
$("export").onclick = () => {
  $("draft").value = JSON.stringify(draft(), null, 2);
};
$("import").onclick = () => {
  try {
    const d = JSON.parse($("draft").value);
    if (!Array.isArray(d.events) || !d.events.length)
      throw Error("Draft needs events");
    for (const e of d.events) {
      if (
        ![27, 28, 31].includes(e.mode) ||
        !Array.isArray(e.stages) ||
        e.stages.some(
          (s) =>
            !catalog.stages.some((t) => t.id === s.track && t.mode === e.mode),
        )
      )
        throw Error("Draft contains unsupported stages");
    }
    events = d.events;
    $("name").value = d.name || "";
    render();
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
(async () => {
  catalog = await api("/api/catalog");
  events.push(newEvent());
  render();
  await refresh();
})().catch(report);
