"use client";

import { useEffect, useRef, useState } from "react";
import { feetIn } from "../lib/format";

function nearestSide(point, sides) {
  let best = null;
  let bestDist = 14;
  for (const side of sides || []) {
    const vx = side.x2 - side.x1;
    const vy = side.y2 - side.y1;
    const len2 = vx * vx + vy * vy || 1;
    let t = ((point.x - side.x1) * vx + (point.y - side.y1) * vy) / len2;
    t = Math.max(0, Math.min(1, t));
    const px = side.x1 + t * vx;
    const py = side.y1 + t * vy;
    const dist = Math.hypot(point.x - px, point.y - py);
    if (dist < bestDist) {
      best = side;
      bestDist = dist;
    }
  }
  return best;
}

// Short room labels must fit inside the room; the full name is the tooltip.
function labelSize(text, width, height) {
  const chars = Math.max(1, String(text || "").length);
  return Math.max(3.5, Math.min(9, (width * 0.8) / (chars * 0.62), height * 0.35));
}

function insidePoly(x, y, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i, i += 1) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / ((yj - yi) || 1e-9) + xi) inside = !inside;
  }
  return inside;
}

function edgeDistance(x, y, poly) {
  let best = Infinity;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i, i += 1) {
    const [ax, ay] = poly[j];
    const [bx, by] = poly[i];
    const vx = bx - ax;
    const vy = by - ay;
    const t = Math.max(0, Math.min(1, ((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy || 1)));
    best = Math.min(best, Math.hypot(x - (ax + t * vx), y - (ay + t * vy)));
  }
  return best;
}

// Label point for an L- or U-shaped room: the inside point farthest from every wall (coarse grid).
function labelPoint(poly) {
  const xs = poly.map((p) => p[0]);
  const ys = poly.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  let best = null;
  const n = 24;
  for (let i = 0; i <= n; i += 1) {
    for (let j = 0; j <= n; j += 1) {
      const x = x0 + ((x1 - x0) * i) / n;
      const y = y0 + ((y1 - y0) * j) / n;
      if (!insidePoly(x, y, poly)) continue;
      const d = edgeDistance(x, y, poly);
      if (!best || d > best.d) best = { x, y, d };
    }
  }
  return best || { x: (x0 + x1) / 2, y: (y0 + y1) / 2, d: Math.min(x1 - x0, y1 - y0) / 2 };
}

function componentFill(item) {
  if (item.kind === "stair") return "#efe3cc";
  if (item.kind === "screen") return "#b7d4cf";
  if (item.kind === "chimney") return "#a38478";
  if (item.kind === "post" || item.kind === "railing") return "#6d645c";
  if (item.layer === "fixtures") return "#ece3d3";
  return "#e4dccf";
}

