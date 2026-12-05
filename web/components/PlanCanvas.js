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

export default function PlanCanvas({ geometry, tool, onCommit }) {
  const svgRef = useRef(null);
  const drag = useRef(null);
  const geoRef = useRef(geometry);
  const [preview, setPreview] = useState(null);
  geoRef.current = geometry;

  function toModel(event) {
    const svg = svgRef.current;
    const bounds = geoRef.current.bounds;
    const rect = svg.getBoundingClientRect();
    const width = bounds.maxx - bounds.minx;
    const height = bounds.maxy - bounds.miny;
    const x = bounds.minx + ((event.clientX - rect.left) / rect.width) * width;
    const y = bounds.maxy - ((event.clientY - rect.top) / rect.height) * height;
    return { x, y };
  }

  function delta(event, start) {
    const svg = svgRef.current;
    const bounds = geoRef.current.bounds;
    const rect = svg.getBoundingClientRect();
    const width = bounds.maxx - bounds.minx;
    const height = bounds.maxy - bounds.miny;
    return {
      dx: ((event.clientX - start.cx) / rect.width) * width,
      dy: -((event.clientY - start.cy) / rect.height) * height,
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
  const vb = `0 0 ${bounds.maxx - bounds.minx} ${bounds.maxy - bounds.miny}`;
  const X = (x) => x - bounds.minx;
  const Y = (y) => bounds.maxy - y;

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

  return (
    <svg
      ref={svgRef}
      viewBox={vb}
      data-testid="plan-canvas"
      onPointerDown={(event) => {
        if (tool === "select") return;
        drag.current = { kind: "click", cx: event.clientX, cy: event.clientY, dx: 0, dy: 0, moved: false, click: place };
      }}
    >
      <defs>
        <pattern id="remove-hatch" width="8" height="8" patternUnits="userSpaceOnUse">
          <path d="M0 8 L8 0" stroke="#b5523a" strokeWidth="1" />
        </pattern>
      </defs>
      {(geometry.slabs || []).map((slab) => (
        <polygon
          key={slab.id}
          points={(slab.poly || []).map(([x, y]) => `${X(x)},${Y(y)}`).join(" ")}
          fill="#d7c4a8"
          stroke="#8a7355"
          strokeWidth="1"
          opacity="0.85"
        />
      ))}
      {(geometry.rooms || []).map((room) => (
        <polygon
          key={room.id}
          points={room.poly.map(([x, y]) => `${X(x)},${Y(y)}`).join(" ")}
          fill="#f4efe4"
          stroke="#d9d0c3"
          strokeWidth="0.6"
        />
      ))}
      {geometry.deck ? (
        <rect x={X(0)} y={Y(geometry.deck.depth)} width={geometry.deck.width} height={geometry.deck.depth} fill="#e7d7bf" stroke="#6b5344" strokeWidth="2" />
      ) : null}
      {geometry.roof ? (
        <rect x={X(0)} y={Y(geometry.roof.width)} width={geometry.roof.length} height={geometry.roof.width} fill="#d9dee6" stroke="#3d4654" strokeWidth="2" />
      ) : null}
      {(geometry.walls || []).map((wall) => (
        <rect
          key={wall.id}
          x={X(wall.rect[0])}
          y={Y(wall.rect[3])}
          width={wall.rect[2] - wall.rect[0]}
          height={wall.rect[3] - wall.rect[1]}
          fill={wall.exterior ? "#2c3338" : "#c3bbb2"}
        />
      ))}
      {(geometry.removals || []).map((removal) => removal.rect && (
        <rect
          key={`r${removal.index}`}
          x={X(removal.rect[0])}
          y={Y(removal.rect[3])}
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
          y={Y(fixture.rect[3])}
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
      {(geometry.components || []).map((item) => (
        <g key={item.id}>
          <rect
            x={X(item.x)}
            y={Y(item.y + item.d)}
            width={Math.max(1.5, item.w)}
            height={Math.max(1.5, item.d)}
            fill={item.kind === "stair" ? "#c4a574" : item.kind === "screen" ? "#b7d4cf" : item.kind === "chimney" ? "#a38478" : item.kind === "post" ? "#6d645c" : "#e4dccf"}
            stroke={item.kind === "stair" ? "#6b4b2a" : "#8a8178"}
            strokeWidth={item.kind === "trim" ? 0.4 : 0.8}
            opacity={item.kind === "trim" ? 0.55 : 0.9}
          />
          {item.kind === "stair" ? (
            <line x1={X(item.x)} y1={Y(item.y)} x2={X(item.x + item.w)} y2={Y(item.y + item.d)} stroke="#6b4b2a" strokeWidth="0.6" />
          ) : null}
        </g>
      ))}
      {(geometry.roofs || []).map((roof) => (
        <polygon
          key={roof.id}
          points={(roof.footprint || []).map(([x, y]) => `${X(x)},${Y(y)}`).join(" ")}
          fill="none"
          stroke="#5c6b7a"
          strokeWidth="1.2"
          strokeDasharray="6 4"
        />
      ))}
      {(geometry.openings || []).map((opening) => opening.rect && (
        <rect
          key={`o${opening.index}`}
          x={X(opening.rect[0])}
          y={Y(opening.rect[3])}
          width={Math.max(2, opening.rect[2] - opening.rect[0])}
          height={Math.max(4, opening.rect[3] - opening.rect[1])}
          fill={opening.kind === "window" ? "#8ec4e0" : "#f7f4ee"}
          stroke="#1f4e79"
          strokeWidth="1"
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
        return (
          <text key={`n${room.id}`} x={X(cx)} y={Y(cy)} textAnchor="middle" fontSize="9" fill="#3c342c">
            {room.name}
          </text>
        );
      })}
      {(geometry.rooms || []).filter((room) => room.rectangular).map((room) => (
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
      ))}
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
      <g>
        <polygon points={`${X(bounds.minx + 18)},${Y(bounds.maxy - 18)} ${X(bounds.minx + 18)},${Y(bounds.maxy - 40)} ${X(bounds.minx + 14)},${Y(bounds.maxy - 34)} ${X(bounds.minx + 22)},${Y(bounds.maxy - 34)}`} fill="#14233a" />
        <text x={X(bounds.minx + 28)} y={Y(bounds.maxy - 28)} fontSize="8" fill="#14233a">N</text>
      </g>
      {preview ? (
        <text x="12" y="18" fontSize="10" fill="#8a5a12">{preview}</text>
      ) : null}
    </svg>
  );
}
