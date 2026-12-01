"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";

const COLORS = {
  Architecture: "#cfc8bb",
  Framing: "#d9a35f",
  Concrete: "#a8a8a3",
  Roofing: "#555a66",
  Electrical: "#f2bf1a",
  Plumbing: "#2666f2",
  HVAC: "#8c99a6",
  Finishes: "#1f3d6b",
};

export default function Viewer3D({ projectId, refreshKey }) {
  const mount = useRef(null);
  const [trades, setTrades] = useState([]);
  const [hidden, setHidden] = useState({});
  const [info, setInfo] = useState(null);
  const [note, setNote] = useState("");
  const [phase, setPhase] = useState("proposed");
  const apiRef = useRef({});

  useEffect(() => {
    const host = mount.current;
    if (!host || !projectId) return undefined;
    let dead = false;
    let cleanup = () => {};
    (async () => {
      const THREE = await import("three");
      const { OrbitControls } = await import("three/examples/jsm/controls/OrbitControls.js");
      const { GLTFLoader } = await import("three/examples/jsm/loaders/GLTFLoader.js");
      const response = await api(`/api/projects/${projectId}/export/glb`);
      if (!response.ok || dead) return;
      const buffer = await response.arrayBuffer();
      if (dead) return;
      const renderer = new THREE.WebGLRenderer({ antialias: true, canvas: host.querySelector("canvas"), preserveDrawingBuffer: true });
      const width = host.clientWidth || 640;
      const height = host.clientHeight || 280;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height, false);
      const scene = new THREE.Scene();
      scene.background = new THREE.Color("#eef2f6");
      const camera = new THREE.PerspectiveCamera(40, width / height, 0.05, 2000);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 0.9));
      const sun = new THREE.DirectionalLight(0xffffff, 0.7);
      sun.position.set(30, 50, 20);
      scene.add(sun);
      const controls = new OrbitControls(camera, renderer.domElement);
      const items = [];
      const loader = new GLTFLoader();
      loader.parse(buffer, "", (gltf) => {
        if (dead) return;
        gltf.scene.traverse((object) => {
          const own = object.userData && object.userData.trade ? object.userData : null;
          const parent = object.parent && object.parent.userData && object.parent.userData.trade ? object.parent.userData : null;
          const extras = own || parent;
          if ((object.isMesh || object.isLine) && extras) {
            object.userData.ex = extras;
            items.push(object);
          }
        });
        scene.add(gltf.scene);
        const box = new THREE.Box3().setFromObject(gltf.scene);
        const sphere = box.getBoundingSphere(new THREE.Sphere());
        const dist = sphere.radius / Math.sin((camera.fov * Math.PI / 180) / 2) * 1.15;
        camera.near = Math.max(0.01, dist / 200);
        camera.far = dist * 20;
        camera.position.copy(sphere.center).add(new THREE.Vector3(0.85, 0.7, 1).normalize().multiplyScalar(dist));
        camera.updateProjectionMatrix();
        controls.target.copy(sphere.center);
        controls.update();
        host.dataset.ready = "1";
        const grid = new THREE.GridHelper(Math.max(4, Math.ceil(sphere.radius * 3)), 12, 0xc5ced8, 0xdde3ea);
        grid.position.set(sphere.center.x, box.min.y - 0.001, sphere.center.z);
        scene.add(grid);
        const names = [];
        items.forEach((object) => {
          if (!names.includes(object.userData.ex.trade)) names.push(object.userData.ex.trade);
        });
        setTrades(names);
        const issues = (gltf.parser && gltf.parser.json && gltf.parser.json.scenes && gltf.parser.json.scenes[0].extras && gltf.parser.json.scenes[0].extras.issues) || [];
        setNote(issues[0] || "Click any item. MEP routing is schematic, not engineered.");
        apiRef.current.apply = () => {
          const hide = apiRef.current.hidden || {};
          const mode = apiRef.current.phase || "proposed";
          items.forEach((object) => {
            const extras = object.userData.ex;
            let visible = !hide[extras.trade];
            if (mode === "existing" && extras.phase === "new") visible = false;
            if (extras.phase === "removed" && mode !== "existing") {
              object.material = object.material.clone();
              object.material.transparent = true;
              object.material.opacity = 0.28;
              visible = visible && !hide.__ghost;
            }
            object.visible = visible;
          });
        };
        apiRef.current.apply();
      });
      const ray = new THREE.Raycaster();
      const mouse = new THREE.Vector2();
      function pick(event) {
        const rect = renderer.domElement.getBoundingClientRect();
        mouse.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
        mouse.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
        ray.setFromCamera(mouse, camera);
        const hit = ray.intersectObjects(items.filter((object) => object.visible), false)[0];
        if (!hit) {
          setInfo(null);
          return;
        }
        const extras = hit.object.userData.ex;
        setInfo(extras);
      }
      renderer.domElement.addEventListener("pointerup", pick);
      let frame = 0;
      const loop = () => {
        frame = requestAnimationFrame(loop);
        controls.update();
        renderer.render(scene, camera);
      };
      loop();
      const onResize = () => {
        const w = host.clientWidth || 640;
        const h = host.clientHeight || 280;
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h, false);
      };
      window.addEventListener("resize", onResize);
      cleanup = () => {
        cancelAnimationFrame(frame);
        window.removeEventListener("resize", onResize);
        renderer.domElement.removeEventListener("pointerup", pick);
        controls.dispose();
        renderer.dispose();
      };
    })();
    return () => {
      dead = true;
      cleanup();
    };
  }, [projectId, refreshKey]);

  useEffect(() => {
    apiRef.current.hidden = hidden;
    apiRef.current.phase = phase;
    if (apiRef.current.apply) apiRef.current.apply();
  }, [hidden, phase]);

  return (
    <div className="viewer-card card" ref={mount} data-testid="viewer">
      <canvas data-testid="viewer-canvas" />
      <div className="layers">
        <div style={{ marginBottom: 6 }}>
          <select value={phase} onChange={(event) => setPhase(event.target.value)} aria-label="Phase">
            <option value="proposed">Proposed</option>
            <option value="existing">Existing</option>
          </select>
        </div>
        {trades.map((trade) => (
          <label key={trade}>
            <input
              type="checkbox"
              checked={!hidden[trade]}
              onChange={(event) => setHidden((prev) => ({ ...prev, [trade]: !event.target.checked }))}
            />
            <span className="swatch" style={{ background: COLORS[trade] || "#999" }} />
            {trade}
          </label>
        ))}
        <p className="muted" style={{ margin: "6px 0 0" }}>{note}</p>
      </div>
      {info ? (
        <div className="inspect" data-testid="inspect">
          <strong>{info.name}</strong>
          <div>Trade: {info.trade}</div>
          <div>Type: {info.type}</div>
          <div>Quote code: {info.code || "not in this quote"}</div>
          <div>Phase: {info.phase}</div>
          {info.schematic ? <p className="error">Schematic design intent, not engineered.</p> : null}
          <button type="button" className="btn-ghost small" onClick={() => setInfo(null)}>Close</button>
        </div>
      ) : null}
    </div>
  );
}