export default function PlanCanvas({ geometry, tool, onCommit }) {
  const svgRef = useRef(null);
  const drag = useRef(null);
  const geoRef = useRef(geometry);
  const [preview, setPreview] = useState(null);
  geoRef.current = geometry;

  function toModel(event) {
    const svg = svgRef.current;
    const g = geoRef.current;
    const bounds = g.bounds;
    const rect = svg.getBoundingClientRect();
    const width = bounds.maxx - bounds.minx;
    const height = bounds.maxy - bounds.miny;
    const x = bounds.minx + ((event.clientX - rect.left) / rect.width) * width;
    const fy = ((event.clientY - rect.top) / rect.height) * height;
    const y = g.y_down ? bounds.miny + fy : bounds.maxy - fy;
    return { x, y };
  }

  function delta(event, start) {
    const svg = svgRef.current;
    const g = geoRef.current;
    const bounds = g.bounds;
    const rect = svg.getBoundingClientRect();
    const width = bounds.maxx - bounds.minx;
    const height = bounds.maxy - bounds.miny;
    const dy = ((event.clientY - start.cy) / rect.height) * height;
    return {
      dx: ((event.clientX - start.cx) / rect.width) * width,
      dy: g.y_down ? dy : -dy,
    };
  }

  function opsFor(state) {
    if (state.kind === "room") {
      const next = Math.max(36, state.start + (state.key === "w" ? state.dx : state.dy));
      return [{ op: "set_room_dim", room: state.room, key: state.key, inches: Math.round(next * 4) / 4 }];
    }
    if (state.kind === "opening") {
      const shift = state.axis === "h" ? state.dx : state.dy;
      return [{ op: "set_opening", index: state.index, offset: Math.max(0, Math.round((state.start + shift) * 4) / 4) }];
    }
    if (state.kind === "island") {
      return [{
        op: "set_island",
        x: Math.max(0, Math.round((state.x0 + state.dx) * 4) / 4),
        y: Math.max(0, Math.round((state.y0 + state.dy) * 4) / 4),
      }];
    }
    if (state.kind === "run") {
      const shift = state.axis === "h" ? state.dx : state.dy;
      return [{ op: "set_run", which: state.which, index: state.index, offset: Math.max(0, Math.round((state.start + shift) * 4) / 4) }];
    }
    if (state.kind === "deck") {
      const next = Math.max(48, state.start + (state.key === "width" ? state.dx : state.dy));
      return [{ op: "set_deck", [state.key]: Math.round(next * 4) / 4 }];
    }
    if (state.kind === "roof") {
      const next = Math.max(72, state.start + (state.key === "length" ? state.dx : state.dy));
      return [{ op: "set_roof", [state.key]: Math.round(next * 4) / 4 }];
    }
    return [];
  }

  useEffect(() => {
    function move(event) {
      const state = drag.current;
      if (!state) return;
      const moved = delta(event, state);
      state.dx = moved.dx;
      state.dy = moved.dy;
      state.moved = state.moved || Math.hypot(event.clientX - state.cx, event.clientY - state.cy) > 3;
      const inches = state.kind === "room"
        ? state.start + (state.key === "w" ? state.dx : state.dy)
        : state.kind === "deck"
          ? state.start + (state.key === "width" ? state.dx : state.dy)
          : state.kind === "roof"
            ? state.start + (state.key === "length" ? state.dx : state.dy)
            : null;
      setPreview(inches != null ? feetIn(inches) : null);
    }
    function up(event) {
      const state = drag.current;
      if (!state) return;
      drag.current = null;
      setPreview(null);
      if (!state.moved && state.click) {
        state.click(event);
        return;
      }
      const ops = opsFor(state);
      if (ops.length) onCommit(ops, { settle: true });
    }
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
  }, [onCommit]);

  if (!geometry) return null;
  const { bounds } = geometry;
  const yDown = !!geometry.y_down;
  const vbw = bounds.maxx - bounds.minx;
  const vbh = bounds.maxy - bounds.miny;
  const vb = `0 0 ${vbw} ${vbh}`;
  const X = (x) => x - bounds.minx;
  const Y = (y) => (yDown ? y - bounds.miny : bounds.maxy - y);
  // Screen top of a model box that spans y0..y1.
  const T = (y0, y1) => (yDown ? Y(y0) : Y(y1));
  // As-built (surveyed) plans get short labels, small handles and layers. Other projects draw as before.
  const compact = yDown || (geometry.layers || []).length > 0;
  const unit = Math.max(vbw, vbh) / 600; // screen-independent stroke/marker scale
  const pts = (poly) => (poly || []).map(([x, y]) => `${X(x)},${Y(y)}`).join(" ");

  function begin(event, spec) {
    event.preventDefault();
    event.stopPropagation();
    drag.current = { ...spec, cx: event.clientX, cy: event.clientY, dx: 0, dy: 0, moved: false };
  }

  function place(event) {
    if (tool === "select" || !geometry.sides) return;
    const point = toModel(event);
    const side = nearestSide(point, geometry.sides);
    if (!side) return;
    const along = side.axis === "h" ? point.x - side.lo : point.y - side.lo;
    const offset = Math.max(0, Math.min(Math.max(0, side.length - 30), along));
    if (tool === "door" || tool === "window") {
      onCommit([{
        op: "add_opening",
        type: tool === "door" ? "door" : "window",
        room: side.room,
        side: side.side,
        offset,
        width: tool === "door" ? 32 : 36,
      }], { settle: true });
    } else if (tool === "cabinet") {
      onCommit([{ op: "add_run", which: "base_runs", room: side.room, side: side.side, offset, length: 72 }], { settle: true });
    } else if (tool === "removal") {
      onCommit([{ op: "add_removal", room: side.room, side: side.side, offset, length: Math.min(96, Math.max(24, side.length - offset)) }], { settle: true });
    }
  }

  const components = geometry.components || [];
  const stairRuns = geometry.stair_runs || [];
  const arrowX = 12 * unit;
  const arrowTop = 6 * unit;
  const arrowLen = 18 * unit;

  return (
    <svg
      ref={svgRef}
      viewBox={vb}
      data-testid="plan-canvas"
      data-y-down={yDown ? "1" : "0"}
      onPointerDown={(event) => {
        if (tool === "select") return;
        drag.current = { kind: "click", cx: event.clientX, cy: event.clientY, dx: 0, dy: 0, moved: false, click: place };
      }}
    >
      <defs>
        <pattern id="remove-hatch" width="8" height="8" patternUnits="userSpaceOnUse">
          <path d="M0 8 L8 0" stroke="#b5523a" strokeWidth="1" />
        </pattern>
        <marker id="stair-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" fill="#6b4b2a" />
        </marker>
      </defs>
      {(geometry.ghost || []).map((room) => (
        <polygon key={`ghost-${room.id}`} points={pts(room.poly)} fill="none" stroke="#b9b0a4" strokeWidth={0.8 * unit} strokeDasharray={`${4 * unit} ${3 * unit}`} data-testid="plan-ghost">
          <title>{`${room.name} (floor above)`}</title>
        </polygon>
      ))}
      {(geometry.slabs || []).map((slab) => (
        <polygon
          key={slab.id}
          points={pts(slab.poly)}
          fill="#d7c4a8"
          stroke="#8a7355"
          strokeWidth="1"
          opacity="0.45"
          data-testid="plan-slab"
        >
          <title>{slab.name}</title>
        </polygon>
      ))}
      {(geometry.rooms || []).map((room) => (
        <polygon
          key={room.id}
          points={pts(room.poly)}
          fill={room.faint ? "#faf8f4" : "#f4efe4"}
          stroke="#d9d0c3"
          strokeWidth="0.6"
          opacity={room.faint ? 0.6 : 1}
        >
          <title>{room.name}</title>
        </polygon>
      ))}
      {geometry.deck ? (
        <rect x={X(0)} y={T(0, geometry.deck.depth)} width={geometry.deck.width} height={geometry.deck.depth} fill="#e7d7bf" stroke="#6b5344" strokeWidth="2" />
      ) : null}
      {geometry.roof ? (
        <rect x={X(0)} y={T(0, geometry.roof.width)} width={geometry.roof.length} height={geometry.roof.width} fill="#d9dee6" stroke="#3d4654" strokeWidth="2" />
      ) : null}
      {(geometry.walls || []).map((wall) => (
        <rect
          key={wall.id}
          x={X(wall.rect[0])}
          y={T(wall.rect[1], wall.rect[3])}
          width={wall.rect[2] - wall.rect[0]}
          height={wall.rect[3] - wall.rect[1]}
          fill={wall.exterior ? "#2c3338" : "#c3bbb2"}
          opacity={wall.faint ? 0.3 : 1}
        />
      ))}
      {(geometry.removals || []).map((removal) => removal.rect && (
        <rect
          key={`r${removal.index}`}
          x={X(removal.rect[0])}
          y={T(removal.rect[1], removal.rect[3])}
          width={Math.max(1, removal.rect[2] - removal.rect[0])}
          height={Math.max(1, removal.rect[3] - removal.rect[1])}
          fill="url(#remove-hatch)"
          stroke="#b5523a"
          strokeWidth="0.8"
        />
      ))}
      {(geometry.fixtures || []).map((fixture, index) => (
        <rect
          key={`${fixture.kind}-${index}`}
          x={X(fixture.rect[0])}
          y={T(fixture.rect[1], fixture.rect[3])}
          width={fixture.rect[2] - fixture.rect[0]}
          height={fixture.rect[3] - fixture.rect[1]}
          fill={fixture.kind === "island" ? "#e2c27a" : fixture.kind === "upper" ? "#f3e6c4" : "#edd9a8"}
          stroke="#8a6a32"
          strokeWidth="0.7"
          onPointerDown={(event) => {
            if (tool !== "select") return;
            if (fixture.kind === "island") begin(event, { kind: "island", x0: fixture.x, y0: fixture.y });
            else if (fixture.which) begin(event, { kind: "run", which: fixture.which, index: fixture.index, axis: fixture.axis, start: fixture.offset });
          }}
        />
      ))}
      {components.map((item) => (
        <rect
          key={item.id}
          data-testid="plan-piece"
          data-layer={item.layer || ""}
          x={X(item.x)}
          y={T(item.y, item.y + item.d)}
          width={Math.max(1.5, item.w)}
          height={Math.max(1.5, item.d)}
          fill={componentFill(item)}
          stroke={item.kind === "stair" ? "#6b4b2a" : "#8a8178"}
          strokeWidth={item.kind === "trim" ? 0.4 : 0.7}
          opacity={item.kind === "trim" ? 0.55 : 0.9}
        >
          <title>{item.name}</title>
        </rect>
      ))}
      {stairRuns.map((run) => {
        const p = run.points || [];
        if (p.length < 2) return null;
        const [sx, sy] = p[0];
        return (
          <g key={`run-${run.id}-${run.story}`} data-testid="stair-run">
            <polyline
              points={p.map(([x, y]) => `${X(x)},${Y(y)}`).join(" ")}
              fill="none"
              stroke="#6b4b2a"
              strokeWidth={1.1 * unit}
              markerEnd="url(#stair-arrow)"
            />
            <circle cx={X(sx)} cy={Y(sy)} r={2 * unit} fill="#6b4b2a" />
            <text x={X(sx)} y={Y(sy) - 3 * unit} textAnchor="middle" fontSize={5 * unit} fill="#6b4b2a">UP</text>
          </g>
        );
      })}
      {(geometry.roofs || []).map((roof) => (
        <polygon
          key={roof.id}
          points={pts(roof.footprint)}
          fill="none"
          stroke="#5c6b7a"
          strokeWidth="1.2"
          strokeDasharray="6 4"
          data-testid="plan-roof"
        >
          <title>{roof.name}</title>
        </polygon>
      ))}
      {(geometry.openings || []).map((opening) => opening.rect && (
        <rect
          key={`o${opening.index}`}
          x={X(opening.rect[0])}
          y={T(opening.rect[1], opening.rect[3])}
          width={Math.max(2, opening.rect[2] - opening.rect[0])}
          height={Math.max(4, opening.rect[3] - opening.rect[1])}
          fill={opening.kind === "window" ? "#8ec4e0" : "#f7f4ee"}
          stroke="#1f4e79"
          strokeWidth="1"
          opacity={opening.faint ? 0.35 : 1}
          onPointerDown={(event) => {
            if (tool !== "select") return;
            const side = (geometry.sides || []).find((item) => item.room === opening.room && item.side === opening.side);
            begin(event, { kind: "opening", index: opening.index, axis: side ? side.axis : "h", start: opening.offset });
          }}
        />
      ))}
      {(geometry.rooms || []).filter((room) => !room.rectangular).map((room) => {
        const cx = room.poly.reduce((sum, point) => sum + point[0], 0) / room.poly.length;
        const cy = room.poly.reduce((sum, point) => sum + point[1], 0) / room.poly.length;
        if (!compact) {
          return (
            <text key={`n${room.id}`} x={X(cx)} y={Y(cy)} textAnchor="middle" fontSize="9" fill="#3c342c">
              {room.name}
            </text>
          );
        }
        const text = room.label || room.name;
        const spot = labelPoint(room.poly);
        return (
          <text key={`n${room.id}`} data-testid="room-label" x={X(spot.x)} y={Y(spot.y)} textAnchor="middle" dominantBaseline="middle" fontSize={labelSize(text, spot.d * 2, spot.d * 2)} fill="#3c342c" opacity={room.faint ? 0.45 : 1}>
            <title>{room.name}</title>
            {text}
          </text>
        );
      })}
      {!compact ? (geometry.rooms || []).filter((room) => room.rectangular).map((room) => (
        <g key={`h${room.id}`}>
          <circle
            cx={X(room.maxx)}
            cy={Y((room.miny + room.maxy) / 2)}
            r="7"
            fill="#14233a"
            onPointerDown={(event) => begin(event, { kind: "room", room: room.id, key: "w", start: room.w })}
          />
          <circle
            cx={X((room.minx + room.maxx) / 2)}
            cy={Y(room.maxy)}
            r="7"
            fill="#1f6f5c"
            onPointerDown={(event) => begin(event, { kind: "room", room: room.id, key: "d", start: room.d })}
          />
          <text x={X((room.minx + room.maxx) / 2)} y={Y((room.miny + room.maxy) / 2)} textAnchor="middle" fontSize="9" fill="#3c342c">
            {room.name}
          </text>
          <text x={X(room.maxx) + 10} y={Y((room.miny + room.maxy) / 2)} fontSize="7" fill="#14233a">
            {feetIn(room.w)}
          </text>
        </g>
      )) : null}
      {compact ? (geometry.rooms || []).filter((room) => room.rectangular).map((room) => {
        const text = room.label || room.name;
        const small = Math.min(room.w, room.d);
        // Handles shrink with the room and sit on the right and far edges, away from the centered label.
        const r = Math.max(2.5, Math.min(7, small * 0.08));
        const showDim = room.w >= 54 && room.d >= 42 && !room.faint;
        const midY = (room.miny + room.maxy) / 2;
        return (
          <g key={`h${room.id}`} opacity={room.faint ? 0.45 : 1}>
            {room.faint ? null : (
              <>
                <circle
                  cx={X(room.maxx) - r * 1.2}
                  cy={Y(midY)}
                  r={r}
                  fill="#14233a"
                  data-testid="handle-w"
                  onPointerDown={(event) => begin(event, { kind: "room", room: room.id, key: "w", start: room.w })}
                >
                  <title>{`${room.name}: drag to change width`}</title>
                </circle>
                <circle
                  cx={X((room.minx + room.maxx) / 2)}
                  cy={Y(room.maxy) + (yDown ? -r * 1.2 : r * 1.2)}
                  r={r}
                  fill="#1f6f5c"
                  data-testid="handle-d"
                  onPointerDown={(event) => begin(event, { kind: "room", room: room.id, key: "d", start: room.d })}
                >
                  <title>{`${room.name}: drag to change depth`}</title>
                </circle>
              </>
            )}
            <text data-testid="room-label" x={X((room.minx + room.maxx) / 2)} y={Y(midY)} textAnchor="middle" dominantBaseline="middle" fontSize={labelSize(text, room.w - 4 * r, room.d)} fill="#3c342c">
              <title>{room.name}</title>
              {text}
            </text>
            {showDim ? (
              <text x={X((room.minx + room.maxx) / 2)} y={Y(midY) + labelSize(text, room.w - 4 * r, room.d) + 1} textAnchor="middle" dominantBaseline="hanging" fontSize="6" fill="#14233a">
                {feetIn(room.w)} × {feetIn(room.d)}
              </text>
            ) : null}
          </g>
        );
      }) : null}
      {geometry.deck ? (
        <g>
          <circle cx={X(geometry.deck.width)} cy={Y(geometry.deck.depth / 2)} r="7" fill="#14233a" onPointerDown={(event) => begin(event, { kind: "deck", key: "width", start: geometry.deck.width })} />
          <circle cx={X(geometry.deck.width / 2)} cy={Y(geometry.deck.depth)} r="7" fill="#1f6f5c" onPointerDown={(event) => begin(event, { kind: "deck", key: "depth", start: geometry.deck.depth })} />
          <text x={X(geometry.deck.width / 2)} y={Y(geometry.deck.depth / 2)} textAnchor="middle" fontSize="10">{feetIn(geometry.deck.width)} × {feetIn(geometry.deck.depth)}</text>
        </g>
      ) : null}
      {geometry.roof ? (
        <g>
          <circle cx={X(geometry.roof.length)} cy={Y(geometry.roof.width / 2)} r="7" fill="#14233a" onPointerDown={(event) => begin(event, { kind: "roof", key: "length", start: geometry.roof.length })} />
          <circle cx={X(geometry.roof.length / 2)} cy={Y(geometry.roof.width)} r="7" fill="#1f6f5c" onPointerDown={(event) => begin(event, { kind: "roof", key: "width", start: geometry.roof.width })} />
          <text x={X(geometry.roof.length / 2)} y={Y(geometry.roof.width / 2)} textAnchor="middle" fontSize="12">
            Roof {feetIn(geometry.roof.length)} × {feetIn(geometry.roof.width)}
          </text>
        </g>
      ) : null}
      {!compact ? (
        <g>
          <polygon points={`${X(bounds.minx + 18)},${Y(bounds.maxy - 18)} ${X(bounds.minx + 18)},${Y(bounds.maxy - 40)} ${X(bounds.minx + 14)},${Y(bounds.maxy - 34)} ${X(bounds.minx + 22)},${Y(bounds.maxy - 34)}`} fill="#14233a" />
          <text x={X(bounds.minx + 28)} y={Y(bounds.maxy - 28)} fontSize="8" fill="#14233a">N</text>
        </g>
      ) : (
      <g data-testid="north-arrow">
        {/* Plan north is screen-up. In a y-down (genome) plan that is the street face. */}
        <polygon points={`${arrowX},${arrowTop} ${arrowX - 4 * unit},${arrowTop + arrowLen} ${arrowX},${arrowTop + arrowLen * 0.75} ${arrowX + 4 * unit},${arrowTop + arrowLen}`} fill="#14233a" />
        <text x={arrowX + 6 * unit} y={arrowTop + 8 * unit} fontSize={7 * unit} fill="#14233a">N</text>
        {geometry.north_label ? (
          <text x={arrowX + 9 * unit} y={arrowTop + 6 * unit} fontSize={6 * unit} fill="#14233a">{geometry.north_label}</text>
        ) : null}
      </g>
      )}
      {preview ? (
        <text x="12" y="18" fontSize="10" fill="#8a5a12">{preview}</text>
      ) : null}
    </svg>
  );
}
