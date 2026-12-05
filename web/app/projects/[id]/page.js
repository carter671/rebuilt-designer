"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Shell from "../../../components/Shell";
import PlanCanvas from "../../../components/PlanCanvas";
import Viewer3D from "../../../components/Viewer3D";
import { api, apiJson } from "../../../lib/api";
import { feetIn, money, tradeLabel } from "../../../lib/format";

// Layers this project can toggle. Rooms, walls and openings are always drawn.
function layerState(geometry, picked) {
  const out = {};
  ((geometry && geometry.layers) || []).forEach((layer) => {
    out[layer.id] = Object.prototype.hasOwnProperty.call(picked, layer.id) ? picked[layer.id] : !!layer.on;
  });
  return out;
}

function shown(item, layers) {
  // Projects without layer rules (no `layers` list) draw every piece, as before.
  if (!item.layer || !Object.prototype.hasOwnProperty.call(layers, item.layer)) return true;
  return layers[item.layer];
}

function storyGeometry(geometry, storyId, layers = {}, sublevel = "") {
  if (!geometry) return geometry;
  const multi = storyId && (geometry.stories || []).some((item) => item.id === storyId);
  const onStory = (item) => !multi || item.story === storyId;
  if (!multi && !(geometry.layers || []).length) return geometry;
  const story = multi ? (geometry.stories || []).find((item) => item.id === storyId) : null;
  const level = story && sublevel ? (story.sublevels || []).find((item) => item.id === sublevel) : null;
  const faintRoom = (room) => !!level && Math.abs((room.floor_z || 0) - level.floor_z) > 1;
  const rooms = (geometry.rooms || []).filter(onStory).map((room) => (faintRoom(room) ? { ...room, faint: true } : room));
  const ids = new Set(rooms.map((room) => room.id));
  const faintIds = new Set(rooms.filter((room) => room.faint).map((room) => room.id));
  const walls = (geometry.walls || []).filter(onStory).map((wall) => {
    const refs = (wall.refs || []).map((ref) => ref[0]);
    return refs.length && refs.every((rid) => faintIds.has(rid)) ? { ...wall, faint: true } : wall;
  });
  const openings = (geometry.openings || []).filter((opening) => ids.has(opening.room))
    .map((opening) => (faintIds.has(opening.room) ? { ...opening, faint: true } : opening));
  const sides = (geometry.sides || []).filter((side) => ids.has(side.room) && !faintIds.has(side.room));
  const fixtures = (geometry.fixtures || []).filter((fixture) => ids.has(fixture.room));
  const removals = (geometry.removals || []).filter((removal) => ids.has(removal.room));
  const components = (geometry.components || []).filter((item) => onStory(item) && shown(item, layers));
  const stairRuns = layers.stairs === false ? [] : (geometry.stair_runs || []).filter(onStory);
  const slabs = (geometry.slabs || []).filter((item) => onStory(item) && shown(item, layers));
  const roofs = (geometry.roofs || []).filter((item) => shown(item, layers) && (!multi || item.story === storyId || layers.roofs));
  // The basement has no walls of its own above: outline the first floor so its stair and rooms read in place.
  const ghost = multi && storyId === "BSM" ? (geometry.rooms || []).filter((room) => room.story === "1F") : [];
  const points = [];
  rooms.forEach((room) => (room.poly || []).forEach((point) => points.push(point)));
  walls.forEach((wall) => {
    const [x0, y0, x1, y1] = wall.rect;
    points.push([x0, y0], [x1, y1]);
  });
  components.forEach((item) => points.push([item.x, item.y], [item.x + item.w, item.y + item.d]));
  slabs.forEach((slab) => (slab.poly || []).forEach((point) => points.push(point)));
  roofs.forEach((roof) => (roof.footprint || []).forEach((point) => points.push(point)));
  ghost.forEach((room) => (room.poly || []).forEach((point) => points.push(point)));
  if (!points.length) return geometry;
  const xs = points.map((point) => point[0]);
  const ys = points.map((point) => point[1]);
  // Layered (as-built) plans leave room on the left for the north arrow.
  const layered = (geometry.layers || []).length > 0;
  const pad = layered ? 48 : 36;
  return {
    ...geometry,
    bounds: {
      minx: Math.min(...xs) - (layered ? pad * 2 : pad),
      miny: Math.min(...ys) - pad,
      maxx: Math.max(...xs) + pad,
      maxy: Math.max(...ys) + pad,
    },
    rooms,
    walls,
    openings,
    sides,
    fixtures,
    removals,
    components,
    stair_runs: stairRuns,
    slabs,
    roofs,
    ghost,
  };
}

