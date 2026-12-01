"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { money } from "../../../lib/format";

export default function SharePage() {
  const params = useParams();
  const token = params.token;
  const [doc, setDoc] = useState(null);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [signature, setSignature] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch(`/api/share/${token}`)
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Link not found");
        setDoc(data);
      })
      .catch((err) => setError(err.message));
  }, [token]);

  async function sign(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const response = await fetch(`/api/share/${token}/sign`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, signature }),
    });
    const data = await response.json();
    setBusy(false);
    if (!response.ok) {
      setError(data.detail || "Could not sign");
      return;
    }
    setDoc(data);
  }

  if (!doc) return <p className="boot">{error || "Loading the estimate…"}</p>;
  const quote = doc.quote;
  const brand = doc.brand;
  const accent = (brand.colors && brand.colors.terracotta) || "#CD5B36";
  const navy = (brand.colors && brand.colors.navy) || "#0A2C5A";

  return (
    <div className="paper-page" style={{ padding: "28px 16px 48px" }} data-testid="client-quote">
      <article className="paper">
        <div className="brand-bar" style={{ background: accent }} />
        <div className="doc-top">
          <div>
            {brand.has_logo ? <img src={`/api/share/${token}/logo`} alt="" /> : null}
            <h1 style={{ color: navy, marginBottom: 4 }}>{brand.name}</h1>
            <div className="muted">{[brand.phone, brand.email, brand.license].filter(Boolean).join(" · ")}</div>
            <div className="muted">{brand.address}</div>
            {brand.sample_label ? <div className="muted">{brand.sample_label} for demos; not a real company</div> : null}
          </div>
          <div style={{ textAlign: "right" }}>
            <div className="kicker">Estimate & agreement</div>
            <strong>{quote.est_no}</strong>
            <div className="muted">Valid {quote.valid_days} days</div>
          </div>
        </div>
        <p><b>{doc.project.client}</b><br />{doc.project.address}<br />{doc.project.name}</p>
        {doc.held ? <div className="banner draft">DRAFT — not yet a firm price. {doc.hold_reason}</div> : null}
        {quote.sections.map((section) => (
          <div className="line" key={section.name}><span /><span>{section.name}</span><b>{money(section.price)}</b></div>
        ))}
        {quote.lines.map((line) => (
          <div className="line" key={`${line.section}-${line.code}-${line.desc}`}>
            <code>{line.code}</code>
            <span>{line.desc} {line.qty_text}{line.allowance ? " (allowance)" : ""}</span>
            <span>{money(line.price)}</span>
          </div>
        ))}
        <div className="quote-total"><span>Total</span><b data-testid="share-total">{money(quote.total)}</b></div>
        {quote.tax_note ? <p className="muted">Sales tax $0 — {quote.tax_note}</p> : null}
        <p className="group-title">Included</p>
        <ul>{quote.included.map((item) => <li key={item}>{item}</li>)}</ul>
        {quote.not_included.length ? (
          <>
            <p className="group-title">Not included</p>
            <ul>{quote.not_included.map((item) => <li key={item}>{item}</li>)}</ul>
          </>
        ) : null}
        {quote.addons.length ? (
          <>
            <p className="group-title">Optional, not in the total</p>
            {quote.addons.map((addon) => <div className="line" key={addon.code}><code>{addon.code}</code><span>{addon.desc}</span><span>{money(addon.price)}</span></div>)}
          </>
        ) : null}
        <p className="group-title">Payment schedule</p>
        {quote.payment.map((row) => (
          <div className="line" key={row.label}><span>{Math.round(row.pct * 100)}%</span><span>{row.label}</span><span>{money(row.amount)}</span></div>
        ))}
        {quote.warranty ? <p>{quote.warranty}</p> : null}
        <p className="disclaimer">{doc.disclaimer}</p>
        <div className="sig-box">
          {doc.signature ? (
            <div data-testid="signed-banner">
              <div className="kicker">Accepted</div>
              <div className="sig-typed">{doc.signature.signature}</div>
              <div>{doc.signature.name}</div>
              <div className="muted">Signed {new Date(doc.signature.signed_at).toLocaleString()}</div>
            </div>
          ) : (
            <form onSubmit={sign}>
              <div className="kicker">Accept and sign</div>
              <p className="muted">Type your name. No payment is taken.</p>
              {doc.held ? <p className="banner draft">This draft cannot be signed until the failing checks are cleared.</p> : null}
              <label htmlFor="signer">Printed name</label>
              <input id="signer" data-testid="sign-name" value={name} onChange={(event) => setName(event.target.value)} disabled={doc.held} required />
              <label htmlFor="signature">Typed signature</label>
              <input id="signature" data-testid="sign-signature" value={signature} onChange={(event) => setSignature(event.target.value)} disabled={doc.held} required />
              {error ? <p className="error">{error}</p> : null}
              <p><button className="btn" data-testid="sign-submit" disabled={busy || doc.held} type="submit">{busy ? "Saving…" : "Accept estimate"}</button></p>
            </form>
          )}
        </div>
      </article>
    </div>
  );
}
