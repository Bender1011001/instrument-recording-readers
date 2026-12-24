/* A light reader for explorer windows. The Python decoders own the measurement data. */
(() => {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const text = (id, value) => {
    byId(id).textContent = value;
  };
  const item = (tag, value, className) => {
    const el = document.createElement(tag);
    if (value != null) el.textContent = value;
    if (className) el.className = className;
    return el;
  };
  const num = (n, decimals = 6) =>
    Number(n).toLocaleString("en-US", { maximumFractionDigits: decimals });
  const small = (value) => {
    const n = Number(value);
    return n && (Math.abs(n) < 0.000001 || Math.abs(n) >= 1e8) ? n.toExponential(4) : num(n);
  };
  const delta = (ns) => {
    if (ns == null) return "First sample";
    const abs = Math.abs(ns),
      sign = ns < 0 ? "−" : ns > 0 ? "+" : "";
    if (abs >= 1e9) return sign + num(abs / 1e9, 6) + " s";
    if (abs >= 1e6) return sign + num(abs / 1e6, 6) + " ms";
    if (abs >= 1000) return sign + num(abs / 1000, 3) + " µs";
    return sign + abs + " ns";
  };
  const state = { file: 0, channel: 0, pos: 0, mode: "physical" };
  let data,
    cursorDrag = null,
    restoreTimer;
  const embedded = () => Boolean(byId("capture-data"));
  const recording = () => data.recordings[state.file];
  const axis = () => recording().channels[state.channel];
  const points = () => axis().points;
  const selected = () => points()[state.pos];
  const isAX = () => recording().format === "AX3";

  function locate() {
    const [, key, id, index, mode] =
      location.hash.match(/^#(AX3|BDF|EDF)\/(\d+)\/(\d+)(?:\/(physical|digital))?$/i) || [];
    state.file = Math.max(
      0,
      data.recordings.findIndex((r) => r.format === key?.toUpperCase())
    );
    state.channel = Math.max(
      0,
      recording().channels.findIndex((c) => c.index === Number(id))
    );
    state.mode = mode === "digital" ? mode : "physical";
    const wanted = points().findIndex((p) => p.index === Number(index));
    const reversal = points().findIndex((p) => p.step_ns < 0);
    state.pos = wanted >= 0 ? wanted : Math.max(0, reversal);
    render();
  }

  function address() {
    if (!embedded() && cursorDrag === null) {
      const hash = "#" + [recording().format, axis().index, selected().index, state.mode].join("/");
      if (hash !== location.hash) history.replaceState(null, "", hash);
    }
  }

  function move(pos) {
    state.pos = Math.max(0, Math.min(points().length - 1, pos));
    inspector();
    updateMarkers();
    updateStops();
    address();
  }

  function chooseFile(i) {
    state.file = i;
    state.channel = 0;
    state.pos = Math.max(
      0,
      points().findIndex((p) => p.step_ns < 0)
    );
    render();
    address();
  }

  function chooseChannel(i) {
    const current = selected().index;
    state.channel = i;
    state.pos = Math.max(0, Math.min(points().length - 1, current - points()[0].index));
    render();
    address();
  }

  function selectors() {
    const files = byId("files"),
      channels = byId("channels");
    files.hidden = data.recordings.length === 1;
    files.replaceChildren();
    data.recordings.forEach((file, i) => {
      const b = item("button", file.format);
      b.append(item("span", { AX3: "Motion", EDF: "16-bit", BDF: "24-bit" }[file.format]));
      b.setAttribute("aria-pressed", String(i === state.file));
      b.onclick = () => {
        chooseFile(i);
        files.children[i].focus({ preventScroll: true });
      };
      files.append(b);
    });
    channels.replaceChildren();
    if (recording().channels.length > 3) {
      const select = item("select");
      select.setAttribute("aria-label", "Channel");
      recording().channels.forEach((c) => select.append(item("option", c.index + " · " + c.label)));
      select.selectedIndex = state.channel;
      select.onchange = () => {
        chooseChannel(select.selectedIndex);
        channels.firstChild.focus({ preventScroll: true });
      };
      channels.append(select);
    } else {
      recording().channels.forEach((c, i) => {
        const b = item("button", isAX() ? c.label : "Ch " + c.index);
        b.setAttribute(
          "aria-label",
          isAX() ? "Axis " + c.label : "Channel " + c.index + " " + c.label
        );
        b.setAttribute("aria-pressed", String(i === state.channel));
        b.onclick = () => {
          chooseChannel(i);
          channels.children[i].focus({ preventScroll: true });
        };
        channels.append(b);
      });
    }
    for (const el of byId("units").children) {
      el.setAttribute("aria-pressed", String(el.dataset.mode === state.mode));
    }
  }

  function landmarks() {
    const rows = points(),
      keys = new Set(),
      stops = byId("stops");
    stops.replaceChildren();
    const add = (pos, name, warn = false) => {
      if (pos < 0 || keys.has(pos)) return;
      const b = item("button", name, warn ? "warn" : "");
      b.append(item("span", "#" + rows[pos].index));
      b.dataset.pos = String(pos);
      b.onclick = () => move(pos);
      b.setAttribute("aria-label", name + " at sample " + rows[pos].index);
      stops.append(b);
      keys.add(pos);
    };
    const maxStep = rows.reduce(
      (best, row, i) => ((row.step_ns ?? 0) > (rows[best].step_ns ?? 0) ? i : best),
      0
    );
    if (isAX()) {
      add(0, "First value");
      if (rows[maxStep].step_ns > 0) add(maxStep, "Largest step");
      add(
        rows.findIndex((p) => p.step_ns < 0),
        "Time reversal",
        true
      );
      if (keys.size < 3)
        add(
          rows.findIndex((p) => p.block !== rows[0].block),
          "Next packet"
        );
    } else {
      for (const [f, label] of [
        [Math.min, "Minimum"],
        [Math.max, "Maximum"],
      ]) {
        const value = f(...rows.map((p) => p.digital));
        add(
          rows.findIndex((p) => p.digital === value),
          label
        );
      }
      add(
        rows.findIndex((p) => p.block !== rows[0].block),
        "Next record"
      );
    }
    if (keys.size < 3) add(rows.length - 1, "Last value");
    stops.hidden = rows.length === 1;
    updateStops();
  }

  function updateStops() {
    for (const b of byId("stops").children)
      b.setAttribute("aria-pressed", String(Number(b.dataset.pos) === state.pos));
  }

  const plots = {};
  function plot(id, ys, scaleLabel, color) {
    const box = byId(id);
    const width = Math.round(box.clientWidth),
      height = Math.round(box.clientHeight);
    if (!width || !height) return;
    const left = width < 400 ? 48 : 62,
      right = width - 17,
      top = 13;
    const bottom = height - (id === "clock" ? 24 : 10);
    let lo = Math.min(...ys),
      hi = Math.max(...ys);
    // Avoid duplicate labels on a flat signal, even with a one-sample window.
    if (lo === hi) {
      const pad = Math.max(1, Math.abs(lo) * 0.05);
      lo -= pad;
      hi += pad;
    }
    const target = (hi - lo) / (id === "clock" ? 2 : 5);
    const magnitude = 10 ** Math.floor(Math.log10(target));
    const tick = magnitude * ([1, 2, 2.5, 5, 10].find((f) => f * magnitude >= target) ?? 10);
    const firstTick = Math.floor(lo / tick);
    const lastTick = Math.ceil(hi / tick);
    lo = firstTick * tick;
    hi = lastTick * tick;
    const x = (i) =>
      ys.length === 1 ? (left + right) / 2 : left + (i * (right - left)) / (ys.length - 1);
    const y = (n) => top + (bottom - top) * (1 - (n - lo) / (hi - lo));
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const shape = (tag, attrs, label) => {
      const el = document.createElementNS(svg.namespaceURI, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
      if (label != null) el.textContent = label;
      svg.append(el);
      return el;
    };
    const count = Math.min(8, lastTick - firstTick);
    for (let k = 0; k <= count; k++) {
      const val = (firstTick + k) * tick,
        py = y(val);
      shape("line", { x1: left, x2: right, y1: py, y2: py, class: "axis" });
      shape("text", { x: left - 8, y: py + 4, "text-anchor": "end" }, scaleLabel(val));
    }
    if (hi > 0 && lo < 0) shape("line", { x1: left, x2: right, y1: y(0), y2: y(0), class: "zero" });
    const raw = points();
    const ticks = Math.min(width < 360 ? 3 : 5, raw.length - 1);
    for (let k = 0; k <= ticks; k++) {
      const i = ticks ? Math.min(raw.length - 1, Math.round((k * raw.length) / ticks)) : 0;
      const xi = x(i);
      shape("line", { x1: xi, x2: xi, y1: top, y2: bottom, class: "axis" });
      if (id === "clock") {
        const anchor = k === ticks && ticks ? "end" : k === 0 && ticks ? "start" : "middle";
        shape("text", { x: xi, y: bottom + 17, "text-anchor": anchor }, raw[i].index);
      }
    }
    const coords = ys.map((v, i) => x(i).toFixed(2) + "," + y(v).toFixed(2));
    if (ys.length > 1) {
      if (id === "clock") {
        shape("polygon", {
          points: left + "," + bottom + " " + coords.join(" ") + " " + right + "," + bottom,
          fill: color,
          opacity: 0.07,
        });
      }
      shape("polyline", { points: coords.join(" "), class: "series", stroke: color });
      if (id === "clock") {
        for (let i = 1; i < ys.length; i++)
          if (raw[i].step_ns < 0) {
            shape("line", {
              x1: x(i - 1),
              x2: x(i),
              y1: y(ys[i - 1]),
              y2: y(ys[i]),
              stroke: "var(--mark)",
              "stroke-width": 2.5,
              "stroke-linecap": "round",
            });
          }
      }
    }
    if (id === "wave" && ys.length <= width / 9) {
      ys.forEach((v, i) => shape("circle", { cx: x(i), cy: y(v), r: 2.3, fill: color }));
    }
    const guide = shape("line", { y1: top - 6, y2: bottom + 3, class: "marker-line" });
    const dot = shape("circle", { r: 5.1, class: "marker-dot" });
    plots[id] = { x, y, ys, guide, dot, left, right };
    box.replaceChildren(svg);
  }

  function updateMarkers() {
    for (const { x, y, ys, guide, dot } of Object.values(plots)) {
      const px = x(state.pos);
      guide.setAttribute("x1", px);
      guide.setAttribute("x2", px);
      dot.setAttribute("cx", px);
      dot.setAttribute("cy", y(ys[state.pos]));
    }
  }

  function scale(n, counts = false) {
    const magnitude = Math.abs(n);
    if (magnitude >= 1e6) return num(n / 1e6, 2) + "M";
    if (magnitude >= 1e4) return num(n / 1e3, 1) + "k";
    if (magnitude > 0 && magnitude < 0.001) return n.toExponential(1);
    return num(n, counts ? 1 : 3);
  }

  function charts() {
    const rows = points();
    const values = rows.map((p) => Number(p[state.mode]));
    let time = 0;
    const elapsed = rows.map((p, i) => (i ? (time += p.step_ns / 1e9) : 0));
    plot("wave", values, (n) => scale(n, state.mode === "digital"), "var(--blue)");
    plot("clock", elapsed, (n) => scale(n) + "s", "var(--time)");
    updateMarkers();
  }

  function seek(event) {
    if (!plots.wave) return;
    const { left, right } = plots.wave;
    const offset = event.clientX - byId("wave").getBoundingClientRect().left;
    move(Math.round(((offset - left) / (right - left)) * (points().length - 1)));
  }

  function decode(p, unit) {
    const bytes = p.hex.split(" ");
    byId("bytes").replaceChildren(...bytes.map((byte) => item("span", byte)));
    const parts = recording().endian === "little" ? bytes.slice().reverse() : bytes;
    const bits = parts.map((b) => parseInt(b, 16).toString(2).padStart(8, "0")).join("");
    const packed = p.shift != null;
    const split = packed
      ? [bits.slice(0, 2), bits.slice(2, 12), bits.slice(12, 22), bits.slice(22)]
      : bits.match(/.{8}/g);
    byId("bits").replaceChildren(
      ...split.map((bits, i) =>
        item("span", bits, !packed || i === 3 - axis().index ? "on" : i === 0 ? "scale" : "")
      )
    );
    const layout = packed
      ? "2 scale bits · Z, Y, X use 10 signed bits each"
      : (recording().endian === "little" ? "Little" : "Big") +
        "-endian · signed " +
        bits.length +
        "-bit value";
    text("layout", layout);
    const math = byId("math");
    math.replaceChildren();
    function add(label, value) {
      const line = item("div");
      line.append(item("span", label), item("b", value));
      math.append(line);
    }
    add(isAX() ? "Packet start" : "Record start", "byte " + num(p.block_offset));
    if (packed) {
      add(
        axis().label + " counts",
        num(p.mantissa) + " × " + 2 ** p.shift + " = " + num(p.digital)
      );
    } else {
      add("Signed counts", num(p.digital));
    }
    if (isAX()) {
      add("Scale", num(p.digital) + " ÷ 256");
    } else {
      const axisData = axis();
      add("Digital range", axisData.digital_range.map((v) => num(v)).join(" … "));
      add("Physical range", axisData.physical_range.map((v) => small(v)).join(" … ") + " " + unit);
    }
  }

  function inspector() {
    const p = selected();
    const c = axis();
    const unit = c.unit || "";
    const back = p.step_ns < 0;
    const repeated = p.step_ns === 0;
    const physical = small(p.physical);
    text("number", p.index);
    text("cursor-value", p.index);
    const cursor = byId("cursor");
    cursor.value = state.pos;
    cursor.setAttribute(
      "aria-valuetext",
      "Sample " + p.index + ", " + physical + " " + unit + ", " + delta(p.step_ns)
    );
    text("measurement", physical);
    text("unit", unit);
    byId("measurement").title = p.physical;
    text("stamp", p.time.replace(" ", " · ").replace(/(\.\d{3})0{6}$/, "$1"));
    byId("stamp").dateTime = p.time.replace(" ", "T");
    text("step", delta(p.step_ns));
    byId("step").classList.toggle("reverse", back || repeated);
    text("address", "Offset " + num(p.offset));
    byId("prev").disabled = state.pos === 0;
    byId("next").disabled = state.pos === points().length - 1;
    text(
      "signal-value",
      state.mode === "digital" ? num(p.digital) + " counts" : (physical + " " + unit).trim()
    );
    decode(p, unit);
    let message;
    if (back)
      message =
        "The clock moved back " +
        delta(-p.step_ns).slice(1) +
        " since sample " +
        (p.index - 1) +
        ". The chart keeps both samples in file order.";
    else if (repeated)
      message =
        "This timestamp repeats the previous one. The two samples occupy different positions in the file.";
    else if (isAX() && p.step_ns > 1e9)
      message =
        "The time step is " +
        delta(p.step_ns).slice(1) +
        ". The reader preserves this gap and inserts no extra points.";
    else if (p.shift != null)
      message =
        "Scale bits " +
        p.shift.toString(2).padStart(2, "0") +
        " multiply all three axes by " +
        2 ** p.shift +
        ". The highlighted group holds the signed " +
        c.label +
        " value.";
    else if (isAX())
      message =
        "The sample stores three signed 16-bit axes. The highlighted bytes belong to " +
        c.label +
        ".";
    else
      message =
        "The two digital endpoints map to the two physical endpoints. Values between them use linear interpolation.";
    text("note", message);
    byId("note").classList.toggle("reverse", back || repeated);
    byId("copy").title = embedded() ? "Copy this sample as JSON" : "Copy the URL for this sample";
    text("copy-label", embedded() ? "Copy sample" : "Copy link");
  }

  function render() {
    const file = recording(),
      c = axis(),
      rows = c.points;
    selectors();
    text(
      "intro",
      data.generated
        ? "Trace a measurement from its stored bytes to its calibrated value."
        : "Inspect a sample window from a local recording."
    );
    text("filename", file.file);
    text("source", data.generated ? "Generated" : "Local window");
    const blocks = new Set(rows.map((p) => p.block)).size;
    const count = rows.length === c.total ? num(c.total) : num(rows.length) + " of " + num(c.total);
    text(
      "volume",
      count +
        " sample" +
        (rows.length === 1 && c.total === 1 ? "" : "s") +
        " · " +
        blocks +
        (isAX() ? " packet" : " record") +
        (blocks === 1 ? "" : "s") +
        (c.rate ? " · " + c.rate + " Hz" : "")
    );
    text(
      "signal",
      isAX() ? "Acceleration · " + c.label + " axis" : c.label || "Channel " + c.index
    );
    const reversed = rows.filter((p) => p.step_ns < 0).length;
    const gaps = rows.filter((p) => p.step_ns > 1e9).length;
    const notes = [];
    if (gaps) notes.push(gaps + " step" + (gaps === 1 ? "" : "s") + " > 1 s");
    if (reversed) notes.push(reversed + " backward step" + (reversed === 1 ? "" : "s"));
    text("clock-legend", notes.join(" · ") || "Elapsed seconds");
    byId("clock-legend").classList.toggle("reverse", Boolean(reversed));
    text(
      "foot",
      data.generated
        ? "Generated test recordings. All indexes and offsets start at zero."
        : "Local report. The selected measurements and their timestamps are stored in this file."
    );
    text(
      "explain",
      isAX()
        ? "AX3 axis readings use 256 counts per g in this profile. For a packed sample, the word stores the X, Y and Z components from low to high bits. The two highest bits select a common multiplier of 1, 2, 4 or 8."
        : "Each record contains consecutive blocks of samples by channel. Different channels can have different sampling rates. Switching channels keeps the sample index when possible, so the timestamp may change."
    );
    byId("cursor").max = rows.length - 1;
    byId("cursor").disabled = rows.length === 1;
    landmarks();
    inspector();
    charts();
  }

  const payload = () => {
    const { points: ignored, ...channel } = axis();
    return (
      JSON.stringify(
        {
          format: recording().format,
          generated: data.generated,
          file: recording().file,
          endian: recording().endian,
          channel,
          sample: selected(),
        },
        null,
        2
      ) + "\n"
    );
  };
  async function copy() {
    const content = embedded() ? payload() : location.href;
    clearTimeout(restoreTimer);
    try {
      await navigator.clipboard.writeText(content);
      text("copy-label", "Copied");
      text("notice", "Copied to clipboard");
    } catch {
      text("copy-label", "Copy manually");
      window.prompt(embedded() ? "Copy this sample" : "Copy this link", content);
    }
    restoreTimer = setTimeout(() => {
      text("copy-label", embedded() ? "Copy sample" : "Copy link");
      text("notice", "");
    }, 1800);
  }
  function save() {
    const url = URL.createObjectURL(new Blob([payload()], { type: "application/json" }));
    const a = item("a");
    a.href = url;
    a.download =
      recording().format + "-channel-" + axis().index + "-sample-" + selected().index + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }

  async function start() {
    byId("help").onclick = () => byId("guide").showModal();
    try {
      if (embedded()) data = JSON.parse(byId("capture-data").textContent);
      else {
        const response = await fetch("samples.json");
        if (!response.ok) throw Error("Missing data");
        data = await response.json();
      }
      if (data.schema !== 1 || !data.recordings.length) throw Error("Unrecognized data");
      byId("status").hidden = true;
      byId("app").hidden = false;
      locate();
    } catch {
      byId("app").hidden = true;
      byId("status").hidden = false;
      text(
        "status",
        "The sample window could not load. Reload the hosted viewer or run python explore.py --output view.html from the repository, then open view.html."
      );
      return;
    }
    byId("prev").onclick = () => move(state.pos - 1);
    byId("next").onclick = () => move(state.pos + 1);
    byId("copy").onclick = copy;
    byId("save").onclick = save;
    byId("cursor").oninput = (e) => move(Number(e.target.value));
    byId("units").onclick = (e) => {
      const b = e.target.closest("button");
      if (!b || state.mode === b.dataset.mode) return;
      state.mode = b.dataset.mode;
      render();
      address();
    };
    const graphs = byId("graphs");
    graphs.onpointerdown = (e) => {
      if (!e.isPrimary || e.button !== 0) return;
      cursorDrag = e.pointerId;
      graphs.setPointerCapture(cursorDrag);
      seek(e);
    };
    graphs.onpointermove = (e) => {
      if (e.pointerId === cursorDrag) seek(e);
    };
    graphs.onlostpointercapture = () => {
      cursorDrag = null;
      address();
    };
    new ResizeObserver(charts).observe(byId("wave"));
    if (!embedded()) window.addEventListener("hashchange", locate);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
