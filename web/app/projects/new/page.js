"use client";

import { useEffect, useState } from "react";
import Shell from "../../../components/Shell";
import { apiJson } from "../../../lib/api";

const COPY = {
  kitchen: "Cabinets, an island, and the wall between kitchen and dining.",
  bath: "Fixtures, clearances, and the hall door.",
  deck: "Joists, posts, stairs, and guards from the deck size.",
  roof: "Tear-off and shingles from the footprint and pitch.",
  house: "Exploratory single-story ranch. Additions are not a product yet.",
};

export default function NewProjectPage() {
  const [me, setMe] = useState(null);
  const [templates, setTemplates] = useState([]);
  const [trade, setTrade] = useState("kitchen");
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [address, setAddress] = useState("");
  const [jurisdiction, setJurisdiction] = useState("City of Columbus");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([apiJson("/api/auth/me"), apiJson("/api/templates")])
      .then(([user, rows]) => {
        setMe(user);
        setTemplates(rows);
      })
      .catch((err) => setError(err.message));
  }, []);

  async function create(event) {
    event.preventDefault();
    const chosen = templates.find((row) => row.trade === trade);
    if (!chosen) return;
    setBusy(true);
    setError("");
    try {
      const model = await apiJson(`/api/templates/${chosen.file}`);
      model.project = {
        ...(model.project || {}),
        name: name || model.project.name,
        client: client || model.project.client,
        address: address || model.project.address,
        jurisdiction: jurisdiction || model.project.jurisdiction || "City of Columbus",
      };
      const view = await apiJson("/api/projects", { method: "POST", body: JSON.stringify({ model }) });
      window.location.href = `/projects/${view.project.id}`;
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <Shell company={me ? me.company.name : ""}>
      <p className="kicker">New project</p>
      <h1 style={{ fontFamily: "var(--serif)", fontWeight: 600 }}>What are you pricing?</h1>
      <div className="trades" style={{ margin: "16px 0" }}>
        {templates.map((row) => (
          <button
            type="button"
            key={row.trade}
            className={trade === row.trade ? "trade on" : "trade"}
            data-testid={`trade-${row.trade}`}
            onClick={() => setTrade(row.trade)}
          >
            <strong>{row.title}</strong>
            <span className="muted">{COPY[row.trade]}</span>
          </button>
        ))}
      </div>
      <form className="card" style={{ padding: 16 }} onSubmit={create}>
        <div className="form-grid">
          <div>
            <label htmlFor="job-name">Project name</label>
            <input id="job-name" data-testid="wizard-name" value={name} onChange={(event) => setName(event.target.value)} placeholder="Kitchen remodel, 12th Ave" required />
          </div>
          <div>
            <label htmlFor="job-client">Client</label>
            <input id="job-client" data-testid="wizard-client" value={client} onChange={(event) => setClient(event.target.value)} required />
          </div>
          <div className="wide">
            <label htmlFor="job-address">Address</label>
            <input id="job-address" data-testid="wizard-address" value={address} onChange={(event) => setAddress(event.target.value)} required />
          </div>
          <div className="wide">
            <label htmlFor="job-jurisdiction">Jurisdiction</label>
            <input id="job-jurisdiction" value={jurisdiction} onChange={(event) => setJurisdiction(event.target.value)} />
          </div>
        </div>
        {error ? <p className="error">{error}</p> : null}
        <p>
          <button className="btn" data-testid="wizard-create" disabled={busy} type="submit">
            {busy ? "Building the model…" : "Create project"}
          </button>
        </p>
        <p className="muted">The wizard starts from the example of that trade. Change walls, openings, and cabinets on the plan.</p>
      </form>
    </Shell>
  );
}