const EXPORTS = [
  ["drawings", "Plan set PDF"],
  ["takeoff-pdf", "Takeoff PDF"],
  ["takeoff-csv", "Takeoff CSV"],
  ["internal", "Internal cost PDF"],
  ["client", "Client quote PDF"],
  ["scopes", "Trade scope PDFs"],
  ["glb", "GLB model"],
  ["elements-csv", "3D elements CSV"],
];

export default function EditorPage() {
  const params = useParams();
  const id = params.id;
  const [me, setMe] = useState(null);
  const [view, setView] = useState(null);
  const [internal, setInternal] = useState(null);
  const [tab, setTab] = useState("quote");
  const [tool, setTool] = useState("select");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [glbKey, setGlbKey] = useState(0);
  const [share, setShare] = useState("");
  const [exportsOpen, setExportsOpen] = useState(false);
  const [story, setStory] = useState("");
  const [sublevel, setSublevel] = useState("");
  const [pickedLayers, setPickedLayers] = useState({});

  useEffect(() => {
    Promise.all([apiJson("/api/auth/me"), apiJson(`/api/projects/${id}`)])
      .then(([user, project]) => {
        setMe(user);
        setView(project);
      })
      .catch((err) => setError(err.message));
  }, [id]);

  useEffect(() => {
    if (!view) return undefined;
    let dead = false;
    apiJson(`/api/projects/${id}/internal`).then((data) => {
      if (!dead) setInternal(data);
    }).catch(() => {});
    return () => {
      dead = true;
    };
  }, [id, view]);

  const commit = useCallback(async (ops, meta = {}) => {
    setBusy(true);
    try {
      const data = await apiJson(`/api/projects/${id}/edit`, { method: "POST", body: JSON.stringify({ ops }) });
      setView(data);
      setError("");
      if (meta.settle) setGlbKey((value) => value + 1);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }, [id]);

  async function download(kind) {
    const response = await api(`/api/projects/${id}/export/${kind}`);
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      setError(data.detail || "Export failed");
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const match = /filename="?([^"]+)"?/.exec(response.headers.get("content-disposition") || "");
    link.href = url;
    link.download = match ? match[1] : kind;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  async function makeShare() {
    const data = await apiJson(`/api/projects/${id}/share`, { method: "POST" });
    const url = `${window.location.origin}${data.path}`;
    setShare(url);
    if (navigator.clipboard) await navigator.clipboard.writeText(url).catch(() => {});
  }

  const project = view && view.project;
  const geometry = view && view.geometry;
  const quote = view && view.quote;
  const stories = (geometry && geometry.stories) || [];
  const activeStory = stories.some((item) => item.id === story)
    ? story
    : ((stories.find((item) => item.id === "1F") || stories[0] || {}).id || "");
  const active = stories.find((item) => item.id === activeStory);
  const sublevels = (active && active.sublevels) || [];
  const activeSublevel = sublevels.some((item) => item.id === sublevel) ? sublevel : "";
  const layers = layerState(geometry, pickedLayers);
  const plan = storyGeometry(geometry, activeStory, layers, activeSublevel);

  return (
    <Shell company={me ? me.company.name : ""}>
      <div className="editor-page" data-testid="editor">
        <div className="editor-toolbar">
          <div>
            <p className="kicker">{project ? tradeLabel(project.trade) : "Project"} {busy ? "· updating" : ""}</p>
            <h1>{project ? project.name : "Loading…"}</h1>
          </div>
          <div className="row">
            {["select", "door", "window", "cabinet", "removal"].map((name) => (
              <button key={name} type="button" className={tool === name ? "btn small tool on" : "btn-ghost small"} onClick={() => setTool(name)}>
                {name === "select" ? "Move" : name[0].toUpperCase() + name.slice(1)}
              </button>
            ))}
            <button type="button" className="btn-ghost small" onClick={() => setExportsOpen((open) => !open)} data-testid="export-menu">Export</button>
            <button type="button" className="btn small" onClick={makeShare} data-testid="share-open">Share quote</button>
          </div>
        </div>
        <div className="plan-card card">
          {stories.length > 1 ? (
            <div className="story-bar" data-testid="story-switcher">
              {stories.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={item.id === activeStory ? "btn small tool on" : "btn-ghost small"}
                  data-testid={`story-${item.id}`}
                  onClick={() => { setStory(item.id); setSublevel(""); }}
                >
                  {item.name}{(item.sublevels || []).length ? ` (${item.sublevels.length} levels)` : ""}
                </button>
              ))}
              {sublevels.length ? (
                <span className="row" data-testid="sublevel-switcher" style={{ gap: 6 }}>
                  <span className="muted">Level:</span>
                  {[{ id: "", name: "Both" }, ...sublevels].map((item) => (
                    <button
                      key={item.id || "all"}
                      type="button"
                      className={item.id === activeSublevel ? "btn small tool on" : "btn-ghost small"}
                      data-testid={`sublevel-${item.id || "all"}`}
                      onClick={() => setSublevel(item.id)}
                    >
                      {item.name}
                    </button>
                  ))}
                </span>
              ) : null}
              {active && active.note ? <p className="muted story-note" data-testid="story-note">{active.note}</p> : null}
            </div>
          ) : null}
          {(geometry && geometry.layers || []).length ? (
            <div className="story-bar layer-bar" data-testid="layer-toggles">
              <span className="muted">Show:</span>
              {geometry.layers.map((layer) => (
                <label key={layer.id} className="layer-toggle">
                  <input
                    type="checkbox"
                    data-testid={`layer-${layer.id}`}
                    checked={!!layers[layer.id]}
                    onChange={(event) => setPickedLayers((prev) => ({ ...prev, [layer.id]: event.target.checked }))}
                  />
                  {layer.name}
                </label>
              ))}
            </div>
          ) : null}
          {plan ? <PlanCanvas geometry={plan} tool={tool} onCommit={commit} /> : <p className="muted" style={{ padding: 16 }}>Loading the plan…</p>}
        </div>
        <Viewer3D projectId={id} refreshKey={glbKey} />
        <aside className="side card">
          <div className="tabs">
            {["quote", "takeoff", "checks", "internal"].map((name) => (
              <button key={name} type="button" className={tab === name ? "on" : ""} onClick={() => setTab(name)} data-testid={`tab-${name}`}>
                {name === "internal" ? "Internal" : name[0].toUpperCase() + name.slice(1)}
              </button>
            ))}
          </div>
          <div className="side-body">
            {error ? <p className="error">{error}</p> : null}
            {share ? <p className="banner draft">Client link: <a href={share}>{share}</a></p> : null}
            {exportsOpen ? (
              <div className="row" style={{ marginBottom: 10 }}>
                {EXPORTS.map(([kind, label]) => (
                  <button key={kind} type="button" className="btn-ghost small" data-testid={`export-${kind}`} onClick={() => download(kind)}>{label}</button>
                ))}
              </div>
            ) : null}
            {plan && tab !== "internal" ? (
              <div className="measures">
                {(plan.rooms || []).filter((room) => room.rectangular && !room.faint).map((room) => (
                  <div key={room.id}>
                    <label htmlFor={`w-${room.id}`} title={room.name}>
                      {room.label && room.label !== room.name ? <><b>{room.label}</b> · {room.name}</> : room.name} width (ft)
                    </label>
                    <input
                      id={`w-${room.id}`}
                      data-testid={`room-width-${room.id}`}
                      key={`${room.id}-w-${room.w}`}
                      type="number"
                      step="0.5"
                      min="3"
                      defaultValue={(room.w / 12).toFixed(2)}
                      onBlur={(event) => {
                        const inches = parseFloat(event.target.value) * 12;
                        if (Number.isFinite(inches) && Math.abs(inches - room.w) > 0.4) {
                          commit([{ op: "set_room_dim", room: room.id, key: "w", inches }], { settle: true });
                        }
                      }}
                    />
                    <span className="muted">{feetIn(room.w)}</span>
                  </div>
                ))}
                {geometry.deck ? (
                  <div>
                    <label htmlFor="deck-width">Deck width (ft)</label>
                    <input
                      id="deck-width"
                      data-testid="deck-width"
                      key={`deck-${geometry.deck.width}`}
                      type="number"
                      step="0.5"
                      min="4"
                      defaultValue={(geometry.deck.width / 12).toFixed(2)}
                      onBlur={(event) => {
                        const inches = parseFloat(event.target.value) * 12;
                        if (Number.isFinite(inches) && Math.abs(inches - geometry.deck.width) > 0.4) {
                          commit([{ op: "set_deck", width: inches }], { settle: true });
                        }
                      }}
                    />
                  </div>
                ) : null}
                {geometry.roof ? (
                  <div>
                    <label htmlFor="roof-length">Roof length (ft)</label>
                    <input
                      id="roof-length"
                      data-testid="roof-length"
                      key={`roof-${geometry.roof.length}`}
                      type="number"
                      step="1"
                      min="6"
                      defaultValue={(geometry.roof.length / 12).toFixed(2)}
                      onBlur={(event) => {
                        const inches = parseFloat(event.target.value) * 12;
                        if (Number.isFinite(inches) && Math.abs(inches - geometry.roof.length) > 0.4) {
                          commit([{ op: "set_roof", length: inches }], { settle: true });
                        }
                      }}
                    />
                  </div>
                ) : null}
              </div>
            ) : null}

            {tab === "quote" && quote ? (
              <div data-testid="quote-panel">
                {view.held ? <div className="banner draft">DRAFT — not a firm price. {view.hold_reason}</div> : <div className="banner" style={{ background: "var(--green-soft)", color: "var(--green)" }}>Ready to send</div>}
                <div className="muted">{quote.est_no} · valid {quote.valid_days} days</div>
                {quote.sections.map((section) => (
                  <div className="line" key={section.name}><span /><span>{section.name}</span><b>{money(section.price)}</b></div>
                ))}
                {quote.lines.slice(0, 8).map((line) => (
                  <div className="line" key={`${line.code}-${line.desc}`}>
                    <code>{line.code}</code>
                    <span>{line.desc}{line.allowance ? " (allowance)" : ""}</span>
                    <span>{money(line.price)}</span>
                  </div>
                ))}
                <div className="quote-total"><span>Client total</span><b data-testid="quote-total">{money(quote.total)}</b></div>
                <p className="group-title">Payment schedule</p>
                {quote.payment.map((row) => (
                  <div className="line" key={row.label}><span>{Math.round(row.pct * 100)}%</span><span>{row.label}</span><span>{money(row.amount)}</span></div>
                ))}
                <p className="disclaimer">{quote.disclaimer}</p>
              </div>
            ) : null}

            {tab === "takeoff" && view ? (
              <div>
                {view.takeoff.map((row) => (
                  <div className="line" key={row.code}>
                    <code>{row.code}</code>
                    <span>{row.desc}<br /><span className="muted">{row.basis}</span></span>
                    <span>{row.qty.toLocaleString(undefined, { maximumFractionDigits: 1 })} {row.unit}</span>
                  </div>
                ))}
              </div>
            ) : null}

            {tab === "checks" && view ? (
              <div data-testid="checks-panel">
                <p className="muted">{view.summary.pass} pass · {view.summary.warn} warn · {view.summary.fail} fail · {view.summary.flag} flag</p>
                {view.summary.fail ? <p className="banner bad">Failing checks hold the client quote as a draft.</p> : null}
                <p className="group-title">Engineer review</p>
                {view.pe_flags.length ? view.pe_flags.map((check) => (
                  <div className={`check ${check.level}`} key={check.text}><div className="lvl">{check.level}</div>{check.text}</div>
                )) : <p className="muted">No grouped PE flags on this model.</p>}
                <p className="group-title">All checks</p>
                {view.checks.map((check) => (
                  <div className={`check ${check.level}`} key={`${check.level}-${check.text}`}>
                    <div className="lvl">{check.level}{check.ref ? ` · ${check.ref}` : ""}</div>
                    {check.text}
                  </div>
                ))}
              </div>
            ) : null}

            {tab === "internal" && internal ? (
              <div data-testid="internal-panel">
                <div className="banner internal">{internal.banner}</div>
                <div className="stats" style={{ gridTemplateColumns: "1fr 1fr", marginBottom: 10 }}>
                  <div className="stat"><b>{money(internal.cost)}</b><span>Our cost</span></div>
                  <div className="stat"><b>{money(internal.price)}</b><span>Client price</span></div>
                  <div className="stat"><b>{money(internal.profit)}</b><span>Profit</span></div>
                  <div className="stat"><b>{(internal.margin * 100).toFixed(1)}%</b><span>Margin</span></div>
                </div>
                {internal.lines.map((line) => (
                  <div className="line" key={line.code}>
                    <code>{line.code}</code>
                    <span>{line.desc}<br /><span className="muted">{money(line.material_unit)} mat · {line.labor_hr_unit} hr · {(line.markup * 100).toFixed(0)}% markup</span></span>
                    <span>{money(line.cost)}</span>
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        </aside>
      </div>
    </Shell>
  );
}
