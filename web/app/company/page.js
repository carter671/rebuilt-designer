"use client";

import { useEffect, useState } from "react";
import Shell from "../../components/Shell";
import { api, apiJson } from "../../lib/api";

export default function CompanyPage() {
  const [company, setCompany] = useState(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [member, setMember] = useState({ name: "", email: "", password: "" });

  useEffect(() => {
    apiJson("/api/company").then(setCompany).catch((err) => setError(err.message));
  }, []);

  function update(key, value) {
    setCompany((current) => ({ ...current, [key]: value }));
  }

  async function save(event) {
    event.preventDefault();
    setError("");
    setSaved("");
    try {
      const data = await apiJson("/api/company", {
        method: "PATCH",
        body: JSON.stringify({
          name: company.name,
          phone: company.phone,
          email: company.email,
          address: company.address,
          license: company.license,
          sample_label: company.sample_label,
          colors: company.colors,
          remodel: company.remodel,
          house: {
            labor_rate: Number(company.house.labor_rate),
            overhead: Number(company.house.overhead),
            profit: Number(company.house.profit),
            contingency: Number(company.house.contingency),
          },
          items: company.items.map((item) => ({
            code: item.code,
            material: Number(item.material),
            labor_hr: Number(item.labor_hr),
          })),
        }),
      });
      setCompany(data);
      setSaved("Saved. Open jobs were repriced from the book.");
    } catch (err) {
      setError(err.message);
    }
  }

  async function uploadLogo(event) {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    const response = await api("/api/company/logo", { method: "POST", body });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      setError(data.detail || "Logo upload failed");
      return;
    }
    setCompany((current) => ({ ...current, has_logo: true }));
    setSaved("Logo updated.");
  }

  async function addMember(event) {
    event.preventDefault();
    try {
      await apiJson("/api/company/members", { method: "POST", body: JSON.stringify(member) });
      const data = await apiJson("/api/company");
      setCompany(data);
      setMember({ name: "", email: "", password: "" });
    } catch (err) {
      setError(err.message);
    }
  }

  if (!company) {
    return <Shell><p className="muted">{error || "Loading company…"}</p></Shell>;
  }
  const owner = company.role === "owner";

  return (
    <Shell company={company.name}>
      <p className="kicker">Company</p>
      <h1 style={{ fontFamily: "var(--serif)", fontWeight: 600 }}>{company.name}</h1>
      <p className="muted">{company.ai.note}</p>
      {error ? <p className="error">{error}</p> : null}
      {saved ? <p className="banner" style={{ background: "var(--green-soft)" }}>{saved}</p> : null}
      <form onSubmit={save} className="card" style={{ padding: 16, marginTop: 12 }}>
        <div className="form-grid">
          <div><label>Name</label><input value={company.name} disabled={!owner} onChange={(event) => update("name", event.target.value)} /></div>
          <div><label>License</label><input value={company.license || ""} disabled={!owner} onChange={(event) => update("license", event.target.value)} /></div>
          <div><label>Phone</label><input value={company.phone || ""} disabled={!owner} onChange={(event) => update("phone", event.target.value)} /></div>
          <div><label>Email</label><input value={company.email || ""} disabled={!owner} onChange={(event) => update("email", event.target.value)} /></div>
          <div className="wide"><label>Address</label><input value={company.address || ""} disabled={!owner} onChange={(event) => update("address", event.target.value)} /></div>
          <div className="wide"><label>Sample label</label><input value={company.sample_label || ""} disabled={!owner} onChange={(event) => update("sample_label", event.target.value)} /></div>
          {["navy", "sky", "terracotta"].map((key) => (
            <div key={key}>
              <label>{key}</label>
              <input type="color" disabled={!owner} value={company.colors[key] || "#14233a"} onChange={(event) => update("colors", { ...company.colors, [key]: event.target.value })} />
            </div>
          ))}
          <div>
            <label>Logo</label>
            <input type="file" accept="image/png,image/jpeg" disabled={!owner} onChange={uploadLogo} />
          </div>
          <div>
            <label>Labor rate ($/hr)</label>
            <input type="number" disabled={!owner} value={company.remodel.labor_rate} onChange={(event) => setCompany({ ...company, remodel: { ...company.remodel, labor_rate: Number(event.target.value) } })} />
          </div>
          <div>
            <label>Default markup</label>
            <input type="number" step="0.01" disabled={!owner} value={company.remodel.markup.default ?? 0} onChange={(event) => setCompany({ ...company, remodel: { ...company.remodel, markup: { ...company.remodel.markup, default: Number(event.target.value) } } })} />
          </div>
          <div>
            <label>House overhead</label>
            <input type="number" step="0.01" disabled={!owner} value={company.house.overhead ?? 0} onChange={(event) => setCompany({ ...company, house: { ...company.house, overhead: Number(event.target.value) } })} />
          </div>
          <div>
            <label>House profit</label>
            <input type="number" step="0.01" disabled={!owner} value={company.house.profit ?? 0} onChange={(event) => setCompany({ ...company, house: { ...company.house, profit: Number(event.target.value) } })} />
          </div>
          <div>
            <label>House contingency</label>
            <input type="number" step="0.01" disabled={!owner} value={company.house.contingency ?? 0} onChange={(event) => setCompany({ ...company, house: { ...company.house, contingency: Number(event.target.value) } })} />
          </div>
        </div>
        <p className="group-title">Remodel price book (example numbers until you replace them)</p>
        <div style={{ maxHeight: 320, overflow: "auto" }}>
          <table>
            <thead><tr><th>Code</th><th>Item</th><th>Unit</th><th className="num">Material</th><th className="num">Labor hr</th></tr></thead>
            <tbody>
              {company.items.map((item, index) => (
                <tr key={item.code}>
                  <td>{item.code}</td>
                  <td>{item.client_desc}</td>
                  <td>{item.unit}</td>
                  <td className="num"><input style={{ width: 90 }} type="number" disabled={!owner} value={item.material} onChange={(event) => {
                    const items = company.items.slice();
                    items[index] = { ...item, material: event.target.value };
                    setCompany({ ...company, items });
                  }} /></td>
                  <td className="num"><input style={{ width: 80 }} type="number" step="0.01" disabled={!owner} value={item.labor_hr} onChange={(event) => {
                    const items = company.items.slice();
                    items[index] = { ...item, labor_hr: event.target.value };
                    setCompany({ ...company, items });
                  }} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {owner ? <p><button className="btn" type="submit">Save brand and price book</button></p> : <p className="muted">Members can view the book. The owner saves changes.</p>}
      </form>
      <section className="card" style={{ padding: 16, marginTop: 16 }}>
        <h2 style={{ fontFamily: "var(--serif)", marginTop: 0 }}>People</h2>
        <ul>
          {company.members.map((person) => <li key={person.id}>{person.name} · {person.email} · {person.role}</li>)}
        </ul>
        {owner ? (
          <form onSubmit={addMember} className="form-grid">
            <div><label>Name</label><input value={member.name} onChange={(event) => setMember({ ...member, name: event.target.value })} required /></div>
            <div><label>Email</label><input value={member.email} onChange={(event) => setMember({ ...member, email: event.target.value })} required /></div>
            <div><label>Password</label><input type="password" value={member.password} onChange={(event) => setMember({ ...member, password: event.target.value })} required /></div>
            <div><label>&nbsp;</label><button className="btn" type="submit">Add teammate</button></div>
          </form>
        ) : null}
      </section>
    </Shell>
  );
}
