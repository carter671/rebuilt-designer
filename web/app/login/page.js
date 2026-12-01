"use client";

import { useState } from "react";
import { apiJson, setToken } from "../../lib/api";

export default function LoginPage() {
  const [mode, setMode] = useState("login");
  const [email, setEmail] = useState("joel@joels.example");
  const [password, setPassword] = useState("demo1234");
  const [name, setName] = useState("");
  const [company, setCompany] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const path = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const body = mode === "login" ? { email, password } : { email, password, name, company };
      const data = await apiJson(path, { method: "POST", body: JSON.stringify(body) });
      setToken(data.token);
      window.location.href = "/board";
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="login-wrap">
      <section className="login-hero">
        <div>
          <div className="mark-badge">RD</div>
          <h1>Plans, takeoff, and the quote from one model.</h1>
          <p>
            Built for kitchen, bath, wall removal, deck, and roofing work. Dimensions come from the geometry engine.
            The client never sees your cost.
          </p>
        </div>
        <p>Residential designer, not an architect or engineer.</p>
      </section>
      <form className="login" onSubmit={submit}>
        <p className="kicker">Rebuilt Designer</p>
        <h1>{mode === "login" ? "Sign in" : "Create a company"}</h1>
        {mode === "register" ? (
          <>
            <label htmlFor="name">Your name</label>
            <input id="name" value={name} onChange={(event) => setName(event.target.value)} required />
            <label htmlFor="company">Company</label>
            <input id="company" value={company} onChange={(event) => setCompany(event.target.value)} required />
          </>
        ) : null}
        <label htmlFor="email">Email</label>
        <input id="email" data-testid="login-email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" required />
        <label htmlFor="password">Password</label>
        <input id="password" data-testid="login-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required />
        {error ? <p className="error">{error}</p> : null}
        <p>
          <button className="btn" data-testid="login-submit" disabled={busy} type="submit">
            {busy ? "Working…" : mode === "login" ? "Sign in" : "Create account"}
          </button>
        </p>
        <button
          type="button"
          className="btn-ghost"
          onClick={() => {
            setMode(mode === "login" ? "register" : "login");
            setError("");
          }}
        >
          {mode === "login" ? "New company" : "I already have an account"}
        </button>
        {mode === "login" ? (
          <p className="demo-note">
            Demo company: Joel&apos;s Honduran Renovations. Email <b>joel@joels.example</b>, password <b>demo1234</b>. Sample data only.
          </p>
        ) : null}
      </form>
    </div>
  );
}
